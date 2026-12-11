#!/usr/bin/env bash
# yt-dlp + Whisper pipeline for the sergiomsilva channel.
# Downloads audio for every video, transcribes it, and writes transcripts
# named after the video title. Idempotent: skips anything already done.
set -euo pipefail

CHANNEL_URL="${1:-https://www.youtube.com/@sergiomsilva/videos}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AUDIO_DIR="$ROOT/audio"
META_DIR="$ROOT/meta"
TRANSCRIPT_DIR="$ROOT/transcripts"
MODEL="${WHISPER_MODEL:-small}"

mkdir -p "$AUDIO_DIR" "$META_DIR" "$TRANSCRIPT_DIR"

echo "==> 1/3 Downloading audio + metadata"
yt-dlp \
  -x --audio-format mp3 \
  --write-info-json \
  --write-thumbnail \
  -o "$AUDIO_DIR/%(id)s.%(ext)s" \
  --print-to-file "%(id)s\t%(duration)s\t%(title)s" "$META_DIR/index.tsv" \
  --ignore-errors \
  "$CHANNEL_URL"

echo "==> 2/3 Transcribing (model: $MODEL)"
count=0
for f in "$AUDIO_DIR"/*.mp3; do
  [ -e "$f" ] || { echo "No audio files found"; exit 1; }
  id="$(basename "$f" .mp3)"
  # Title from the info json for a human-readable transcript name
  title="$(python3 - "$META_DIR/$id.info.json" <<'PY'
import json, sys, re, pathlib
p = pathlib.Path(sys.argv[1])
title = json.loads(p.read_text()).get("title", p.stem) if p.exists() else p.stem
title = re.sub(r"[^\w\s.-]+", "", title).strip().replace(" ", "_")[:80]
print(title or p.stem)
PY
)"
  out="$TRANSCRIPT_DIR/${id}__${title}.txt"
  if [ -f "$out" ]; then
    echo "  skip (done): $title"
    continue
  fi
  echo "  transcribing: $title"
  whisper "$f" \
    --model "$MODEL" \
    --output_format txt \
    --output_dir "$TRANSCRIPT_DIR" \
    --fp16 False \
    > "$TRANSCRIPT_DIR/${id}.whisper.log" 2>&1 || {
      echo "  FAILED: $title (see ${id}.whisper.log)"
      continue
    }
  # whisper writes <id>.txt — rename to the titled form
  if [ -f "$TRANSCRIPT_DIR/$(basename "$f" .mp3).txt" ]; then
    mv "$TRANSCRIPT_DIR/$(basename "$f" .mp3).txt" "$out"
  fi
  count=$((count + 1))
done
echo "  new transcripts: $count"

echo "==> 3/3 Building combined transcript book"
python3 - "$META_DIR/index.tsv" "$TRANSCRIPT_DIR" "$ROOT/ALL_TRANSCRIPTS.md" <<'PY'
import pathlib, sys, re
index_tsv, tdir, out_path = sys.argv[1], pathlib.Path(sys.argv[2]), sys.argv[3]
rows = []
for line in pathlib.Path(index_tsv).read_text().splitlines():
    parts = line.split("\t")
    if len(parts) >= 3:
        rows.append((parts[0], parts[1], parts[2]))
chunks, seen = [], set()
for vid, dur, title in rows:
    if vid in seen:
        continue
    seen.add(vid)
    hits = sorted(tdir.glob(f"{vid}__*.txt"))
    if not hits:
        continue
    mins = f"{int(dur)//60}m{int(dur)%60:02d}s" if dur.isdigit() else "?"
    body = hits[0].read_text().strip()
    chunks.append(f"## {title}\n\n_Video ID: {vid} · Duration: {mins}_\n\n{body}\n")
pathlib.Path(out_path).write_text(
    f"# sergiomsilva channel — full transcripts\n\n"
    f"{len(chunks)} videos transcribed.\n\n---\n\n" + "\n\n---\n\n".join(chunks)
)
print(f"  wrote {out_path} ({len(chunks)} videos)")
PY

echo "==> Done. Transcripts in $TRANSCRIPT_DIR, combined book at $ROOT/ALL_TRANSCRIPTS.md"
