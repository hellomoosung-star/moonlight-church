#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""내 컴퓨터에서 한 번만 실행: 달빛교회 유튜브 채널 권한(리프레시 토큰)을 받는다.

  python get_refresh_token.py client_secret_XXXX.json

브라우저가 열리면 달빛교회 채널을 관리하는 구글 계정으로 로그인하고, '채널 선택'에서 달빛교회 채널을 고른 뒤 허용한다.
화면에 나온 세 값을 GitHub 저장소 Settings → Secrets and variables → Actions → New repository secret 에 넣는다.
표준 파이썬만 쓰므로 따로 설치할 것이 없다.
"""
import base64
import hashlib
import http.server
import json
import os
import secrets
import sys
import urllib.parse
import urllib.request
import webbrowser

SCOPES = [
    "https://www.googleapis.com/auth/youtube.force-ssl",   # 제목·설명·썸네일 바꾸기
    "https://www.googleapis.com/auth/yt-analytics.readonly",  # 썸네일 노출·클릭률 보고서 읽기
]


def main():
    if len(sys.argv) < 2 or not os.path.exists(sys.argv[1]):
        sys.exit("사용법: python get_refresh_token.py 내려받은_client_secret_파일.json")
    info = json.load(open(sys.argv[1], encoding="utf-8"))
    info = info.get("installed") or info.get("web") or info
    cid, csecret = info["client_id"], info["client_secret"]

    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if q.get("state", [""])[0] == state:
                result["code"] = q.get("code", [""])[0]
                result["error"] = q.get("error", [""])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h2>완료됐습니다. 이 창을 닫고 검은 창(터미널)을 보세요.</h2>".encode())

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{server.server_port}"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": " ".join(SCOPES),
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })
    print("브라우저에서 구글 로그인 창을 엽니다. 안 열리면 아래 주소를 복사해 여세요.\n\n" + url + "\n")
    webbrowser.open(url)
    while "code" not in result and "error" not in result:
        server.handle_request()
    if not result.get("code"):
        sys.exit(f"허용되지 않았습니다: {result.get('error')}")

    data = urllib.parse.urlencode({
        "code": result["code"], "client_id": cid, "client_secret": csecret, "redirect_uri": redirect,
        "grant_type": "authorization_code", "code_verifier": verifier,
    }).encode()
    tok = json.load(urllib.request.urlopen("https://oauth2.googleapis.com/token", data=data))
    if "refresh_token" not in tok:
        sys.exit("리프레시 토큰이 오지 않았습니다. https://myaccount.google.com/permissions 에서 이 앱 권한을 지우고 다시 실행하세요.")

    req = urllib.request.Request("https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
                                 headers={"Authorization": f"Bearer {tok['access_token']}"})
    ch = json.load(urllib.request.urlopen(req)).get("items", [])
    name = ch[0]["snippet"]["title"] if ch else "(채널 없음)"
    print(f"연결된 채널: {name}")
    if not ch or ch[0]["id"] != "UC1qNeyY604e5u4ODeHW1G1Q":
        print("⚠️ 달빛교회 채널이 아닙니다. 다시 실행해서 '채널 선택' 화면에서 달빛교회를 고르세요.")
    print("\nGitHub Secrets에 아래 세 개를 넣으세요 (이 값은 다른 사람에게 보내지 마세요):\n")
    print(f"YT_CLIENT_ID      = {cid}")
    print(f"YT_CLIENT_SECRET  = {csecret}")
    print(f"YT_REFRESH_TOKEN  = {tok['refresh_token']}")


if __name__ == "__main__":
    main()
