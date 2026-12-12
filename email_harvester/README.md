# EmailHarvester

Elixir port of the published-address harvester — the canonical version of
the email pipeline (the root `find_emails.py` is kept for reference).

Walks seed pages from a scraper `listings.csv`, extracts addresses that are
published on public web pages, validates MX records, and appends clearly
labeled pattern guesses. Never ingests breach data or purchased lists.

## Usage

```bash
mix deps.get
mix run -e 'EmailHarvester.CLI.main(["--listings", "../listings.csv", "--limit", "25", "-o", "emails.csv"])'
```

Full flag reference, output schema, and library API: see
[`../docs/API.md`](../docs/API.md).

## Modules

| Module | Role |
|---|---|
| `EmailHarvester` | pipeline orchestration (`run/1`) |
| `EmailHarvester.CLI` | argument parsing / entry point |
| `EmailHarvester.Fetch` | Req fetch with Playwright fallback for 403s |
| `EmailHarvester.Extract` | email + external-link extraction with noise filters |
| `EmailHarvester.MX` | `dig MX` validation |

## Test

```bash
mix test
```

## License

MIT — see [`../LICENSE`](../LICENSE).
