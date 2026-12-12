# API / CLI reference

All tools are plain CLIs — no network services, no daemons. Every threshold
is a flag with a documented default.

---

## `transcribe.sh [CHANNEL_URL]`

Downloads audio + metadata for every video on a channel, transcribes each
one, then builds the combined transcript book.

| Env var | Default | Meaning |
|---|---|---|
| `WHISPER_MODEL` | `small` | Whisper model size (`tiny`…`large-v3`) |

- **Input**: channel/playlist URL (arg 1). Default: the configured channel.
- **Outputs**:
  - `audio/<VIDEO_ID>.mp3` + `<VIDEO_ID>.info.json` (metadata)
  - `meta/index.tsv` — `id \t duration \t title` per video
  - `transcripts/<VIDEO_ID>.txt` — plain-text transcript
  - `ALL_TRANSCRIPTS.md` — combined book (via `build_book.py`)
- **Idempotent**: existing transcripts are skipped; safe to re-run.
- **Requires**: `yt-dlp`, `ffmpeg`, `whisper` (OpenAI), `python3`.

---

## `build_book.py`

Rebuilds `ALL_TRANSCRIPTS.md` from `meta/index.tsv` + `transcripts/`.
No arguments. Run after `transcribe.sh` or after adding transcripts
manually.

---

## `scrape_marketplace.py`

```bash
.venv/bin/python scrape_marketplace.py --site all --query "web scraping" \
  --limit 20 --headed -o listings.csv
```

| Flag | Default | Meaning |
|---|---|---|
| `--site` | `all` | `upwork`, `fiverr`, or `all` |
| `--query` | *(required)* | search term |
| `--limit` | `20` | max listings per site |
| `--timeout-ms` | `30000` | page load timeout |
| `--delay` | `1.5` | seconds between site fetches |
| `--headed` | off | visible browser window — **required for Fiverr** |
| `--dump PATH` | *(none)* | also write raw rendered HTML (markup inspection) |
| `-o/--out` | `listings.csv` | output CSV |

### `listings.csv` schema

| Column | Upwork | Fiverr |
|---|---|---|
| `site` | `upwork` | `fiverr` |
| `query` | search term used | search term used |
| `title` | job title | gig title |
| `url` | job page URL | gig page URL |
| `price` | *(empty)* | gig price if present |
| `seller` | *(empty)* | seller username |
| `seller_url` | *(empty)* | `https://www.fiverr.com/<seller>` |
| `rating` | *(empty)* | seller rating |
| `reviews` | *(empty)* | review count |
| `posted` | date posted if present | *(empty)* |
| `snippet` | description excerpt | description excerpt |

---

## `email_harvester` (Elixir, canonical)

```bash
cd email_harvester
mix deps.get
mix run -e 'EmailHarvester.CLI.main(["--listings", "../listings.csv", "--limit", "25", "-o", "emails.csv"])'
```

### CLI flags

| Flag | Default | Meaning |
|---|---|---|
| `--listings` | `listings.csv` | input CSV from the scraper |
| `--limit` | `25` | max seed pages to visit |
| `--timeout-ms` | `30000` | per-page fetch timeout |
| `--delay` | `1.0` | seconds between fetches (politeness gap) |
| `--no-patterns` | off | skip `info@`/`hello@`/`contact@` guesses |
| `--no-mx` | off | skip MX validation |
| `-o/--out` | `emails.csv` | output CSV |

### How it works

1. **Seeds** — every `url` and `seller_url` in the listings CSV, plus any
   links found in snippets.
2. **Fetch** — plain HTTP via Req with browser headers; on 403/405 (Upwork
   and Fiverr always) it falls back to the Playwright browser fetcher from
   `scrape_marketplace.py`.
3. **Extract** — `mailto:` links and plain-text emails from each page;
   external site links (marketplace/CDN/social domains and asset URLs are
   filtered out).
4. **One hop** — each discovered external site gets `homepage`, `/contact`,
   `/about`, `/about-us`.
5. **MX check** — `dig MX` per domain; domains without MX are marked
   `mx_ok=no`.
6. **Pattern guesses** — for domains that have at least one *published*
   address and a valid MX, guess `info@`, `hello@`, `contact@`. These rows
   are `kind=pattern` — never presented as verified.

### `emails.csv` schema

| Column | Meaning |
|---|---|
| `email` | the address (lowercased) |
| `domain` | domain part (used for MX grouping) |
| `source_url` | page it was found on, or `(pattern guess for <domain>)` |
| `kind` | `published` (found on a page) or `pattern` (guessed) |
| `mx_ok` | `yes` / `no` / empty (check skipped) |

Rows sort `published` first, then by domain.

### Filters applied

- blocked domains (`example.`, `sentry.`, marketplace/social domains…)
- `noreply@`, `postmaster@`, `abuse@` style addresses
- placeholder templates (`yourname@company.com`, `name@email.com`…)

### Library use

```elixir
EmailHarvester.run(listings: "listings.csv", limit: 25, out: "emails.csv")
# => {:ok, %{out: "emails.csv", published: n, pattern: m, mx_ok: k}}

EmailHarvester.Fetch.get(url, timeout_ms: 30_000, delay: 1.0)
EmailHarvester.Extract.from_html(html, base_url)
EmailHarvester.MX.valid?(domain)
```

---

## `find_emails.py` (legacy Python)

Same pipeline as the Elixir harvester, kept for reference:

```bash
python3 find_emails.py --listings listings.csv --limit 25 --headed -o emails.csv
```

Flags: `--limit`, `--timeout-ms`, `--delay`, `--headed`, `--no-patterns`,
`--no-mx`, `-o/--out`. Output schema identical to the Elixir version.

---

## Ground rules

- Only collect addresses **published for contact purposes**. No breach
  dumps, no purchased lists.
- Respect `--delay` and site terms; these are small research volumes, not
  bulk harvesting.
- `kind=pattern` rows are hypotheses — verify before use, and honor
  opt-outs and applicable outreach laws (CAN-SPAM, GDPR, etc.) when
  mailing anyone.
