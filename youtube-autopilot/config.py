# -*- coding: utf-8 -*-
"""설정값. 대부분은 GitHub 저장소의 Variables(변수)로 바꿀 수 있다."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# 처리 기록·썸네일·원래 제목 백업은 main이 아닌 별도 브랜치(yt-autopilot-state)에 저장한다.
# 워크플로가 그 브랜치를 STATE_DIR에 꺼내 두고, 끝나면 다시 올린다. (홈페이지 main은 건드리지 않음)
STATE_DIR = Path(os.environ.get("STATE_DIR", str(ROOT / ".state")))
STATE_FILE = STATE_DIR / "state.json"
OUT_DIR = Path(os.environ.get("AUTOPILOT_OUT", "/tmp/yt-autopilot-out"))  # 시험 결과(Actions 산출물)

CHANNEL_ID = "UC1qNeyY604e5u4ODeHW1G1Q"  # 대한예수교장로회 달빛교회
RSS_URL = f"https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}"


def env(name, default=""):
    v = os.environ.get(name, "")
    return v.strip() if v and v.strip() else default


# dry_run: 만들기만 하고 채널은 건드리지 않는다 (기본값)
# live:    새 설교 영상에 실제로 적용하고 A/B 테스트를 돌린다
MODE = env("YT_AUTOPILOT_MODE", "dry_run")

# 이 날짜(한국 시간) 이후에 올라온 영상만 다룬다. 그 전 영상은 절대 건드리지 않는다.
START_DATE = env("YT_START_DATE", "2026-12-13")

MIN_MINUTES = int(env("YT_MIN_MINUTES", "15"))       # 이보다 짧은 영상은 설교로 보지 않는다
WAIT_MINUTES = int(env("YT_WAIT_MINUTES", "20"))     # 올린 직후 목사님이 손볼 시간을 준다

# 제미나이 모델 (앞에서부터 시도, 실패하면 다음 모델)
TEXT_MODELS = [m.strip() for m in env(
    "GEMINI_TEXT_MODELS", "gemini-4-hydrogen,gemini-3.8-flash,gemini-3.5-flash").split(",") if m.strip()]
IMAGE_MODELS = [m.strip() for m in env(
    "GEMINI_IMAGE_MODELS", "gemini-3.1-flash-image,gemini-nano-banana-3,gemini-3.1-flash-lite-image").split(",") if m.strip()]
VIDEO_FPS = float(env("GEMINI_VIDEO_FPS", "0.1"))    # 설교 영상은 화면 변화가 적어 10초에 한 장이면 충분

# 썸네일 글씨: gemini_checked = 제미나이가 글씨까지 그리고, 다른 모델이 읽어서 틀리면 코드로 글씨를 얹는다
#             overlay        = 제미나이는 배경 그림만, 글씨는 항상 코드로 얹는다
THUMB_TEXT_MODE = env("THUMB_TEXT_MODE", "gemini_checked")

# A/B 테스트
AB_ENABLED = env("YT_AB_TEST", "on") != "off"
AB_SEQUENCE = env("YT_AB_SEQUENCE", "B,C,A,C,A,B").split(",")  # 올린 다음 날부터 하루씩(미국 태평양 시간 기준)
AB_MIN_IMPRESSIONS = int(env("YT_AB_MIN_IMPRESSIONS", "100"))  # 쌍마다 노출이 이보다 적으면 판정하지 않음
AB_MAX_WAIT_DAYS = int(env("YT_AB_MAX_WAIT_DAYS", "6"))         # 순환이 끝난 뒤 데이터를 기다리는 최대 일수

CHURCH_INFO = (
    "대한예수교장로회 달빛교회 (서울특별시 관악구 은천로 28 가동 2층 156호/봉천역 인근)\n"
    "주일예배 오전 11시 30분"
)
BASE_HASHTAGS = ["#달빛교회", "#봉천역교회", "#관악구교회", "#봉천동교회", "#개혁교회"]
