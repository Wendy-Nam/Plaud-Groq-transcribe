# Plaud-Groq-Transcribe

**Plaud 녹음을 Groq Whisper로 자동 전사하는 파이프라인.** 회의·코칭·인터뷰·세일즈콜 녹음을 한국어 텍스트/마크다운 노트로 바꿉니다.

> 범용화된 버전입니다. 개인정보(이메일·계정·내부 경로)는 제거했습니다.

## 특징

- **무료** — Groq 무료 티어(`whisper-large-v3-turbo` / `whisper-large-v3`)
- **한국어 기본** — `language=ko` 고정으로 정확도 확보 (`--lang auto`로 자동 감지)
- **의존성 없음** — 파이썬 3.9+ 표준 라이브러리만 사용. 24MB 초과 파일 분할에만 `ffmpeg` 필요
- **실전 함정 대응 내장** — Cloudflare UA 차단, 간헐적 `file is empty`, 429/5xx 재시도, presigned URL 오류 응답 감지, 25MB 한도 자동 분할
- **자동 동기화** — Plaud 신규 녹음 감지 → 전사 → 마크다운 노트, (선택) LLM 요약·웹훅

## 구성

| 파일 | 역할 |
|---|---|
| `groq_transcribe.py` | 로컬 오디오 → 텍스트 CLI. `plaud_sync.py`가 import해서 쓰는 공용 Groq 클라이언트 |
| `plaud_sync.py` | Plaud API에서 신규 녹음 수집 → 전사 → 노트 저장 (크론용) |
| `.env.example` | 설정 템플릿 |
| `tests/` | 오프라인 단위 테스트 (`python3 -m unittest`) |

```
Plaud API (files) → presigned URL → 오디오 다운로드·검증
        ↓  (24MB 초과 시 ffmpeg 15분 분할)
Groq Whisper  ← 브라우저 UA · 재시도
        ↓
transcripts/<날짜>_<제목>_<id>.md  → (선택) LLM 요약 삽입 → (선택) 웹훅 / stdout 요약
```

## 설치

```bash
git clone https://github.com/Wendy-Nam/Plaud-Groq-transcribe.git
cd Plaud-Groq-transcribe
cp .env.example .env    # GROQ_API_KEY 입력
```

## 1) 파일 전사: `groq_transcribe.py`

```bash
python3 groq_transcribe.py meeting.mp3
# → transcripts/meeting.txt

python3 groq_transcribe.py a.mp3 b.m4a --out-dir ./out          # 여러 파일
python3 groq_transcribe.py lecture.mp3 -o lecture.txt \
    --model whisper-large-v3 --lang en                         # 정확도 우선 · 영어
```

출력 폴더는 자동 생성됩니다. 이미 전사본이 있으면 건너뛰며(`--force`로 재전사), 실패가 있으면 종료 코드 1을 돌려줍니다.

```
전사 중: coaching1.mp3 (4,600,000 bytes)
전사 성공: 12,340자 → transcripts/coaching1.txt
```

## 2) 자동 동기화: `plaud_sync.py`

Plaud OAuth 토큰 파일이 필요합니다 (기본 `~/.plaud/tokens-mcp.json`, `access_token`·`refresh_token`·`expires_at`(ms) 포함). 만료 1시간 전부터 자동 갱신합니다.

```bash
python3 plaud_sync.py --check       # 최근 목록과 신규 여부만 확인
python3 plaud_sync.py --mark-seen   # 처음 한 번: 과거 녹음은 건너뛰고 싶을 때
python3 plaud_sync.py --limit 1     # 1건만 시험 처리
python3 plaud_sync.py               # 신규 전체 처리
```

| 옵션 | 설명 |
|---|---|
| `--check` / `--dry-run` | 변경 없이 확인 |
| `--mark-seen` | 전사 없이 현재 목록을 처리 완료로 표시 |
| `--retry-all` | 처리 기록 무시하고 재전사 |
| `--limit N` | 이번 실행 최대 N건 |
| `--no-summary` | LLM 요약 건너뛰기 |
| `--model M` | Groq 모델 지정 |

크론 예시 (15분마다, 출력이 있을 때만 메일/알림):

```cron
*/15 * * * * cd /path/to/Plaud-Groq-transcribe && /usr/bin/python3 plaud_sync.py
```

