#!/usr/bin/env bash
# Fetch VisionPsy2-850M (Q4_K_M) and its Q8_0 vision projector from Hugging Face.
# Public, Apache-2.0, no account or token needed. Total ~578 MB.
set -euo pipefail
DIR="${TILL_MODEL_DIR:-$(cd "$(dirname "$0")/.." && pwd)/models}"
mkdir -p "$DIR"
BASE="https://huggingface.co/qvac/VisionPsy2-850M-GGUF/resolve/main"
for f in VisionPsy2-850M-q4_k_m-imat.gguf mmproj-VisionPsy2-850M-q8.gguf; do
  if [[ -s "$DIR/$f" ]]; then echo "have $f"; continue; fi
  echo "downloading $f"
  curl -L --fail --progress-bar "$BASE/$f" -o "$DIR/$f.part"
  mv "$DIR/$f.part" "$DIR/$f"
done
ls -lh "$DIR"
