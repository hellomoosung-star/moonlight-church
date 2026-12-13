# -*- coding: utf-8 -*-
"""유튜브 API 호출 (Data API v3, Reporting API, RSS). 외부 라이브러리는 requests만 쓴다."""
import csv
import io
import os
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import requests

import config

TOKEN_URL = "https://oauth2.googleapis.com/token"
DATA = "https://www.googleapis.com/youtube/v3"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3"
REPORTING = "https://youtubereporting.googleapis.com/v1"
REACH_REPORT = "channel_reach_basic_a1"  # 썸네일 노출수·노출 클릭률이 들어 있는 보고서

_token = {"value": "", "until": 0.0}


def has_oauth():
    return all(os.environ.get(k, "").strip() for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))


def access_token():
    if _token["value"] and time.time() < _token["until"] - 60:
        return _token["value"]
    res = requests.post(TOKEN_URL, data={
        "client_id": os.environ["YT_CLIENT_ID"].strip(),
        "client_secret": os.environ["YT_CLIENT_SECRET"].strip(),
        "refresh_token": os.environ["YT_REFRESH_TOKEN"].strip(),
        "grant_type": "refresh_token",
    }, timeout=30)
    if res.status_code != 200:
        raise RuntimeError(
            "유튜브 로그인 토큰을 받지 못했습니다. YT_REFRESH_TOKEN이 만료됐을 수 있습니다 "
            "(구글 클라우드 OAuth 동의 화면이 '테스트' 상태면 7일 뒤 만료). "
            f"응답: {res.status_code} {res.text[:200]}")
    body = res.json()
    _token["value"] = body["access_token"]
    _token["until"] = time.time() + int(body.get("expires_in", 3600))
    return _token["value"]


def _h(extra=None):
    h = {"Authorization": f"Bearer {access_token()}"}
    h.update(extra or {})
    return h


def _check(res, what):
    if res.status_code >= 300:
        raise RuntimeError(f"{what} 실패: {res.status_code} {res.text[:400]}")
    return res


# ---------- 새 영상 찾기 ----------

def rss_videos():
    """공개 RSS로 최근 15개 영상. 로그인 없이 된다. 쇼츠는 short=True."""
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
          "m": "http://search.yahoo.com/mrss/"}
    last = None
    for attempt in range(3):
        try:
            res = requests.get(config.RSS_URL, timeout=30, headers={"User-Agent": "moonlight-youtube-autopilot"})
            res.raise_for_status()
            root = ET.fromstring(res.content)
            out = []
            for e in root.findall("a:entry", ns):
                link = e.find("a:link", ns).get("href", "")
                out.append({
                    "id": e.find("yt:videoId", ns).text,
                    "title": e.findtext("a:title", default="", namespaces=ns),
                    "published": e.findtext("a:published", default="", namespaces=ns),
                    "short": "/shorts/" in link,
                    "description": e.findtext("m:group/m:description", default="", namespaces=ns),
                })
            return out
        except Exception as err:  # 유튜브 RSS는 가끔 잠깐 404·500을 낸다
            last = err
            time.sleep(10 * (attempt + 1))
    print(f"::warning::유튜브 RSS를 읽지 못했습니다: {last}")
    return []


def my_channel():
    """토큰이 연결된 채널 (id, 이름). 달빛교회가 아니면 오류."""
    res = _check(requests.get(f"{DATA}/channels", params={"part": "snippet", "mine": "true"},
                              headers=_h(), timeout=30), "채널 정보 읽기")
    items = res.json().get("items", [])
    if not items:
        raise RuntimeError("로그인한 계정에 유튜브 채널이 없습니다. 달빛교회 채널을 고른 계정으로 토큰을 다시 받아 주세요.")
    if items[0]["id"] != config.CHANNEL_ID:
        raise RuntimeError(f"로그인한 채널({items[0]['snippet']['title']})이 달빛교회 채널이 아닙니다. 토큰을 다시 받아 주세요.")
    return items[0]["id"], items[0]["snippet"]["title"]


def uploads_playlist_videos(max_items=15):
    """로그인한 채널의 업로드 목록 (비공개·예약 영상 포함). 1단위."""
    res = _check(requests.get(f"{DATA}/channels", params={"part": "contentDetails", "mine": "true"},
                              headers=_h(), timeout=30), "채널 정보 읽기")
    items = res.json().get("items", [])
    if not items:
        raise RuntimeError("로그인한 계정에 유튜브 채널이 없습니다. 달빛교회 채널을 고른 계정으로 토큰을 다시 받아 주세요.")
    if items[0]["id"] != config.CHANNEL_ID:
        raise RuntimeError(f"로그인한 채널({items[0]['id']})이 달빛교회 채널이 아닙니다. 토큰을 다시 받아 주세요.")
    pl = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    res = _check(requests.get(f"{DATA}/playlistItems", params={
        "part": "contentDetails", "playlistId": pl, "maxResults": max_items}, headers=_h(), timeout=30), "업로드 목록 읽기")
    return [it["contentDetails"]["videoId"] for it in res.json().get("items", [])]


