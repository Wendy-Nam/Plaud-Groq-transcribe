# Plaud-Groq-Transcribe

**Automatically transcribe Plaud voice recordings using Groq Whisper.** Turn meetings, coaching sessions, and interviews into text — free, Korean-friendly, and production-tested.

> 🇬🇧 Full English guide: [README.en.md](README.en.md)
> 🇰🇷 한국어 전체 가이드: [README.ko.md](README.ko.md)

---

## Why use this

- **Free** — Runs on Groq's free tier (`whisper-large-v3`). No OpenAI or runtime cost.
- **Korean-accurate** — `language="ko"` for accurate Korean meetings/coaching/interviews.
- **Simple** — Pure Python standard library (no `requests` required). One-line setup.
- **Battle-tested workarounds included** — handles the presigned-URL poisoning and Cloudflare blocks that most tutorials skip.
- **Extensible** — auto-splits >25MB files and can upload results to Google Drive.

---

## Quick start

```bash
export GROQ_API_KEY="gsk_..."
mkdir -p transcripts

# Default (fast model)
python3 groq_transcribe.py meeting.mp3

# Accuracy-first + custom output path
python3 groq_transcribe.py lecture.mp3 ./out/lecture.txt whisper-large-v3
```

Output is saved to `transcripts/<basename>.txt`.

---

## Pipeline

This repository now includes a production-ready sync pipeline (`plaud_sync.py`) that automates the entire workflow from Plaud to transcribed Markdown notes.

### Sync Pipeline Features
- **Automated token refresh**: Handles Plaud OAuth tokens automatically
- **Presigned URL handling**: Solves the 1,700+ character URL issue by saving to file and verifying integrity
- **File splitting**: Splits recordings >25MB into 15-minute chunks for Groq processing
- **Groq Whisper integration**: Uses `whisper-large-v3-turbo` (free tier) with Cloudflare bypass headers
- **Markdown generation**: Creates structured transcripts with summaries, action items, and sales call analysis
- **Event delivery**: Pushes results to your inbox via webhook (or falls back to stdout)
- **State management**: Tracks processed recordings to avoid duplicates

### Quick Sync Usage
```bash
# Clone this repo next to your Plaud client config
export PLAUD_TOKEN_PATH=$HOME/.plaud/tokens-mcp.json
export GROQ_API_KEY=gsk_...
export PLAUD_LANG=ko

# Run once (dev mode - see logs)
python3 plaud_sync.py --check

# Real sync (process all new recordings)
python3 plaud_sync.py
```
```bash
# Clone this repo next to your Plaud client config
export PLAUD_TOKEN_PATH=$HOME/.plaud/tokens-mcp.json
export GROQ_API_KEY=gsk_...
export PLAUD_LANG=ko

# Run once (dev mode - see logs)
python3 plaud_sync.py --check

# Real sync (process all new recordings)
python3 plaud_sync.py
```


```
Plaud (list_files) → presigned_url → download MP3
        ↓
Groq Whisper (large-v3)  ← watch for presigned URL poisoning
        ↓
Transcript text (.txt) → (optional) Google Drive
```

---

## Common pitfalls (solved)

1. **Presigned URL poisoning** — Plaud URLs exceed 1,700 chars (mostly `X-Amz-Security-Token`). Pasting them by hand into code breaks one character → HTTP 400/403. **Fix**: save URL to a file, download with `curl -sL -o out.mp3 "$(cat url.txt)"`, verify `head -c3` returns `ID3`.
2. **Groq `file is empty`** — retry after 1–2 min, split files >15MB, max 3 attempts.
3. **Groq 403 `error code: 1010`** = Cloudflare blocking default `urllib` UA → set a browser User-Agent (bundled in the script).
4. **25MB Groq limit** — Plaud ~0.23MB/min → ~109 min/file cap. Split with `ffmpeg -c copy -segment_time 1200` (20-min chunks).

---

## License
MIT

## Disclaimer
Built for personal use. Not an official Plaud or Groq product.