신규 건이 없으면 아무것도 출력하지 않고, 처리하면 한 줄 요약, 실패하면 `⚠️`로 시작하는 메시지를 출력합니다. 중복 실행은 락 파일로 막습니다.

### 선택 기능

- **LLM 요약** — `LLM_BASE_URL`(OpenAI 호환)을 설정하면 노트에 요약·결정 사항·할 일이 추가됩니다. 세일즈콜로 판단되면 고객/페인포인트/제안/반론/다음 액션/회고 구성으로 정리합니다.
- **웹훅** — `PLAUD_INBOX_URL`을 설정하면 노트마다 JSON 이벤트를 POST합니다. `PLAUD_INBOX_SECRET`이 있으면 `X-Webhook-Timestamp`·`X-Webhook-Signature-V2`(HMAC-SHA256 of `ts.body`) 헤더를 붙입니다. 전송 실패 시 stdout 요약으로 대신합니다.

전체 설정은 [`.env.example`](.env.example) 참고.

## 3) Notes Desk 연동

Notes Desk 전사 작업이 설치된 환경에서 실행하세요. Hermes를 쓰고 있다면 보통 Hermes 컨테이너 안입니다. Notes Desk에 맞는 Python 환경과 AI 제공자 설정을 사용하세요.

```bash
export NOTES_DESK_APP_DIR=/opt/data/apps/notes-desk
python3 plaud_sync.py --notes-desk --check
python3 plaud_sync.py --notes-desk --limit 1
```

`--notes-desk`는 같은 Python으로 설치된 Notes Desk 전사 파이프라인을 실행합니다. 기존 `PLAUD_TOKEN_PATH`와 `PLAUD_STATE_DIR`를 사용하면 계정과 처리 기록을 이어갈 수 있습니다. 웹 앱의 경로와 맞추려면 `NOTES_DESK_INBOX_DIR`와 `NOTES_DESK_AUDIO_DIR`를 지정하세요. 각각의 기본값은 기존 `PLAUD_OUTPUT_DIR`와 `PLAUD_AUDIO_DIR`입니다. 계정당 동기화 작업은 하나만 운영하고, 기존 cron이나 Hermes 작업 명령에 `--notes-desk`를 붙이면 새 녹음이 Notes Desk로 들어갑니다.

`--check`, `--dry-run`, `--limit`, `--model`, `--mark-seen`, `--retry-all`을 사용할 수 있습니다. **상세 노트**, **요약**, **스크립트** 생성에는 Notes Desk의 AI 제공자 설정을 사용합니다. `--no-summary`는 단독 동기화에서 쓸 수 있습니다. 이미 전사한 마크다운은 [Notes Desk의 기존 보관함 가져오기](https://github.com/Wendy-Nam/hermes-notes-desk/blob/main/README.ko.md#plaud-연결-방법)를 따라 추가하세요.

Plaud 없이 파일과 URL을 정리하려면 서버에 [Notes Desk 자료 요약실](https://github.com/Wendy-Nam/hermes-notes-desk/blob/main/README.ko.md#내-서버에-자료-요약실-열기)을 열어 사용하세요.

## 함정 & 해결 (실전 검증)

1. **presigned URL 오염** — Plaud URL은 1,700자 이상(대부분 `X-Amz-Security-Token`)이라 손으로 옮기면 깨지기 쉽습니다(HTTP 400/403). 수동으로 받을 땐 `curl -sL -o out.mp3 "$(cat url.txt)"` 후 `head -c3 out.mp3`가 `ID3`인지 확인. `plaud_sync.py`는 다운로드한 내용이 `<?xml`/`<Error>` 같은 오류 응답이면 실패로 처리합니다.
2. **Groq `file is empty` (간헐)** — 정상 파일에도 가끔 발생. 자동으로 20→40→80초 간격 최대 3회 재시도합니다.
3. **Groq 403 `error code: 1010`** — Cloudflare가 기본 `urllib` UA를 차단. 브라우저 UA를 내장했습니다.
4. **25MB 업로드 한도** — 24MB 이상이면 16kHz mono 64kbps MP3로 재인코딩하며 15분 단위로 분할합니다(Plaud가 `.mp3` 이름으로 Ogg를 주는 경우가 있어 `-c copy` 대신 재인코딩).

## 테스트

```bash
python3 -m unittest -v
```

## 라이선스 / 면책

MIT. 개인 사용 목적으로 개발했으며 Plaud·Groq 공식 제품이 아닙니다.
