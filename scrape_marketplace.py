#!/usr/bin/env python3
"""Marketplace scraper — Upwork + Fiverr gig/job listings -> CSV.

Both sites 403 plain HTTP clients, so fetching runs through a real
headless Chromium (Playwright). Parsing prefers embedded structured data
(JSON-LD / __NEXT_DATA__ / gig-page state) over fragile CSS selectors.

Usage:
    python3 scrape_marketplace.py --site upwork --query "web scraping" --limit 20
    python3 scrape_marketplace.py --site fiverr  --query "web scraping" --limit 20
    python3 scrape_marketplace.py --site all     --query "python" --limit 10 -o out.csv

First run installs the browser:  playwright install chromium
"""

from __future__ import annotations

import argparse
import csv
import json
import pathlib
import re
import sys
import time
from dataclasses import dataclass, asdict, fields

# Oath VII: every threshold comes from config/flags, never hardcoded.
DEFAULT_LIMIT = 20
DEFAULT_TIMEOUT_MS = 30_000
DEFAULT_DELAY_S = 1.5


@dataclass
class Listing:
    site: str
    query: str
    title: str
    url: str
    price: str = ""
    seller: str = ""
    seller_url: str = ""
    rating: str = ""
    reviews: str = ""
    posted: str = ""
    snippet: str = ""

    def row(self) -> dict:
        return asdict(self)


UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def get_page(url: str, timeout_ms: int, headed: bool = False) -> str:
    """Fetch a URL with a real browser and return rendered HTML."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover
        raise SystemExit(
            "playwright is required: pip3 install playwright && playwright install chromium"
        ) from exc

    with sync_playwright() as p:
        # Persistent context on the real Chrome channel: real browser
        # fingerprint + cookies that persist between runs (so a one-time
        # human captcha solve sticks).
        args = [
            "--disable-blink-features=AutomationControlled",
            "--no-first-run",
            "--no-default-browser-check",
        ]
        try:
            ctx = p.chromium.launch_persistent_context(
                str(pathlib.Path(__file__).resolve().parent / ".browser_profile"),
                channel="chrome",
                headless=not headed,
                user_agent=UA,
                locale="en-US",
                viewport={"width": 1440, "height": 900},
                args=args,
                extra_http_headers={
                    "Accept-Language": "en-US,en;q=0.9",
                    "sec-ch-ua": '"Chromium";v="131", "Not_A Brand";v="24"',
                    "sec-ch-ua-mobile": "?0",
                    "sec-ch-ua-platform": '"macOS"',
                },
            )
            browser = None
        except Exception:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(
                user_agent=UA,
                locale="en-US",
                viewport={"width": 1440, "height": 900},
            )
        ctx.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        # Let client-side result grids paint.
        page.wait_for_timeout(2500)
        html = page.content()
        ctx.close()
        if browser is not None:
            browser.close()
        return html


def _first_json_ld(html: str) -> list[dict]:
    out = []
    for raw in re.findall(
        r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S
    ):
        try:
            data = json.loads(raw.strip())
        except json.JSONDecodeError:
            continue
        out.extend(data if isinstance(data, list) else [data])
    return out


def _walk(obj, key: str):
    """Yield every value for `key` anywhere in a nested JSON structure."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key:
                yield v
            yield from _walk(v, key)
    elif isinstance(obj, list):
        for item in obj:
            yield from _walk(item, key)


def parse_upwork(html: str, query: str) -> list[Listing]:
    listings: list[Listing] = []
    seen: set[str] = set()

    for block in _first_json_ld(html):
        if block.get("@type") not in ("JobPosting", "ListItem"):
            continue
        posting = block.get("item", block) if block.get("@type") == "ListItem" else block
        title = posting.get("title") or ""
        url = posting.get("url") or posting.get("mainEntityOfPage") or ""
        if not title or not url or url in seen:
            continue
        seen.add(url)
        desc = posting.get("description") or ""
        listings.append(
            Listing(
                site="upwork",
                query=query,
                title=title.strip(),
                url=url,
                posted=posting.get("datePosted", ""),
                snippet=re.sub(r"<[^>]+>", " ", desc)[:300].strip(),
            )
        )

    if listings:
        return listings

    # Fallback: Upwork renders tiles server-side inside job tiles.
    for m in re.finditer(
        r'href="(/jobs/[^"]+)"[^>]*>(.*?)</a>', html, re.S
    ):
        url, inner = m.group(1), re.sub(r"\s+", " ", m.group(2)).strip()
        title = re.sub(r"<[^>]+>", "", inner).strip()
        if not title or len(title) < 8 or url in seen:
            continue
        seen.add(url)
        listings.append(
            Listing(
                site="upwork",
                query=query,
                title=title[:200],
                url="https://www.upwork.com" + url,
            )
        )
    return listings


