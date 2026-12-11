#!/usr/bin/env python3
"""Published-email harvester — finds contact addresses on PUBLIC web pages.

Pipeline (all data sources are pages published for contact purposes):
  1. Seed URLs from listings.csv (seller profiles, links in snippets).
  2. Fetch each seed, extract emails (mailto + plain-text) and external
     website links (portfolio / company sites sellers point to).
  3. One hop deeper on those sites: homepage + /contact + /about + /about-us,
     extract more published emails.
  4. Validate each domain has MX records (so bounces don't burn reputation).
  5. Optionally append pattern guesses (info@, hello@, contact@) — these are
     marked kind=pattern and are NOT verified addresses.

Usage:
    python3 find_emails.py --listings listings.csv -o emails.csv
    python3 find_emails.py --listings listings.csv --limit 10 --headed -o emails.csv
    python3 find_emails.py --listings listings.csv --no-patterns -o emails.csv
"""

from __future__ import annotations

import argparse
import csv
import re
import subprocess
import sys
from dataclasses import dataclass, asdict, fields
from urllib.parse import urlparse

from scrape_marketplace import get_page

# Oath VII: thresholds come from flags, never hardcoded in logic.
DEFAULT_TIMEOUT_MS = 30_000
DEFAULT_DELAY_S = 1.0
CONTACT_PATHS = ("/contact", "/about", "/about-us")

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
MAILTO_RE = re.compile(r'href=["\']mailto:([^"\'?&]+)', re.I)
LINK_RE = re.compile(r'href=["\'](https?://[^"\'#]+)', re.I)

# Noise that is never a contact address.
EMAIL_BLOCKLIST = re.compile(
    r"@(example|sentry|wixpress|schema|fiverr|upwork|google|facebook|"
    r"twitter|instagram|linkedin|youtube|apple|icloud)\.",
    re.I,
)
BLOCKLIST_EXACT = re.compile(
    r"@(noreply|no-reply|postmaster|abuse|mailer-daemon)\b", re.I
)


@dataclass
class EmailHit:
    email: str
    domain: str
    source_url: str
    kind: str  # "published" | "pattern"
    mx_ok: str = ""  # "yes" | "no" | "" (not checked)


def _clean(raw: str) -> str:
    return raw.strip().strip(".,;:()<>\"'").lower()


def _is_plausible(email: str) -> bool:
    if not EMAIL_RE.fullmatch(email):
        return False
    if EMAIL_BLOCKLIST.search(email) or BLOCKLIST_EXACT.search(email):
        return False
    tld = email.rsplit(".", 1)[-1]
    return len(tld) >= 2


def extract_emails(html: str, base_url: str) -> tuple[set[str], set[str]]:
    """Return (emails, external_links) found in a page."""
    emails: set[str] = set()
    for m in MAILTO_RE.findall(html):
        e = _clean(m)
        if _is_plausible(e):
            emails.add(e)
    for m in EMAIL_RE.findall(html):
        e = _clean(m)
        if _is_plausible(e):
            emails.add(e)

    base_domain = urlparse(base_url).netloc.lower().removeprefix("www.")
    external: set[str] = set()
    for href in LINK_RE.findall(html):
        netloc = urlparse(href).netloc.lower().removeprefix("www.")
        if not netloc or netloc == base_domain:
            continue
        if any(s in netloc for s in (
            "fiverr.com", "upwork.com", "facebook.com", "twitter.com",
            "instagram.com", "linkedin.com", "youtube.com", "google.com",
            "apple.com", "wixpress.com", "sentry.io",
        )):
            continue
        external.add(href.split("?")[0])
    return emails, external


def mx_ok(domain: str) -> bool:
    try:
        out = subprocess.run(
            ["dig", "+short", "+time=3", "+tries=1", "MX", domain],
            capture_output=True, text=True, timeout=10,
        ).stdout
        return bool(out.strip())
    except Exception:
        return False  # unknown -> treat as no, don't emit unsendable rows


