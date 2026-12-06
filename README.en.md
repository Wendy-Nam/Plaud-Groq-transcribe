# Plaud-Groq-Transcribe

**Automatically transcribe Plaud recordings with Groq Whisper.** Turns meetings, coaching sessions, interviews and sales calls into text / Markdown notes. Korean by default.

> This is the generalized version; personal data (emails, accounts, internal paths) has been removed.

## Features

- **Free** — Groq free tier (`whisper-large-v3-turbo` / `whisper-large-v3`)
- **Korean by default** — pins `language=ko` for accuracy (`--lang auto` to auto-detect)
- **No dependencies** — Python 3.9+ standard library only; `ffmpeg` is needed only to split files over 24MB
- **Production pitfalls handled** — Cloudflare UA block, intermittent `file is empty`, 429/5xx retries, detection of presigned-URL error responses, automatic splitting for the 25MB limit
- **Auto sync** — detect new Plaud recordings → transcribe → Markdown note, with optional LLM summary and webhook

## Layout

| File | Role |
|---|---|
| `groq_transcribe.py` | Local audio → text CLI; also the shared Groq client imported by `plaud_sync.py` |
| `plaud_sync.py` | Fetch new Plaud recordings → transcribe → save notes (cron-friendly) |
| `.env.example` | Configuration template |
| `tests/` | Offline unit tests (`python3 -m unittest`) |

```
Plaud API (files) → presigned URL → download + validate audio
        ↓  (>24MB: ffmpeg split into 15-min chunks)
Groq Whisper  ← browser UA · retries
        ↓
transcripts/<date>_<title>_<id>.md → (optional) LLM summary → (optional) webhook / stdout summary
```

## Install

```bash
git clone https://github.com/Wendy-Nam/Plaud-Groq-transcribe.git
cd Plaud-Groq-transcribe
cp .env.example .env    # fill in GROQ_API_KEY
```

## 1) Transcribe files: `groq_transcribe.py`

```bash
python3 groq_transcribe.py meeting.mp3
# → transcripts/meeting.txt

python3 groq_transcribe.py a.mp3 b.m4a --out-dir ./out          # multiple files
python3 groq_transcribe.py lecture.mp3 -o lecture.txt \
    --model whisper-large-v3 --lang en                         # accuracy-first, English
```

The output folder is created automatically. Existing transcripts are skipped (use `--force` to redo), and the exit code is 1 if any file failed.

## 2) Auto sync: `plaud_sync.py`

Requires a Plaud OAuth token file (default `~/.plaud/tokens-mcp.json` with `access_token`, `refresh_token`, `expires_at` in ms). It is refreshed automatically within an hour of expiry.

```bash
python3 plaud_sync.py --check       # list recent recordings and which are new
python3 plaud_sync.py --mark-seen   # first run: skip your back catalogue
python3 plaud_sync.py --limit 1     # try a single recording
python3 plaud_sync.py               # process everything new
```

| Flag | Meaning |
|---|---|
| `--check` / `--dry-run` | Inspect without changes |
| `--mark-seen` | Mark current list as done without transcribing |
| `--retry-all` | Ignore state and re-transcribe |
| `--limit N` | Process at most N this run |
| `--no-summary` | Skip LLM summary |
| `--model M` | Groq model |

Cron example (every 15 min; cron mails/forwards output only when there is any):

```cron
*/15 * * * * cd /path/to/Plaud-Groq-transcribe && /usr/bin/python3 plaud_sync.py
```

Prints nothing when there is nothing new, a one-line summary per run otherwise, and a `⚠️` line on failures. A lock file prevents overlapping runs.

### Optional

- **LLM summary** — set `LLM_BASE_URL` (OpenAI-compatible) to append summary, decisions and to-dos to each note. Sales calls get a dedicated layout (customer, pain points, pitch, objections, next actions, self-review).
- **Webhook** — set `PLAUD_INBOX_URL` to POST a JSON event per note. With `PLAUD_INBOX_SECRET`, requests carry `X-Webhook-Timestamp` and `X-Webhook-Signature-V2` (HMAC-SHA256 of `ts.body`). Falls back to the stdout summary on failure.

See [`.env.example`](.env.example) for every setting.

## 3) Optional Notes Desk integration

Run the commands where an installed Notes Desk pipeline is available, normally inside your Hermes container. Use the Python environment and provider settings for that Notes Desk installation.

```bash
export NOTES_DESK_APP_DIR=/opt/data/apps/notes-desk
python3 plaud_sync.py --notes-desk --check
python3 plaud_sync.py --notes-desk --limit 1
```

This mode runs Notes Desk's pipeline under the same Python interpreter. Keep your `PLAUD_TOKEN_PATH` and `PLAUD_STATE_DIR` to reuse your account and processing history. The mode passes your `PLAUD_OUTPUT_DIR` and `PLAUD_AUDIO_DIR` to Notes Desk, unless you set `NOTES_DESK_INBOX_DIR` and `NOTES_DESK_AUDIO_DIR` explicitly. Match the paths used by the web app and run a single Plaud scheduler for the account. In your existing cron or Hermes job, add `--notes-desk` to process new recordings.

`--check`, `--dry-run`, `--limit`, `--model`, `--mark-seen` and `--retry-all` are supported. Use the Notes Desk provider settings to generate **상세 노트** (detailed notes), **요약** (brief summary), and **스크립트** (refined transcript). The `--no-summary` flag applies to standalone sync. To bring over Markdown files you already transcribed, follow the [Notes Desk sync-index guide](https://github.com/Wendy-Nam/hermes-notes-desk#optional-plaud-connection).

For files and URLs without a Plaud device, start with the [Notes Desk browser workspace](https://github.com/Wendy-Nam/hermes-notes-desk#run-a-document-workspace-on-your-own-server).

## Pitfalls & fixes (production-tested)

1. **Presigned-URL poisoning** — Plaud URLs are 1,700+ chars (mostly `X-Amz-Security-Token`); hand-copying breaks them (HTTP 400/403). Manually: `curl -sL -o out.mp3 "$(cat url.txt)"` and check `head -c3 out.mp3` is `ID3`. `plaud_sync.py` rejects downloads that are actually `<?xml`/`<Error>` responses.
2. **Groq `file is empty` (intermittent)** — happens even on valid files; retried automatically (20→40→80 s, 3 attempts).
3. **Groq 403 `error code: 1010`** — Cloudflare blocks the default `urllib` UA; a browser UA is built in.
4. **25MB upload limit** — files ≥24MB are re-encoded to 16kHz mono 64kbps MP3 and split into 15-minute chunks (re-encoding, not `-c copy`, because Plaud sometimes serves Ogg under a `.mp3` name).

## Tests

```bash
python3 -m unittest -v
```

## License / disclaimer

MIT. Built for personal use; not an official Plaud or Groq product.
