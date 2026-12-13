# 유튜브 설교 영상 자동 관리

달빛교회 채널에 새 설교 영상이 올라오면 GitHub가 알아서 처리한다.

1. 새 설교 영상(쇼츠 제외, 15분 이상, 2026-12-13 이후 공개)을 찾는다. 그 전 영상은 절대 건드리지 않는다.
2. 제미나이가 영상을 직접 보고 듣고, 제목·썸네일 문구 3쌍(A·B·C)과 타임라인 설명글 1개를 쓴다.
3. 제미나이 이미지 모델이 썸네일 3장을 그린다. 다른 모델이 그림 속 한글을 다시 읽어 보고,
   한 글자라도 틀리면 글씨 없는 배경을 다시 받아 코드로 한글을 얹는다(나눔 글꼴).
4. live 모드에서는 원래 제목·설명·썸네일을 백업한 뒤 A안을 바로 적용한다.
5. 다음 날부터 6일 동안 하루씩 B → C → A → C → A → B로 바꿔 끼운다(하루 기준은 유튜브 통계와 같은 미국 태평양 시간, 한국 오후 5시 무렵 교체).
6. 순환이 끝나면 유튜브 보고서의 썸네일 노출수·클릭률로 가장 높은 쌍을 골라 고정한다.

목사님이 중간에 제목을 직접 바꾸면 그 영상의 테스트는 멈추고 더는 손대지 않는다.

## 처음 한 번 설정 (PC에서)

### 1. 제미나이 키 넣기
저장소 Settings → Secrets and variables → Actions → New repository secret
- 이름 `GEMINI_API_KEY`, 값은 AI Studio 키 (네이버 블로그 저장소에 넣은 것과 같은 키)
- 썸네일 그림 모델은 무료 한도가 없어 결제가 연결된 키여야 한다.

### 2. 시험해 보기 (채널은 안 바뀜)
Actions → "유튜브 설교 영상 자동 관리" → Run workflow → 할 일 `try`, 영상 ID `YrAvoKo8x24` → Run.
끝나면 실행 화면 아래 Summary에 제목·설명글이, Artifacts에 썸네일 3장이 있다.

### 3. 유튜브 연결 (구글 클라우드)
1. https://console.cloud.google.com 에서 새 프로젝트를 만든다.
2. "API 및 서비스 → 라이브러리"에서 YouTube Data API v3, YouTube Reporting API를 사용 설정한다.
3. "OAuth 동의 화면"(Google 인증 플랫폼): 외부, 앱 이름 아무거나, 테스트 사용자에 내 구글 계정 추가.
   그다음 게시 상태를 "프로덕션으로 푸시"한다. 테스트 상태로 두면 7일마다 연결이 끊긴다.
   (검증 안 된 앱이라는 경고가 나와도 내 계정만 쓰므로 "고급 → 이동"으로 넘어가면 된다.)
4. "사용자 인증 정보 → OAuth 클라이언트 ID 만들기 → 데스크톱 앱" → JSON 내려받기.
5. PC에서 이 폴더의 `get_refresh_token.py`를 내려받아 실행한다:
   `python get_refresh_token.py 내려받은파일.json`
   브라우저에서 로그인하고 채널 선택 화면에서 "대한예수교장로회 달빛교회"를 고른다.
6. 화면에 나온 `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` 세 개를 1번처럼 Secrets에 넣는다.

### 4. 실제로 켜기
Settings → Secrets and variables → Actions → Variables 탭 → New repository variable
- 이름 `YT_AUTOPILOT_MODE`, 값 `live`

끄려면 이 값을 `dry_run`으로 바꾸거나 지운다.

## 되돌리기
Actions → Run workflow → 할 일 `restore`, 영상 ID 입력 → 원래 제목·설명·썸네일로 돌아간다.

## 바꿀 수 있는 값 (Variables)
| 이름 | 기본값 | 뜻 |
|---|---|---|
| `YT_AUTOPILOT_MODE` | `dry_run` | `live`면 실제 적용 |
| `YT_START_DATE` | `2026-12-13` | 이 날(한국 날짜) 이후 영상만 |
| `YT_AB_TEST` | `on` | `off`면 A안만 적용하고 끝 |
| `THUMB_TEXT_MODE` | `gemini_checked` | `overlay`면 글씨는 항상 코드로 |
| `GEMINI_TEXT_MODELS` | `gemini-4-hydrogen,gemini-3.8-flash,gemini-3.5-flash` | 영상 분석 모델 순서 |
| `GEMINI_IMAGE_MODELS` | `gemini-3.1-flash-image,gemini-nano-banana-3,gemini-3.1-flash-lite-image` | 썸네일 모델 순서 |

## 알아둘 점
- 비용: 영상 분석은 무료 모델로 한다. 썸네일 그림은 장당 약 0.03~0.07달러, 글씨가 틀려 다시 그리면 한 장 더. 영상 하나에 많아야 0.4달러쯤.
- 유튜브 할당량: 하루 10,000단위 중 새 영상 처리 약 110, 하루 교체 약 100. 넉넉하다.
- A/B는 유튜브 스튜디오의 "테스트 및 비교"가 아니다(그 기능은 공개 API가 없다). 하루씩 바꿔 끼우는 방식이라
  요일·업로드 직후 효과가 섞인다. 그래서 올린 날은 빼고, 각 안을 서로 다른 날에 두 번씩 배치했다.
- 노출이 쌍마다 100회가 안 되면 판정하지 않고 A안(제미나이 추천안)으로 고정한다. 지금 채널 규모면 이 경우가 꽤 있을 수 있다.
- 클릭률 보고서는 유튜브 연결 후 처음 실행할 때 만들어지고, 그날부터 데이터가 쌓인다. 데이터는 하루이틀 늦게 나온다.
- 처리 기록·썸네일·원래 제목 백업은 `yt-autopilot-state` 브랜치에 저장된다. 홈페이지 `main`에는 기록을 쓰지 않는다.
