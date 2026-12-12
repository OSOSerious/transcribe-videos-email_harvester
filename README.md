# transcribe-videos + email_harvester

Two small pipelines that feed each other:

1. **Transcription pipeline** — downloads a YouTube channel's audio with
   `yt-dlp`, transcribes it with OpenAI Whisper, and builds one combined
   transcript book (`ALL_TRANSCRIPTS.md`).
2. **Marketplace scraper + email harvester** — scrapes Upwork/Fiverr listings
   into CSV with a real browser (both sites 403 plain HTTP clients), then
   walks each seller's public web presence to harvest **published** contact
   emails, MX-validated, with optional pattern guesses marked as unverified.

Everything is MIT licensed (see [LICENSE](LICENSE)).

## Repo layout

```
transcribe.sh              # yt-dlp + Whisper pipeline (idempotent)
build_book.py              # rebuild ALL_TRANSCRIPTS.md from transcripts/
harvest_transcripts.sh     # one-off bridge for whisper's output naming
scrape_marketplace.py      # Upwork/Fiverr listing scraper -> listings.csv
find_emails.py             # Python email harvester (legacy; see below)
email_harvester/           # Elixir email harvester (canonical)
docs/API.md                # full CLI reference for every tool
audio/ meta/               # downloaded audio + per-video metadata (gitignored)
transcripts/               # per-video transcripts + ALL_TRANSCRIPTS.md
```

The Elixir harvester in `email_harvester/` is the maintained version of the
email pipeline; `find_emails.py` is kept for reference.

`.goldsmith/` (session state) is intentionally gitignored.

## Quick start

### 1. Transcribe a channel

```bash
./transcribe.sh                                        # default: the configured channel
./transcribe.sh "https://www.youtube.com/@somechannel/videos"
python3 build_book.py                                  # rebuild ALL_TRANSCRIPTS.md
```

Requires: `yt-dlp`, `ffmpeg`, `whisper` (OpenAI), `python3`. Idempotent —
re-running skips finished transcripts. Output: `transcripts/<VIDEO_ID>.txt`
plus a human-readable `ALL_TRANSCRIPTS.md`.

### 2. Scrape listings

```bash
python3 -m venv .venv && .venv/bin/pip install playwright
.venv/bin/playwright install chromium

.venv/bin/python scrape_marketplace.py \
  --site all --query "web scraping" --limit 20 --headed -o listings.csv
```

`--headed` runs a visible Chrome window — required for Fiverr (bot check),
optional for Upwork. The first headed run may show a captcha; solve it once
and `.browser_profile/` persists the session.

### 3. Harvest published emails

```bash
cd email_harvester
mix deps.get
mix run -e 'EmailHarvester.CLI.main(["--listings", "../listings.csv", "--limit", "25", "-o", "emails.csv"])'
```

See [docs/API.md](docs/API.md) for all flags and the output schema.

## What the harvester will and won't do

It only collects addresses that are **published on public web pages**
(`mailto:` links, contact/about pages of sites sellers link to) and
clearly-labeled **pattern guesses** (`info@`, `hello@`, `contact@`) for
domains that already have a published address. Every row carries a `kind`
column (`published` | `pattern`) and an `mx_ok` column so you can tell
verified-by-existence from guessed.

It does **not** ingest breach dumps, purchased lists, or any data source
whose subjects never published their address for contact purposes.

## License

MIT — see [LICENSE](LICENSE).
