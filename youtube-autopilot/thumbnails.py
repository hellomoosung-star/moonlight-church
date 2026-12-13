# -*- coding: utf-8 -*-
"""제미나이로 1280x720 썸네일을 만든다.

gemini_checked: 제미나이가 한글 문구까지 그린다 → 다른 모델이 그림 속 글자를 읽어 문구와 똑같은지 확인
                → 틀리면 제미나이에게 글자 없는 배경만 받아 코드로 한글을 얹는다.
overlay:        처음부터 제미나이 배경 + 코드 글씨.
"""
import io
import json
import os
import re

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from google.genai import types

import config
from gemini_client import generate

W, H = 1280, 720
MAX_BYTES = 2 * 1024 * 1024 - 50_000

STYLE = ("YouTube sermon thumbnail for a Korean Reformed church channel. Cinematic, dark, moody, high contrast, "
         "photorealistic, 16:9. ")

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


def _image_from(res):
    for cand in res.candidates or []:
        for part in (cand.content.parts if cand.content else []) or []:
            if getattr(part, "inline_data", None) and part.inline_data.data:
                return Image.open(io.BytesIO(part.inline_data.data)).convert("RGB")
    return None


def _gen_image(prompt):
    try:
        cfg = types.GenerateContentConfig(response_modalities=["IMAGE"],
                                          image_config=types.ImageConfig(aspect_ratio="16:9"))
    except Exception:  # noqa: BLE001  (오래된 라이브러리)
        cfg = types.GenerateContentConfig(response_modalities=["IMAGE"])
    res, model = generate(config.IMAGE_MODELS, prompt, cfg, "썸네일 그림")
    img = _image_from(res)
    if img is None:
        raise RuntimeError(f"{model}가 그림을 돌려주지 않았습니다.")
    return img, model


def fit(img):
    """가운데를 기준으로 16:9로 자르고 1280x720으로."""
    w, h = img.size
    target = W / H
    if w / h > target:
        nw = int(h * target)
        img = img.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    else:
        nh = int(w / target)
        img = img.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
    return img.resize((W, H), Image.LANCZOS)


def _norm(s):
    return re.sub(r"[^0-9A-Za-z가-힣]", "", s or "")


def read_text(img):
    """그림 속 글자를 다른 모델로 읽는다."""
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    cfg = types.GenerateContentConfig(response_mime_type="application/json", temperature=0)
    parts = [types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg"),
             types.Part(text='이 그림에 적힌 글자를 보이는 그대로 모두 옮겨 적어라. 고치거나 추측하지 마라. '
                             '깨지거나 뭉개진 글자는 ?로 적어라. JSON으로: {"text": "..."}')]
    res, _ = generate(config.TEXT_MODELS, [types.Content(role="user", parts=parts)], cfg, "썸네일 글자 확인")
    try:
        return json.loads(res.text).get("text", "")
    except Exception:  # noqa: BLE001
        return res.text or ""


def text_ok(read, pair):
    got = _norm(read)
    want = [_norm(pair["thumb_line1"]), _norm(pair["thumb_line2"])]
    return "?" not in (read or "") and all(w and w in got for w in want)


def overlay(bg, pair):
    """채널 기존 썸네일처럼: 어두운 배경, 위에 작은 본문 표기, 큰 흰 글씨 + 노란 강조 줄."""
    img = bg.copy().convert("RGB")
    # 글씨 쪽(왼쪽)을 어둡게
    shade = Image.new("L", (W, H))
    d = ImageDraw.Draw(shade)
    for x in range(W):
        d.line([(x, 0), (x, H)], fill=int(205 * max(0.0, 1 - x / (W * 0.85))))
    img = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), img, shade)
    img = Image.blend(img, Image.new("RGB", (W, H), (0, 0, 0)), 0.15)
    draw = ImageDraw.Draw(img)

    label = pair.get("thumb_label", "").strip()
    x0, y = 70, 90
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
    room = H - y - 60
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


def make(pair):
    """썸네일 하나. (jpeg_bytes, 정보) 반환."""
    info = {"key": pair["key"]}
    if config.THUMB_TEXT_MODE == "gemini_checked":
        prompt = (STYLE + pair["image_prompt"] + "\n\nAdd large bold Korean text, exactly as written, nothing else:\n"
                  f'Small yellow label at top-left: "{pair.get("thumb_label", "")}"\n'
                  f'Big white headline line 1: "{pair["thumb_line1"]}"\n'
                  f'Big yellow headline line 2: "{pair["thumb_line2"]}"\n'
                  "Thick black outline around the letters, very readable on a phone. "
                  "Spell every Korean character exactly. No other words, no logos, no watermark.")
        try:
            img, model = _gen_image(prompt)
            img = fit(img)
            read = read_text(img)
            info.update(image_model=model, read_back=read)
            if text_ok(read, pair):
                info["text_by"] = "gemini"
                return to_jpeg(img), info
            print(f"[썸네일 {pair['key']}] 제미나이 글씨가 문구와 다름 → 코드로 글씨를 얹습니다. 읽힌 글자: {read!r}")
        except Exception as err:  # noqa: BLE001
            print(f"[썸네일 {pair['key']}] 글씨 포함 생성 실패: {err}")
    bg_prompt = (STYLE + pair["image_prompt"] + "\n\nAbsolutely no text, no letters, no logos, no watermark. "
                 "Keep the left half dark and simple so big text can be placed there.")
    bg, model = _gen_image(bg_prompt)
    info.update(image_model=model, text_by="code")
    return to_jpeg(overlay(fit(bg), pair)), info