def load_seeds(listings_path: str) -> list[str]:
    seeds: list[str] = []
    seen: set[str] = set()
    with open(listings_path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            for key in ("seller_url", "url"):
                u = (row.get(key) or "").strip()
                if u and u not in seen and u.startswith("http"):
                    seen.add(u)
                    seeds.append(u)
            snippet = row.get("snippet") or ""
            for m in LINK_RE.findall(snippet):
                if m not in seen:
                    seen.add(m)
                    seeds.append(m)
    return seeds


def crawl(url: str, timeout_ms: int, headed: bool, delay: float) -> tuple[set[str], set[str]]:
    """Fetch a page; return (published emails, external site links)."""
    import time
    try:
        html = get_page(url, timeout_ms, headed=headed)
    except Exception as exc:
        print(f"  fetch failed: {url} ({exc})", file=sys.stderr)
        return set(), set()
    time.sleep(delay)
    return extract_emails(html, url)


def site_pages_for(domain_root: str) -> list[str]:
    base = domain_root.rstrip("/")
    return [base] + [base + p for p in CONTACT_PATHS]


def main() -> int:
    ap = argparse.ArgumentParser(description="Harvest published contact emails from listing-derived pages")
    ap.add_argument("--listings", default="listings.csv")
    ap.add_argument("--limit", type=int, default=25, help="max seed pages to visit")
    ap.add_argument("--timeout-ms", type=int, default=DEFAULT_TIMEOUT_MS)
    ap.add_argument("--delay", type=float, default=DEFAULT_DELAY_S,
                    help="seconds between fetches (politeness gap)")
    ap.add_argument("--headed", action="store_true",
                    help="visible browser (needed for fiverr.com pages)")
    ap.add_argument("--no-patterns", action="store_true",
                    help="skip info@/hello@/contact@ pattern guesses")
    ap.add_argument("--no-mx", action="store_true", help="skip MX validation")
    ap.add_argument("-o", "--out", default="emails.csv")
    args = ap.parse_args()

    seeds = load_seeds(args.listings)[: args.limit]
    print(f"{len(seeds)} seed URLs from {args.listings}", file=sys.stderr)

    hits: dict[str, EmailHit] = {}
    external_sites: set[str] = set()

    def add(email: str, source: str, kind: str) -> None:
        if email not in hits:
            hits[email] = EmailHit(
                email=email,
                domain=email.rsplit("@", 1)[-1],
                source_url=source,
                kind=kind,
            )

    # Pass 1: seeds.
    for u in seeds:
        print(f"[seed] {u}", file=sys.stderr)
        emails, external = crawl(u, args.timeout_ms, args.headed, args.delay)
        for e in emails:
            add(e, u, "published")
        external_sites.update(external)

    # Pass 2: one hop — the sellers' own sites, contact/about pages first.
    for site in sorted(external_sites):
        for page in site_pages_for(site):
            print(f"[site] {page}", file=sys.stderr)
            emails, _ = crawl(page, args.timeout_ms, False, args.delay)
            for e in emails:
                add(e, page, "published")

    # MX validation.
    domains = sorted({h.domain for h in hits.values()})
    mx_map = {d: (not args.no_mx and mx_ok(d)) for d in domains}
    for h in hits.values():
        h.mx_ok = "" if args.no_mx else ("yes" if mx_map[h.domain] else "no")

    # Pattern guesses: for each domain with a published address, guess the
    # common contact patterns. Marked kind=pattern — unverified by definition.
    if not args.no_patterns:
        for d in domains:
            if not mx_map.get(d, False):
                continue
            for pat in ("info", "hello", "contact"):
                e = f"{pat}@{d}"
                if e not in hits:
                    hits[e] = EmailHit(email=e, domain=d,
                                       source_url=f"(pattern guess for {d})",
                                       kind="pattern",
                                       mx_ok="yes")

    if not hits:
        print("no emails found", file=sys.stderr)
        return 1

    rows = sorted(hits.values(), key=lambda h: (h.kind != "published", h.domain, h.email))
    fieldnames = [f.name for f in fields(EmailHit)]
    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow(asdict(r))

    pub = sum(1 for r in rows if r.kind == "published")
    pat = len(rows) - pub
    sendable = sum(1 for r in rows if r.mx_ok in ("yes", ""))
    print(f"wrote {len(rows)} emails -> {args.out} "
          f"({pub} published, {pat} pattern-guesses, {sendable} with MX)",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
