# -*- coding: utf-8 -*-
"""제미나이가 설교 영상을 직접 보고 제목 3개·썸네일 문구 3개·타임라인 설명글을 쓴다."""
import json
import re

from google.genai import types

import config
from gemini_client import generate

PROMPT = """너는 대한예수교장로회 달빛교회(서울 관악구 봉천역 인근, 개혁신학) 유튜브 채널 담당자다.
첨부된 영상은 방금 올라온 주일 설교 영상이다. 영상 전체를 보고 듣고 아래 JSON 하나만 출력한다.

[목사님이 올린 원래 제목]
{orig_title}

[목사님이 올린 원래 설명글]
{orig_desc}

[영상 길이] {duration}

[해야 할 일]
1) 썸네일-제목 A/B 테스트용 3쌍(pairs)을 만든다. 각 쌍은 서로 다른 각도여야 한다.
   - A: 시청자가 겪는 고민·아픔을 질문으로 찌르는 각도 (가장 추천하는 안을 A에)
   - B: 본문이 주는 위로·약속을 선명하게 말하는 각도
   - C: 의외성·역설로 궁금하게 만드는 각도
   제목(title) 규칙:
   - 구글·유튜브 검색 최적화. 사람들이 실제로 검색할 핵심어(고민 표현)를 앞쪽에, 뒤에 "| 성경책 N장 a-b절 설교" 형식의 본문 표기.
   - 공백 포함 40~70자, 100자 절대 넘지 않음. 해시태그(#), 이모지, 꺾쇠(<, >) 쓰지 않음.
   - 설교 내용과 어긋나는 과장·낚시 금지. 설교에서 실제로 다룬 내용만.
   썸네일 문구 규칙:
   - thumb_line1, thumb_line2: 썸네일에 크게 들어갈 두 줄. 한 줄에 공백 포함 4~11자. 제목과 같은 메시지를 더 짧게.
   - thumb_label: 작은 본문 표기. 예: "베드로전서 3:13-22"
   - image_prompt: 배경 그림을 위한 영어 묘사. 어둡고 영화 같은 실사 장면, 설교의 핵심 이미지 하나.
     글자·로고·워터마크 금지. 오른쪽 또는 아래쪽에 큰 글씨가 들어갈 어두운 빈 공간을 남긴다.
     실존 인물, 예수님의 얼굴 정면 묘사는 하지 않는다.
2) 설명글(description)을 한 개 쓴다. 아래 형식을 지킨다(마크다운 굵게 표시 금지, 꺾쇠 금지, 4500자 이내).
   - 첫 두 문단: 시청자의 고민으로 시작해 오늘 본문이 답하는 내용. 검색어가 자연스럽게 들어가게.
   - "📌 이 영상에서 다루는 핵심 질문" 다음에 질문 3~4개(번호 1. 2. 3.)
   - "⏱️ 설교 타임라인 (원하는 주제를 클릭해 보세요)" 다음에 줄마다 "MM:SS 내용" (1시간 넘으면 H:MM:SS).
     첫 줄은 반드시 00:00. 8~15줄. 시간은 실제 영상에서 그 내용이 시작되는 시각. 오름차순. 영상 길이를 넘지 않음.
     본문 해설 구간은 "베드로전서 3장 15절 해설 | ..."처럼 절을 밝힌다.
   - "📖 오늘의 성경 본문" 다음 줄에 본문 (개역개정)
   - "⛪ 교회 안내" 다음 줄에: {church}
   - 시리즈 이름이 원래 제목·설명에 있으면 한 줄로 밝힌다.
   - 마지막 줄: 해시태그 8~10개. 반드시 다음을 포함: {hashtags}
3) tags: 유튜브 태그 10~15개(# 없이, 모두 합쳐 400자 이내).

[출력 JSON 형식]
{{"sermon_title": "설교 제목", "scripture": "베드로전서 3장 13-22절",
  "pairs": [{{"key": "A", "title": "...", "thumb_line1": "...", "thumb_line2": "...", "thumb_label": "...", "image_prompt": "..."}},
            {{"key": "B", ...}}, {{"key": "C", ...}}],
  "description": "...", "tags": ["...", "..."]}}
"""

