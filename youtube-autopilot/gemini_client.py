# -*- coding: utf-8 -*-
"""제미나이 호출 공통 부분: 모델을 앞에서부터 시도하고, 안 되면 다음 모델로 넘어간다."""
import os
import time

from google import genai
from google.genai import types

_client = None


def client():
    global _client
    if _client is None:
        key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not key:
            raise RuntimeError("GEMINI_API_KEY가 없습니다. 저장소 Settings → Secrets에 넣어 주세요.")
        _client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=600_000))
    return _client


def explain(err):
    low = str(err).lower()
    if "api key not valid" in low or "api_key_invalid" in low:
        return "제미나이 API 키가 올바르지 않습니다."
    if "resource_exhausted" in low or "quota" in low or "429" in low:
        return "제미나이 사용 한도를 넘었거나, 이 모델은 결제가 연결된 키에서만 됩니다."
    if "not found" in low or "404" in low:
        return "이 이름의 모델이 없습니다."
    if "unavailable" in low or "503" in low or "overloaded" in low:
        return "제미나이 서버가 혼잡합니다."
    return str(err)[:300]


def generate(models, contents, config, what):
    """models를 차례로 시도. (응답, 쓴 모델) 반환."""
    errors = []
    for model in models:
        for attempt in range(2):
            try:
                res = client().models.generate_content(model=model, contents=contents, config=config)
                return res, model
            except Exception as err:  # noqa: BLE001
                msg = explain(err)
                errors.append(f"{model}: {msg}")
                print(f"[{what}] {model} 실패: {msg}")
                low = str(err).lower()
                if "503" in low or "unavailable" in low or "overloaded" in low:
                    time.sleep(20)
                    continue
                break
    raise RuntimeError(f"{what}: 모든 모델이 실패했습니다 → " + " / ".join(errors))
