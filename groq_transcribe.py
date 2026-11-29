#!/usr/bin/env python3
"""Groq Whisper로 로컬 오디오 파일을 전사합니다 (표준 라이브러리만 사용).

- Cloudflare UA 차단(403 error code 1010)을 피하는 브라우저 User-Agent 포함
- 429/5xx·네트워크 오류·간헐적 `file is empty` 400은 자동 재시도
- 업로드 한도를 넘는 파일은 ffmpeg로 15분 단위 분할 후 이어 붙임

Usage:
    python3 groq_transcribe.py meeting.mp3
    python3 groq_transcribe.py a.mp3 b.m4a --out-dir ./out
    python3 groq_transcribe.py lecture.mp3 -o lecture.txt --model whisper-large-v3 --lang en
    python3 groq_transcribe.py lecture.mp3 ./out/lecture.txt whisper-large-v3   # 구버전 문법도 지원

GROQ_API_KEY는 환경변수 또는 ./.env 파일에서 읽습니다.
plaud_sync.py가 이 모듈을 그대로 import해 씁니다.
"""
import argparse
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid

GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
DEFAULT_MODEL = "whisper-large-v3-turbo"
DEFAULT_LANG = "ko"
# 필수: 기본 urllib UA는 Cloudflare 403 error code 1010으로 차단된다.
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
MAX_SINGLE_MB = 24.0          # Groq 무료 티어 업로드 한도 25MB에 여유를 둔 값
CHUNK_SECONDS = 900           # 분할 단위 (15분 ≈ 64kbps mono 기준 7MB)
RETRIES = 3
RETRY_BASE_SECONDS = 20       # 20s → 40s → 80s
RETRY_STATUS = (408, 429, 500, 502, 503, 504)


def load_dotenv(path=None):
    """KEY=VALUE 형식의 .env를 읽어 아직 설정되지 않은 환경변수만 채운다.

    순서: 인자 → $ENV_FILE → ./.env → 스크립트 폴더의 .env (처음 찾은 파일 하나)
    """
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    for cand in (path, os.environ.get("ENV_FILE"), ".env", here):
        if cand and os.path.isfile(cand):
            path = cand
            break
    else:
        return
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def groq_key():
    load_dotenv()
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GROQ_API_KEY가 환경변수나 .env에 없습니다 (발급: console.groq.com)")
    return key


def build_multipart(fields, filename, data, content_type):
    boundary = "----groq" + uuid.uuid4().hex
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
             for k, v in fields]
    safe_fn = filename.replace('"', "_")
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{safe_fn}"\r\n'
                 f"Content-Type: {content_type}\r\n\r\n".encode())
    parts.append(data)
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    return boundary, b"".join(parts)


def _retryable(err):
    if isinstance(err, urllib.error.HTTPError):
        if err.code in RETRY_STATUS:
            return True
        # Groq가 간헐적으로 정상 파일에 400 "file is empty"를 돌려준다.
        return err.code == 400 and "file is empty" in getattr(err, "body", "")
    return isinstance(err, (urllib.error.URLError, TimeoutError, ConnectionError))


def transcribe_bytes(data, filename, key, model=None, language=None, log=print):
    """오디오 바이트 하나를 Groq에 올려 텍스트를 돌려준다. 실패 시 예외."""
    model = model or os.environ.get("GROQ_MODEL") or DEFAULT_MODEL
    language = language or os.environ.get("PLAUD_LANG") or DEFAULT_LANG
    ctype = mimetypes.guess_type(filename)[0] or "audio/mpeg"
    fields = [("model", model), ("temperature", "0"), ("response_format", "json")]
    if language != "auto":
        fields.append(("language", language))
    boundary, body = build_multipart(fields, filename, data, ctype)
    headers = {"Authorization": f"Bearer {key}",
               "Content-Type": f"multipart/form-data; boundary={boundary}",
               "Accept": "application/json", "User-Agent": UA}
    for attempt in range(RETRIES + 1):
        req = urllib.request.Request(GROQ_URL, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.load(r).get("text", "")
        except Exception as e:  # noqa: BLE001
            if isinstance(e, urllib.error.HTTPError):
                try:
                    e.body = e.read().decode("utf-8", "replace")[:400]
                except Exception:  # noqa: BLE001
                    e.body = ""
            if attempt == RETRIES or not _retryable(e):
                detail = getattr(e, "body", "")
                raise RuntimeError(f"Groq 전사 실패: {e} {detail}".strip()) from e
            wait = RETRY_BASE_SECONDS * 2 ** attempt
            retry_after = getattr(e, "headers", None) and e.headers.get("retry-after")
            if retry_after and retry_after.isdigit():
                wait = max(wait, int(retry_after))
            log(f"Groq 오류({e}), {wait}초 후 재시도 {attempt + 1}/{RETRIES}")
            time.sleep(wait)


def split_audio(path, out_dir, seconds=None):
    seconds = seconds or CHUNK_SECONDS
    if not shutil.which("ffmpeg"):
        raise RuntimeError(f"{MAX_SINGLE_MB:.0f}MB 초과 파일 분할에 ffmpeg가 필요합니다")
    # 재인코딩: Plaud가 .mp3 이름으로 Ogg를 주는 경우가 있어 -c copy는 실패한다.
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000",
         "-c:a", "libmp3lame", "-b:a", "64k", "-segment_time", str(seconds),
         "-f", "segment", os.path.join(out_dir, "chunk_%03d.mp3")],
        check=True)
    return sorted(os.path.join(out_dir, x) for x in os.listdir(out_dir) if x.startswith("chunk_"))


