#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""달빛교회 유튜브 새 설교 영상 자동 관리.

  python autopilot.py tick                # (예약 실행) 새 설교 찾기 → 만들기/적용 → A/B 순환 → 승자 고정
  python autopilot.py try  VIDEO_ID       # 시험: 이 영상으로 결과물만 만들어 본다 (채널은 안 바꿈)
  python autopilot.py restore VIDEO_ID    # 이 프로그램이 바꾼 영상을 원래 제목·설명·썸네일로 되돌림
"""
import json
import os
import sys
import traceback
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import config
import youtube_api as yt

KST = ZoneInfo("Asia/Seoul")
PT = ZoneInfo("America/Los_Angeles")  # 유튜브 분석 데이터의 하루 기준


# ---------- 기록 ----------

def load_state():
    if config.STATE_FILE.exists():
        return json.loads(config.STATE_FILE.read_text(encoding="utf-8"))
    return {"videos": {}}


def save_state(state):
    config.STATE_DIR.mkdir(parents=True, exist_ok=True)
    config.STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def vdir(kind, vid):
    p = config.STATE_DIR / kind / vid
    p.mkdir(parents=True, exist_ok=True)
    return p


def summary(text):
    print(text)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n")


def parse_time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def pt_today():
    return datetime.now(PT).date()


# ---------- 새 설교 찾기 ----------

def new_sermons(state):
    """처리할 새 설교 영상 목록: [{id, title, description, published, duration, video(API 정보 또는 None)}]"""
    start = date.fromisoformat(config.START_DATE)
    now = datetime.now(timezone.utc)
    done = {vid for vid, v in state["videos"].items()
            if v.get("status") in ("testing", "waiting_result", "done", "restored", "manual", "skipped")
            or (config.MODE != "live" and v.get("status") == "dry_run")
            or v.get("errors", 0) >= 3}
    found = []
    if yt.has_oauth():
        ids = yt.uploads_playlist_videos()
        for v in yt.get_videos([i for i in ids if i not in done]):
            sn, st = v["snippet"], v["status"]
            pub = parse_time(sn["publishedAt"])
            dur = yt.duration_seconds(v["contentDetails"].get("duration"))
            if (pub.astimezone(KST).date() < start or st.get("privacyStatus") != "public"
                    or sn.get("liveBroadcastContent", "none") != "none" or dur < config.MIN_MINUTES * 60
                    or now - pub < timedelta(minutes=config.WAIT_MINUTES)):
                continue
            found.append({"id": v["id"], "title": sn["title"], "description": sn.get("description", ""),
                          "published": sn["publishedAt"], "duration": dur, "video": v})
    else:
        for v in yt.rss_videos():
            if v["short"] or v["id"] in done:
                continue
            pub = parse_time(v["published"])
            if pub.astimezone(KST).date() < start or now - pub < timedelta(minutes=config.WAIT_MINUTES):
                continue
            found.append({**v, "duration": 0, "video": None})
    return found


# ---------- 만들기 ----------

def create(item):
    """제목·설명글·썸네일 3쌍을 만든다. 반환: (content, {key: jpeg})"""
    import thumbnails
    import writer
    content = writer.write(item["id"], item["title"], item["description"], item["duration"])
    jpegs, infos = {}, []
    for pair in content["pairs"]:
        jpg, info = thumbnails.make(pair, item["id"])
        jpegs[pair["key"]] = jpg
        infos.append(info)
    content["thumb_info"] = infos
    return content, jpegs


def write_preview(item, content, jpegs, out):
    out.mkdir(parents=True, exist_ok=True)
    for k, jpg in jpegs.items():
        (out / f"{k}.jpg").write_bytes(jpg)
    (out / "result.json").write_text(json.dumps(content, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = [f"## {item['id']} · {item['title']}", "",
             f"영상: https://www.youtube.com/watch?v={item['id']}  ·  글 모델: {content.get('model')}", ""]
    for p, info in zip(content["pairs"], content.get("thumb_info", [])):
        lines += [f"### {p['key']}안", f"- 제목: {p['title']}", f"- 썸네일 문구: {p['thumb_line1']} / {p['thumb_line2']}",
                  f"- 썸네일: {p['key']}.jpg ({info.get('background')})", ""]
    lines += ["### 설명글", "```", content["description"], "```", "", "태그: " + ", ".join(content.get("tags", [])), ""]
    md = "\n".join(lines)
    (out / "preview.md").write_text(md, encoding="utf-8")
    return md


# ---------- 적용 ----------

def apply_arm(entry, video, key):
    pair = next(p for p in entry["pairs"] if p["key"] == key)
    jpg = (config.STATE_DIR / "thumbs" / entry["id"] / f"{key}.jpg").read_bytes()
    yt.update_snippet(video, title=pair["title"], description=entry["description"], tags=entry.get("tags") or None)
    yt.set_thumbnail(entry["id"], jpg)
    entry["current"] = key
    entry["current_title"] = pair["title"]
    entry.setdefault("log", []).append({"at": yt.now_iso(), "arm": key})
    print(f"{entry['id']}: {key}안 적용 — {pair['title']}")


def process_live(state, item):
    vid = item["id"]
    video = item["video"] or yt.get_videos([vid])[0]
    # 1) 원래 제목·설명·태그·썸네일 백업
    b = vdir("backup", vid)
    sn = video["snippet"]
    (b / "original.json").write_text(json.dumps(
        {"title": sn["title"], "description": sn.get("description", ""), "tags": sn.get("tags", [])},
        ensure_ascii=False, indent=1), encoding="utf-8")
    old = yt.download_current_thumbnail(video)
    if old:
        (b / "thumbnail.jpg").write_bytes(old)
    # 2) 만들기
    content, jpegs = create(item)
    t = vdir("thumbs", vid)
    for k, jpg in jpegs.items():
        (t / f"{k}.jpg").write_bytes(jpg)
    write_preview(item, content, jpegs, config.OUT_DIR / vid)
    entry = {"id": vid, "status": "testing" if config.AB_ENABLED else "done", "published": item["published"],
             "processed_at": yt.now_iso(), "model": content.get("model"), "pairs": content["pairs"],
             "description": content["description"], "tags": content.get("tags", []),
             "thumb_info": content.get("thumb_info"), "day0": pt_today().isoformat(),
             "errors": state["videos"].get(vid, {}).get("errors", 0)}
    # 3) A안 적용
    apply_arm(entry, video, "A")
    state["videos"][vid] = entry
    summary(f"- ✅ 새 설교 {vid}에 A안 적용: {entry['current_title']}")


# ---------- A/B ----------

def arm_for(entry, day):
    idx = (day - date.fromisoformat(entry["day0"])).days
    seq = config.AB_SEQUENCE
    if 1 <= idx <= len(seq):
        return seq[idx - 1].strip(), idx
    return "A", idx  # 올린 날(0일차)과 순환이 끝난 뒤에는 A안


def rotate(state):
    today = pt_today()
    for vid, e in state["videos"].items():
        if e.get("status") != "testing":
            continue
        want, idx = arm_for(e, today)
        if idx > len(config.AB_SEQUENCE):
            e["status"] = "waiting_result"
        if e.get("current") == want:
            continue
        video = yt.get_videos([vid])[0]
        if video["snippet"]["title"] != e.get("current_title"):
            # 목사님이 직접 제목을 바꿨다 → 테스트를 멈추고 더 손대지 않는다
            e["status"] = "manual"
            summary(f"- ✋ {vid}: 제목이 직접 바뀌어 A/B 테스트를 멈췄습니다. 더 바꾸지 않습니다.")
            continue
        apply_arm(e, video, want)


def evaluate(state):
    import math
    for vid, e in state["videos"].items():
        if e.get("status") != "waiting_result":
            continue
        if not state.get("reach_job_id"):
            state["reach_job_id"] = yt.ensure_reach_job()
        day0 = date.fromisoformat(e["day0"])
        test_days = {(day0 + timedelta(days=i + 1)).strftime("%Y%m%d"): k.strip()
                     for i, k in enumerate(config.AB_SEQUENCE)}
        try:
            rows = yt.reach_rows(state["reach_job_id"], vid, f"{e['day0']}T00:00:00Z")
        except Exception as err:  # noqa: BLE001
            print(f"::warning::{vid} 클릭률 보고서를 읽지 못했습니다: {err}")
            rows = {}
        have = [d for d in test_days if d in rows]
        waited = (pt_today() - (day0 + timedelta(days=len(config.AB_SEQUENCE)))).days
        if len(have) < len(test_days) and waited < config.AB_MAX_WAIT_DAYS:
            print(f"{vid}: 클릭률 데이터 {len(have)}/{len(test_days)}일치 도착, 기다리는 중")
            continue
        totals = {k: {"impressions": 0, "clicks": 0.0} for k in ("A", "B", "C")}
        for d, k in test_days.items():
            if d in rows:
                totals[k]["impressions"] += rows[d]["impressions"]
                totals[k]["clicks"] += rows[d]["clicks"]
        for t in totals.values():
            t["ctr"] = t["clicks"] / t["impressions"] if t["impressions"] else 0.0
        enough = all(t["impressions"] >= config.AB_MIN_IMPRESSIONS for t in totals.values())
        ranked = sorted(totals, key=lambda k: totals[k]["ctr"], reverse=True)
        if enough:
            winner = ranked[0]
            a, b = totals[ranked[0]], totals[ranked[1]]
            p = (a["clicks"] + b["clicks"]) / (a["impressions"] + b["impressions"])
            se = math.sqrt(p * (1 - p) * (1 / a["impressions"] + 1 / b["impressions"])) if 0 < p < 1 else 0
            z = (a["ctr"] - b["ctr"]) / se if se else 0
            note = "차이가 뚜렷함" if z >= 1.64 else "차이가 작아 확실하지 않음(그래도 가장 높은 안으로 고정)"
        else:
            winner, note = "A", f"노출이 쌍마다 {config.AB_MIN_IMPRESSIONS}회가 안 돼 판정하지 않고 A안으로 고정"
        e["result"] = {"totals": totals, "winner": winner, "note": note, "decided_at": yt.now_iso(),
                       "days_with_data": len(have)}
        video = yt.get_videos([vid])[0]
        if video["snippet"]["title"] != e.get("current_title"):
            e["status"] = "manual"
            summary(f"- ✋ {vid}: 제목이 직접 바뀌어 승자 적용을 하지 않았습니다.")
            continue
        if e.get("current") != winner:
            apply_arm(e, video, winner)
        e["status"] = "done"
        summary(f"- 🏁 {vid}: {winner}안 고정 ({note}). " + ", ".join(
            f"{k} 노출 {t['impressions']} 클릭률 {t['ctr']:.1%}" for k, t in totals.items()))


# ---------- 명령 ----------

def tick():
    state = load_state()
    summary(f"### 유튜브 자동 관리 ({config.MODE})")
    if config.MODE == "live" and not yt.has_oauth():
        raise SystemExit("live 모드인데 YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN이 없습니다.")
    if yt.has_oauth() and not state.get("reach_job_id"):
        try:
            state["reach_job_id"] = yt.ensure_reach_job()
        except Exception as err:  # noqa: BLE001
            print(f"::warning::클릭률 보고서 작업을 만들지 못했습니다: {err}")
    failed = False
    for item in new_sermons(state):
        vid = item["id"]
        try:
            if config.MODE == "live":
                process_live(state, item)
            else:
                content, jpegs = create(item)
                md = write_preview(item, content, jpegs, config.OUT_DIR / vid)
                summary(md)
                state["videos"][vid] = {"id": vid, "status": "dry_run", "processed_at": yt.now_iso(),
                                        "pairs": content["pairs"], "published": item["published"]}
        except Exception as err:  # noqa: BLE001
            traceback.print_exc()
            entry = state["videos"].setdefault(vid, {"id": vid})
            entry["errors"] = entry.get("errors", 0) + 1
            entry["last_error"] = str(err)[:500]
            summary(f"- ⚠️ {vid} 처리 실패({entry['errors']}/3): {err}")
            failed = True
        save_state(state)
    if config.MODE == "live" and config.AB_ENABLED:
        rotate(state)
        save_state(state)
        evaluate(state)
    save_state(state)
    if failed:
        sys.exit(1)


def try_one(vid):
    """시험: 지정한 영상으로 결과물만 만든다. 채널은 바꾸지 않고 기록도 남기지 않는다."""
    item = {"id": vid, "title": "", "description": "", "published": "", "duration": 0}
    if yt.has_oauth():
        cid, cname = yt.my_channel()
        summary(f"- 유튜브 연결 확인: {cname} ({cid})")
        v = yt.get_videos([vid])[0]
        item.update(title=v["snippet"]["title"], description=v["snippet"].get("description", ""),
                    duration=yt.duration_seconds(v["contentDetails"].get("duration")))
    else:
        for v in yt.rss_videos():
            if v["id"] == vid:
                item.update(title=v["title"], description=v["description"])
    content, jpegs = create(item)
    summary("### 시험 실행 (채널은 바꾸지 않음)\n" + write_preview(item, content, jpegs, config.OUT_DIR / vid))


def restore(vid):
    state = load_state()
    e = state["videos"].get(vid)
    b = config.STATE_DIR / "backup" / vid
    if not e or not (b / "original.json").exists():
        raise SystemExit(f"{vid}는 이 프로그램이 바꾼 기록이 없어 되돌릴 것이 없습니다.")
    orig = json.loads((b / "original.json").read_text(encoding="utf-8"))
    video = yt.get_videos([vid])[0]
    yt.update_snippet(video, title=orig["title"], description=orig["description"], tags=orig.get("tags") or None)
    if (b / "thumbnail.jpg").exists():
        yt.set_thumbnail(vid, (b / "thumbnail.jpg").read_bytes())
    e["status"] = "restored"
    save_state(state)
    summary(f"- ↩️ {vid}를 원래 제목·설명·썸네일로 되돌렸습니다.")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "tick"
    if cmd == "tick":
        tick()
    elif cmd == "try":
        try_one(sys.argv[2])
    elif cmd == "restore":
        if not yt.has_oauth():
            raise SystemExit("되돌리려면 유튜브 연결(YT_ 시크릿 3개)이 필요합니다.")
        restore(sys.argv[2])
    else:
        raise SystemExit(__doc__)
