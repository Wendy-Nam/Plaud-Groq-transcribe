# Plaud-Groq-Transcribe

**Transcribe Plaud recordings with Groq Whisper — free, Korean-first, standard library only.**

> 🇬🇧 Full English guide: [README.en.md](README.en.md)
> 🇰🇷 한국어 전체 가이드: [README.ko.md](README.ko.md)

## Quick start

```bash
cp .env.example .env            # add GROQ_API_KEY (free: console.groq.com)

# one-off files
python3 groq_transcribe.py meeting.mp3                 # → transcripts/meeting.txt
python3 groq_transcribe.py a.mp3 b.m4a --lang auto --model whisper-large-v3

# automatic Plaud sync (needs ~/.plaud/tokens-mcp.json)
python3 plaud_sync.py --check
python3 plaud_sync.py                                  # new recordings → transcripts/*.md
```

- Retries 429/5xx and Groq's intermittent `file is empty`; ships a browser User-Agent to avoid Cloudflare `1010`
- Splits files over 24MB with `ffmpeg` (15-min chunks) to stay under Groq's 25MB limit
- Validates downloads so an expired presigned URL fails loudly instead of being "transcribed"
- Optional: LLM summary (`LLM_BASE_URL`), signed webhook (`PLAUD_INBOX_URL`)

Tests: `python3 -m unittest -v`

## Notes Desk integration

On an existing Hermes installation, point `NOTES_DESK_APP_DIR` at your Notes Desk application directory and run `python3 plaud_sync.py --notes-desk --check`. The optional flag uses the installed Notes Desk pipeline for new recordings and generates the **상세 노트**, **요약**, and **스크립트** tabs. Follow the guided setup in the [English guide](README.en.md#3-optional-notes-desk-integration) or [한국어 가이드](README.ko.md#3-notes-desk-연동).

For a browser workspace that accepts files and URLs without Plaud, see [Notes Desk installation](https://github.com/Wendy-Nam/hermes-notes-desk#run-a-document-workspace-on-your-own-server).

## License
MIT · Not an official Plaud or Groq product.
