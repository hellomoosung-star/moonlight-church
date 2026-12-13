# -*- coding: utf-8 -*-
"""무료 썸네일: 유튜브가 영상에서 자동으로 뽑아 둔 장면 + 코드로 한글 문구를 얹는다.

유튜브는 영상마다 장면 3장(maxres1·2·3, 영상의 약 1/4·2/4·3/4 지점)을 공개 주소로 둔다.
A·B·C에 한 장씩 쓰고, 어둡게 눌러 채널 기존 썸네일처럼 흰 글씨 + 노란 강조 줄을 얹는다.
그림 생성 모델(유료)은 쓰지 않는다.
"""
import io
import os

import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

import config

W, H = 1280, 720
MAX_BYTES = 2 * 1024 * 1024 - 50_000
FRAME_NO = {"A": 2, "B": 1, "C": 3}  # A안에는 영상 한가운데 장면

FONT_PATHS = [
    os.path.join(config.ROOT, "fonts", "thumb.ttf"),  # 원하는 글꼴을 이 이름으로 넣으면 그 글꼴을 쓴다
    "/usr/share/fonts/truetype/nanum/NanumSquareNeo-eHv.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothicExtraBold.ttf",
    "/usr/share/fonts/truetype/nanum/NanumSquareEB.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
]


def font(size):
    for p in FONT_PATHS:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    raise RuntimeError("한글 글꼴이 없습니다. 워크플로에서 fonts-nanum을 설치하세요.")


def fetch_frame(video_id, n):
    """유튜브 자동 장면 n번(1~3). 고화질부터 시도. 못 받으면 None."""
    for name in (f"maxres{n}", f"sd{n}", f"hq{n}"):
        try:
            r = requests.get(f"https://i.ytimg.com/vi/{video_id}/{name}.jpg", timeout=30)
        except requests.RequestException:
            continue
        if r.status_code != 200 or len(r.content) < 3000:
            continue
        img = Image.open(io.BytesIO(r.content)).convert("RGB")
        if img.width >= 400:  # 120x90 '이미지 없음' 그림 거르기
            return img, name
    return None, None


def fit(img):
    """가운데를 기준으로 16:9로 자르고 1280x720으로 (4:3 장면의 위아래 검은 띠도 잘린다)."""
    w, h = img.size
    target = W / H
    if w / h > target:
        nw = int(h * target)
        img = img.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    else:
        nh = int(w / target)
        img = img.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
    return img.resize((W, H), Image.LANCZOS)


def plain_background():
    img = Image.new("RGB", (W, H), (14, 18, 32))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(14 + 20 * t), int(18 + 14 * t), int(32 + 26 * t)))
    return img


def cinematic(img):
    """영상 장면을 영화 포스터처럼: 채도·밝기 낮추고 왼쪽을 어둡게."""
    img = ImageEnhance.Color(img).enhance(0.75)
    img = ImageEnhance.Brightness(img).enhance(0.8)
    img = ImageEnhance.Contrast(img).enhance(1.1)
    return img.filter(ImageFilter.GaussianBlur(1.2))


def overlay(bg, pair):
    """어두운 배경, 위에 작은 본문 표기, 큰 흰 글씨 + 노란 강조 줄."""
    img = bg.copy().convert("RGB")
    shade = Image.new("L", (W, H))
    d = ImageDraw.Draw(shade)
    for x in range(W):
        d.line([(x, 0), (x, H)], fill=int(215 * max(0.0, 1 - x / (W * 0.9))))
    img = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), img, shade)
    img = Image.blend(img, Image.new("RGB", (W, H), (0, 0, 0)), 0.2)
    draw = ImageDraw.Draw(img)

    label = pair.get("thumb_label", "").strip()
    x0, y = 70, 80
    if label:
        f = font(40)
        tw = draw.textlength(label, font=f)
        draw.rounded_rectangle([x0, y, x0 + tw + 44, y + 64], radius=10, fill=(255, 205, 0))
        draw.text((x0 + 22, y + 9), label, font=f, fill=(0, 0, 0))
        y += 110

    lines = [(pair["thumb_line1"], (255, 255, 255)), (pair["thumb_line2"], (255, 214, 0))]
    size = 150
    while size > 70:
        f = font(size)
        if max(draw.textlength(t, font=f) for t, _ in lines) <= W - 2 * x0:
            break
        size -= 6
    f = font(size)
    room = H - y - 50
    gap = int(size * 1.18)
    y = max(y, y + (room - gap * 2) // 2)
    for text, color in lines:
        draw.text((x0, y), text, font=f, fill=color, stroke_width=max(4, size // 22), stroke_fill=(0, 0, 0))
        y += gap
    return img


def to_jpeg(img):
    for q in (92, 88, 84, 78, 70, 60):
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=q, optimize=True, progressive=True)
        if buf.tell() <= MAX_BYTES:
            return buf.getvalue()
    raise RuntimeError("썸네일을 2MB 아래로 줄이지 못했습니다.")


def make(pair, video_id):
    """썸네일 하나. (jpeg_bytes, 정보) 반환."""
    n = FRAME_NO.get(pair["key"], 2)
    frame, name = fetch_frame(video_id, n)
    if frame is None:
        bg, src = plain_background(), "단색 배경(장면을 못 받음)"
    else:
        bg, src = cinematic(fit(frame)), f"영상 장면 {name}"
    return to_jpeg(overlay(bg, pair)), {"key": pair["key"], "background": src}
