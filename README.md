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

## License
MIT · Not an official Plaud or Groq product.