def transcribe_file(path, key=None, model=None, language=None, log=print):
    """파일 하나를 전사한다. 한도를 넘으면 분할 후 순서대로 이어 붙인다."""
    key = key or groq_key()
    size_mb = os.path.getsize(path) / 1024 / 1024
    if size_mb < MAX_SINGLE_MB:
        with open(path, "rb") as f:
            return transcribe_bytes(f.read(), os.path.basename(path), key, model, language, log)
    log(f"{size_mb:.1f}MB → {CHUNK_SECONDS // 60}분 단위로 분할")
    with tempfile.TemporaryDirectory(prefix="groq-chunks-") as tmp:
        chunks = split_audio(path, tmp)
        texts = []
        for i, chunk in enumerate(chunks, 1):
            with open(chunk, "rb") as f:
                texts.append(transcribe_bytes(f.read(), os.path.basename(chunk), key, model, language, log))
            log(f"청크 {i}/{len(chunks)} 완료")
    return "\n\n".join(t.strip() for t in texts if t and t.strip())


def transcribe(audio_path, out_path=None, model=DEFAULT_MODEL, language=DEFAULT_LANG):
    """구버전 호환 API: 파일을 전사해 out_path(기본 transcripts/<이름>.txt)에 저장하고 텍스트 반환.
    실패하면 None (구버전과 동일)."""
    if out_path is None:
        out_path = os.path.join("transcripts", os.path.splitext(os.path.basename(audio_path))[0] + ".txt")
    try:
        text = transcribe_file(audio_path, model=model, language=language)
    except Exception as e:  # noqa: BLE001
        print(f"실패: {e}")
        return None
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"전사 성공: {len(text):,}자\n저장: {out_path}")
    return text


def _legacy_argv(argv):
    """구버전 문법 `<audio> [out.txt] [model]`을 새 옵션으로 변환."""
    if 2 <= len(argv) <= 3 and not any(a.startswith("-") for a in argv) and argv[1].endswith(".txt"):
        new = [argv[0], "-o", argv[1], "--force"]
        if len(argv) == 3:
            new += ["--model", argv[2]]
        return new
    return argv


def main(argv=None):
    argv = _legacy_argv(list(sys.argv[1:] if argv is None else argv))
    ap = argparse.ArgumentParser(description="Groq Whisper로 오디오 파일 전사")
    ap.add_argument("audio", nargs="+", help="오디오 파일 경로 (mp3, m4a, wav, ogg …)")
    ap.add_argument("-o", "--output", help="출력 파일 경로 (입력이 1개일 때만)")
    ap.add_argument("--out-dir", default="transcripts", help="출력 폴더 (기본: ./transcripts)")
    ap.add_argument("--model", help=f"Groq 모델 (기본: $GROQ_MODEL 또는 {DEFAULT_MODEL}; 정확도 우선: whisper-large-v3)")
    ap.add_argument("--lang", help=f"언어 코드 (기본: $PLAUD_LANG 또는 {DEFAULT_LANG}; 자동 감지: auto)")
    ap.add_argument("--force", action="store_true", help="이미 전사본이 있어도 다시 전사")
    args = ap.parse_args(argv)
    if args.output and len(args.audio) > 1:
        ap.error("-o/--output은 입력 파일이 1개일 때만 쓸 수 있습니다 (여러 개면 --out-dir)")

    try:
        key = groq_key()
    except RuntimeError as e:
        print(f"ERR: {e}", file=sys.stderr)
        return 2

    failed = 0
    for audio in args.audio:
        if not os.path.isfile(audio):
            print(f"ERR: 오디오 없음 {audio}", file=sys.stderr)
            failed += 1
            continue
        base = os.path.splitext(os.path.basename(audio))[0]
        out_path = args.output or os.path.join(args.out_dir, base + ".txt")
        if os.path.exists(out_path) and not args.force:
            print(f"건너뜀(이미 있음): {out_path}  — 다시 하려면 --force")
            continue
        print(f"전사 중: {audio} ({os.path.getsize(audio):,} bytes)")
        try:
            text = transcribe_file(audio, key, args.model, args.lang)
        except Exception as e:  # noqa: BLE001
            print(f"실패: {audio}: {e}", file=sys.stderr)
            failed += 1
            continue
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"전사 성공: {len(text):,}자 → {out_path}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
