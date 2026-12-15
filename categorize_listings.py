#!/usr/bin/env python3
"""Merge listing CSVs and tag each row with a business category.

Keyword classifier over title+snippet. Categories are ordered — first
matching rule wins, so more specific rules must come first.

Usage:
    python3 categorize_listings.py --inputs listings.csv l1.csv l2.csv -o categorized.csv
    python3 categorize_listings.py --inputs l1.csv -o categorized.csv   # single file
"""

from __future__ import annotations

import argparse
import csv
import sys

# (category, keywords) — first match wins.
RULES: list[tuple[str, tuple[str, ...]]] = [
    ("lead_generation", (
        "lead gen", "lead generation", "leads", "prospect", "b2b lead",
        "cold email", "email list", "find emails", "decision maker",
    )),
    ("web_scraping", (
        "scrap", "crawl", "extract data", "data mining", "web data",
        "linkedin scrape", "zillow", "yellow pages", "amazon data",
    )),
    ("data_entry", (
        "data entry", "copy paste", "typist", "transcriptionist",
        "data processing", "csv", "excel data", "spreadsheet",
    )),
    ("web_research", (
        "web research", "research", "lead research", "market research",
        "company list", "list building", "data collection",
    )),
    ("python_automation", (
        "python", "automation", "automate", "script", "bot ",
        "selenium", "playwright", "api integration", "scrapy",
    )),
    ("ai_ml", (
        "machine learning", "chatgpt", "llm", "ai agent", "model training",
        "nlp", "prompt",
    )),
    ("content_writing", (
        "article", "blog", "content writ", "copywrit", "seo writing",
        "ghostwrit", "product description",
    )),
    ("admin_virtual_assistant", (
        "virtual assistant", "assistant", "admin ", "inbox", "calendar",
        "email management", "data manager",
    )),
    ("web_development", (
        "website", "wordpress", "web develop", "landing page",
        "shopify", "frontend", "backend", "full stack", "fullstack",
    )),
]

DEFAULT_CATEGORY = "other"


def classify(text: str) -> str:
    t = text.lower()
    for category, keywords in RULES:
        if any(k in t for k in keywords):
            return category
    return DEFAULT_CATEGORY


def load(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def main() -> int:
    ap = argparse.ArgumentParser(description="Merge listing CSVs and add a category column")
    ap.add_argument("--inputs", nargs="+", required=True)
    ap.add_argument("-o", "--out", default="categorized.csv")
    args = ap.parse_args()

    merged: dict[str, dict] = {}
    for path in args.inputs:
        try:
            rows = load(path)
        except FileNotFoundError:
            print(f"skip missing: {path}", file=sys.stderr)
            continue
        added = 0
        for row in rows:
            key = (row.get("url") or "").strip()
            if not key or key in merged:
                continue
            merged[key] = row
            added += 1
        print(f"{path}: {added} new rows", file=sys.stderr)

    if not merged:
        print("no rows to categorize", file=sys.stderr)
        return 1

    fieldnames: list[str] = []
    for row in merged.values():
        for k in row.keys():
            if k not in fieldnames:
                fieldnames.append(k)
    if "category" not in fieldnames:
        fieldnames.append("category")

    counts: dict[str, int] = {}
    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in merged.values():
            text = f"{row.get('title', '')} {row.get('snippet', '')}"
            row["category"] = classify(text)
            counts[row["category"]] = counts.get(row["category"], 0) + 1
            writer.writerow(row)

    print(f"wrote {len(merged)} rows -> {args.out}", file=sys.stderr)
    for cat, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  {cat}: {n}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