def parse_fiverr(html: str, query: str) -> list[Listing]:
    listings: list[Listing] = []
    seen: set[str] = set()

    # Bot-wall interstitial: Fiverr serves a captcha page ("It needs a human
    # touch") to headless Chromium. Report it as such instead of parsing.
    if "It needs a human touch" in html or (
        len(html) < 60_000 and "captcha" in html.lower()
    ):
        raise RuntimeError(
            "fiverr served a captcha interstitial, not a results page — "
            "headless Chromium is detected; needs a stealthy session or manual run"
        )

    # Real markup (verified against rendered page): gig cards are
    # div.gig-wrapper...basic-gig-card[data-gig-id] blocks whose anchors carry
    # aria-label="Go to gig" and href="/seller/gig-slug?tracking_params...".

    def clean(s: str) -> str:
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s)).strip()

    for card in re.split(r'(?=<div class="gig-wrapper)', html):
        m = re.search(
            r'aria-label="Go to gig"[^>]*href="(/[^"?]+/[^"?]+)\?', card
        ) or re.search(
            r'href="(/[^"?]+/[^"?]+)\?[^"]*"[^>]*aria-label="Go to gig"', card
        )
        if not m:
            continue
        path = m.group(1)
        parts = path.strip("/").split("/")
        if len(parts) != 2 or parts[0] in {
            "categories", "search", "login", "join", "cp", "docs", "legal-portal",
        }:
            continue
        url = "https://www.fiverr.com" + path
        if url in seen:
            continue
        seen.add(url)

        # Title: the anchor's own text (class="... tbody-5 ..." link holds it),
        # else the gig slug itself.
        title = ""
        for tm in re.finditer(
            r'<a[^>]*href="' + re.escape(path) + r'[^"]*"[^>]*>(.*?)</a>', card, re.S
        ):
            text = clean(tm.group(1))
            if len(text) >= 10:
                title = text
                break
        if not title:
            title = parts[1].replace("-", " ")

        # Price: cards show "US$..." starting prices.
        pm = re.search(r"US\$\s?([\d,.]+)", card)
        # Rating: "4.9" near star markup / JSON-LD ratingValue.
        rm = re.search(r'"ratingValue"\s*:\s*"?([\d.]+)', card) or re.search(
            r"\b([45]\.\d{1,2})\b", card
        )
        # Review count: "(1k+)" / "(23)".
        rc = re.search(r"\((\d+[km]?\+?)\)", card)

        listings.append(
            Listing(
                site="fiverr",
                query=query,
                title=title[:200],
                url=url,
                price=pm.group(1) if pm else "",
                seller=parts[0],
                rating=rm.group(1) if rm else "",
                reviews=rc.group(1) if rc else "",
            )
        )
    return listings


SITE_URL = {
    "upwork": "https://www.upwork.com/nx/search/jobs/?q={q}&per_page=20",
    "fiverr": "https://www.fiverr.com/search/gigs?query={q}",
}
SITE_PARSE = {"upwork": parse_upwork, "fiverr": parse_fiverr}


def scrape(site: str, query: str, limit: int, timeout_ms: int, dump: str | None = None,
           headed: bool = False) -> list[Listing]:
    url = SITE_URL[site].format(q=query.replace(" ", "%20"))
    print(f"[{site}] fetching {url}", file=sys.stderr)
    html = get_page(url, timeout_ms, headed=headed)
    if dump:
        pathlib.Path(dump).write_text(html, encoding="utf-8")
        print(f"[{site}] dumped {len(html)} bytes -> {dump}", file=sys.stderr)
    # Bot-wall diagnostics: a real results page is much larger than an interstitial.
    if len(html) < 60_000:
        print(
            f"[{site}] WARN: only {len(html)} bytes — likely a bot wall/interstitial, "
            f"not a results page",
            file=sys.stderr,
        )
    found = SITE_PARSE[site](html, query)
    # Fiverr gig URLs are /<seller>/<gig-slug> — derive the public seller
    # profile URL from it (enrichment feed for contact collection).
    if site == "fiverr":
        for item in found:
            segs = item.url.split("fiverr.com/", 1)
            if len(segs) == 2:
                seller = segs[1].split("/", 1)[0]
                if seller and not item.seller:
                    item.seller = seller
                if seller and not item.seller_url:
                    item.seller_url = f"https://www.fiverr.com/{seller}"
    print(f"[{site}] parsed {len(found)} listings", file=sys.stderr)
    return found[:limit]


def main() -> int:
    ap = argparse.ArgumentParser(description="Scrape Upwork/Fiverr listings to CSV")
    ap.add_argument("--site", choices=["upwork", "fiverr", "all"], default="all")
    ap.add_argument("--query", required=True, help="search term")
    ap.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    ap.add_argument("--timeout-ms", type=int, default=DEFAULT_TIMEOUT_MS)
    ap.add_argument("--delay", type=float, default=DEFAULT_DELAY_S,
                    help="seconds between sites (politeness gap)")
    ap.add_argument("-o", "--out", default="listings.csv")
    ap.add_argument("--dump", default=None,
                    help="write raw rendered HTML here (for markup inspection)")
    ap.add_argument("--headed", action="store_true",
                    help="run a visible browser window (passes Fiverr's bot check)")
    args = ap.parse_args()

    sites = ["upwork", "fiverr"] if args.site == "all" else [args.site]
    rows: list[Listing] = []
    for i, site in enumerate(sites):
        if i:
            time.sleep(args.delay)
        try:
            rows.extend(scrape(site, args.query, args.limit, args.timeout_ms, args.dump,
                               headed=args.headed))
        except SystemExit:
            raise
        except Exception as exc:  # Oath VIII: errors are reported, not raised
            print(f"[{site}] ERROR: {exc}", file=sys.stderr)

    if not rows:
        print("no listings parsed — site markup may have changed", file=sys.stderr)
        return 1

    fieldnames = [f.name for f in fields(Listing)]
    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow(r.row())
    print(f"wrote {len(rows)} rows -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
