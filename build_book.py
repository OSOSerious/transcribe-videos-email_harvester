#!/usr/bin/env python3
"""Rebuild ALL_TRANSCRIPTS.md from transcripts/ + meta/index.tsv.

Fixes the step-3 bug in transcribe.sh: the old builder globbed
`{vid}__*.txt` but transcripts land as plain `{vid}.txt` (harvested) or
`{vid}__{title}.txt`, so it always matched 0 videos.

Usage: python3 build_book.py
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
INDEX = ROOT / "meta" / "index.tsv"
TDIR = ROOT / "transcripts"
OUT = ROOT / "ALL_TRANSCRIPTS.md"


def load_index() -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    if not INDEX.exists():
        print(f"missing {INDEX}", file=sys.stderr)
        return rows
    for line in INDEX.read_text().splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and parts[0] and parts[0] not in seen:
            seen.add(parts[0])
            rows.append((parts[0], parts[1], parts[2]))
    return rows


def find_transcript(vid: str) -> pathlib.Path | None:
    direct = TDIR / f"{vid}.txt"
    if direct.exists():
        return direct
    hits = sorted(TDIR.glob(f"{vid}__*.txt"))
    return hits[0] if hits else None


def main() -> int:
    rows = load_index()
    chunks: list[str] = []
    for vid, dur, title in rows:
        path = find_transcript(vid)
        if not path:
            continue
        body = path.read_text().strip()
        if not body:
            continue
        mins = f"{int(dur) // 60}m{int(dur) % 60:02d}s" if dur.isdigit() else "?"
        chunks.append(f"## {title}\n\n_Video ID: {vid} · Duration: {mins}_\n\n{body}\n")

    # Any transcripts with no index row (index may be incomplete).
    indexed = {r[0] for r in rows}
    extras = 0
    for path in sorted(TDIR.glob("*.txt")):
        vid = path.name.split("__")[0].removesuffix(".txt")
        if vid in indexed:
            continue
        body = path.read_text().strip()
        if body:
            chunks.append(f"## {path.stem}\n\n_Video ID: {vid}_\n\n{body}\n")
            extras += 1

    OUT.write_text(
        "# sergiomsilva channel — full transcripts\n\n"
        f"{len(chunks)} videos transcribed ({extras} without index rows).\n\n"
        "---\n\n" + "\n\n---\n\n".join(chunks)
    )
    print(f"wrote {OUT} ({len(chunks)} videos)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
