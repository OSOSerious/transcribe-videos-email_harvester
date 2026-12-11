#!/bin/bash
# Bridge whisper's output naming (input-basename based) to the pipeline's
# expected naming (ID.txt), so transcribe.sh's existence check starts passing
# and it stops re-transcribing the same IDs.
#
# Usage: ./harvest_transcripts.sh
set -u
cd "$(dirname "$0")"

T=transcripts
A=audio
moved=0
skipped=0

for f in "$T"/*.txt; do
  [ -e "$f" ] || continue
  base=$(basename "$f")

  # Already canonically named (ID.txt) -> nothing to do.
  if [[ "$base" =~ ^[A-Za-z0-9_-]{11}\.txt$ ]]; then
    skipped=$((skipped+1))
    continue
  fi

  # Extract the leading 11-char YouTube ID from whisper's odd basename.
  if [[ "$base" =~ ^([A-Za-z0-9_-]{11})__ ]]; then
    id="${BASH_REMATCH[1]}"
  else
    echo "SKIP (no ID pattern): $base"
    skipped=$((skipped+1))
    continue
  fi

  # Only harvest if we actually have the matching audio entry (pipeline scope).
  if [ ! -e "$A/$id.info.json" ]; then
    echo "SKIP (no audio/info for $id): $base"
    skipped=$((skipped+1))
    continue
  fi

  if [ -e "$T/$id.txt" ]; then
    skipped=$((skipped+1))
    continue
  fi

  cp "$f" "$T/$id.txt"
  echo "HARVEST: $base -> $id.txt"
  moved=$((moved+1))
done

echo "--- harvested=$moved already_canonical=$skipped ---"
echo "--- pending (audio without ID.txt) ---"
pending=0
for info in "$A"/*.info.json; do
  [ -e "$info" ] || continue
  id=$(basename "$info" .info.json)
  if [ ! -e "$T/$id.txt" ]; then
    echo "  pending: $id"
    pending=$((pending+1))
  fi
done
echo "--- pending=$pending ---"