def get_videos(ids):
    """제목·설명·태그·길이·공개 상태. 1단위."""
    if not ids:
        return []
    res = _check(requests.get(f"{DATA}/videos", params={
        "part": "snippet,contentDetails,status,liveStreamingDetails", "id": ",".join(ids)},
        headers=_h(), timeout=30), "영상 정보 읽기")
    return res.json().get("items", [])


def duration_seconds(iso):
    import re
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return ((d * 24 + h) * 60 + mi) * 60 + s


# ---------- 바꾸기 ----------

def update_snippet(video, title=None, description=None, tags=None):
    """videos.update (50단위). 기존 snippet을 그대로 두고 필요한 칸만 바꾼다."""
    sn = video["snippet"]
    body = {"id": video["id"], "snippet": {
        "title": title if title is not None else sn["title"],
        "description": description if description is not None else sn.get("description", ""),
        "categoryId": sn.get("categoryId", "29"),
    }}
    new_tags = tags if tags is not None else sn.get("tags")
    if new_tags:
        body["snippet"]["tags"] = new_tags
    for k in ("defaultLanguage", "defaultAudioLanguage"):
        if sn.get(k):
            body["snippet"][k] = sn[k]
    res = _check(requests.put(f"{DATA}/videos", params={"part": "snippet"}, json=body,
                              headers=_h(), timeout=30), "제목·설명 바꾸기")
    return res.json()


def set_thumbnail(video_id, jpeg_bytes):
    """thumbnails.set (50단위). JPEG 2MB 이하."""
    res = _check(requests.post(f"{UPLOAD}/thumbnails/set", params={"videoId": video_id, "uploadType": "media"},
                               data=jpeg_bytes, headers=_h({"Content-Type": "image/jpeg"}), timeout=60), "썸네일 바꾸기")
    return res.json()


def download_current_thumbnail(video):
    thumbs = video["snippet"].get("thumbnails", {})
    for key in ("maxres", "standard", "high", "medium", "default"):
        url = thumbs.get(key, {}).get("url")
        if url:
            r = requests.get(url, timeout=30)
            if r.status_code == 200 and r.content:
                return r.content
    return None


# ---------- 클릭률 (Reporting API) ----------

def ensure_reach_job():
    """썸네일 노출·클릭률 일일 보고서 작업을 한 번 만들어 둔다. 만든 날부터 데이터가 쌓인다."""
    res = _check(requests.get(f"{REPORTING}/jobs", headers=_h(), timeout=30), "보고서 작업 목록 읽기")
    for job in res.json().get("jobs", []):
        if job.get("reportTypeId") == REACH_REPORT:
            return job["id"]
    res = _check(requests.post(f"{REPORTING}/jobs", json={"reportTypeId": REACH_REPORT, "name": "moonlight-ab-test"},
                               headers=_h(), timeout=30), "보고서 작업 만들기")
    print("썸네일 클릭률 보고서 작업을 새로 만들었습니다. 첫 데이터는 하루이틀 뒤부터 나옵니다.")
    return res.json()["id"]


def reach_rows(job_id, video_id, since_iso):
    """since_iso 이후에 만들어진 보고서들에서 이 영상의 날짜별 노출수·클릭수를 모은다.
    반환: {"YYYYMMDD": {"impressions": int, "clicks": float}}"""
    reports, page = [], None
    while True:
        params = {"createdAfter": since_iso}
        if page:
            params["pageToken"] = page
        res = _check(requests.get(f"{REPORTING}/jobs/{job_id}/reports", params=params, headers=_h(), timeout=30),
                     "보고서 목록 읽기")
        body = res.json()
        reports += body.get("reports", [])
        page = body.get("nextPageToken")
        if not page:
            break
    # 같은 날짜 보고서가 다시 만들어지면(보정) 가장 최근 것만 쓴다
    latest = {}
    for rep in reports:
        k = rep.get("startTime")
        if k not in latest or rep.get("createTime", "") > latest[k].get("createTime", ""):
            latest[k] = rep
    out = {}
    for rep in latest.values():
        raw = _check(requests.get(rep["downloadUrl"], headers=_h(), timeout=120), "보고서 내려받기").content
        for row in csv.DictReader(io.StringIO(raw.decode("utf-8", errors="replace"))):
            if row.get("video_id") != video_id:
                continue
            imp = int(float(row.get("video_thumbnail_impressions") or 0))
            ctr = float(row.get("video_thumbnail_impressions_ctr") or 0)
            if ctr > 1:  # 퍼센트로 올 때
                ctr /= 100
            day = out.setdefault(row["date"], {"impressions": 0, "clicks": 0.0})
            day["impressions"] += imp
            day["clicks"] += imp * ctr
    return out


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