TS = re.compile(r"^\s*((?:\d{1,2}:)?\d{1,2}:\d{2})\s+\S")


def _secs(t):
    parts = [int(x) for x in t.split(":")]
    s = 0
    for p in parts:
        s = s * 60 + p
    return s


def check(data, duration_s):
    """문제 목록을 돌려준다. 비어 있으면 통과."""
    probs = []
    pairs = data.get("pairs") or []
    if len(pairs) != 3:
        probs.append("pairs가 3개가 아님")
    for p in pairs:
        t = p.get("title", "")
        if not (10 <= len(t) <= 100):
            probs.append(f"제목 길이 {len(t)}자: {t}")
        if any(c in t for c in "<>#"):
            probs.append(f"제목에 쓸 수 없는 글자: {t}")
        for k in ("thumb_line1", "thumb_line2", "image_prompt"):
            if not p.get(k):
                probs.append(f"{p.get('key')} {k} 비어 있음")
        for k in ("thumb_line1", "thumb_line2"):
            if len(p.get(k, "")) > 13:
                probs.append(f"{p.get('key')} {k}가 너무 김: {p.get(k)}")
    desc = data.get("description", "")
    if not desc or len(desc) > 4900:
        probs.append(f"설명글 길이 {len(desc)}자")
    if "<" in desc or ">" in desc:
        probs.append("설명글에 꺾쇠(<, >)")
    times = [_secs(m.group(1)) for line in desc.splitlines() if (m := TS.match(line))]
    if len(times) < 3 or times[0] != 0:
        probs.append("타임라인이 00:00으로 시작하는 3줄 이상이 아님")
    if any(b - a < 10 for a, b in zip(times, times[1:])):
        probs.append("타임라인 시간이 오름차순(10초 이상 간격)이 아님")
    if duration_s and times and times[-1] >= duration_s:
        probs.append("타임라인 마지막 시간이 영상 길이를 넘음")
    tags = data.get("tags") or []
    if sum(len(t) + 2 for t in tags) > 480:
        probs.append("태그가 너무 많음")
    return probs


def fmt_duration(s):
    return f"{s // 3600}시간 {s % 3600 // 60}분 {s % 60}초" if s >= 3600 else f"{s // 60}분 {s % 60}초"


def write(video_id, orig_title, orig_desc, duration_s=0):
    prompt = PROMPT.format(
        orig_title=orig_title or "(없음)",
        orig_desc=(orig_desc or "(없음)")[:3000],
        duration=fmt_duration(duration_s) if duration_s else "(모름, 영상에서 확인)",
        church=config.CHURCH_INFO.replace("\n", " / "),
        hashtags=" ".join(config.BASE_HASHTAGS),
    )
    video = types.Part(
        file_data=types.FileData(file_uri=f"https://www.youtube.com/watch?v={video_id}"),
        video_metadata=types.VideoMetadata(fps=config.VIDEO_FPS),
    )
    cfg = types.GenerateContentConfig(
        response_mime_type="application/json",
        media_resolution=types.MediaResolution.MEDIA_RESOLUTION_LOW,
        temperature=0.7,
    )
    feedback, probs = "", []
    for attempt in range(3):
        parts = [video, types.Part(text=prompt + feedback)]
        res, model = generate(config.TEXT_MODELS, [types.Content(role="user", parts=parts)], cfg, "설교 분석")
        try:
            data = json.loads(_strip(res.text))
        except Exception:  # noqa: BLE001
            feedback = "\n\n[이전 출력이 올바른 JSON이 아니었다. JSON 하나만 출력하라.]"
            continue
        probs = check(data, duration_s)
        if not probs:
            data["model"] = model
            return data
        print("고쳐 쓰기 요청:", probs)
        feedback = "\n\n[이전 출력의 문제. 모두 고쳐서 다시 출력하라]\n- " + "\n- ".join(probs)
    raise RuntimeError("제목·설명글을 규칙대로 만들지 못했습니다: " + "; ".join(probs or ["JSON 형식 오류"]))


def _strip(text):
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    return t
