#!/usr/bin/env bash
# Fetch a sample of real scanned receipts from the ICDAR-2019 SROIE dataset (mirrored on Hugging Face).
# Used as an outside check that the synthetic set is not flattering us.
set -euo pipefail
DIR="${1:-$(cd "$(dirname "$0")/.." && pwd)/data/sroie}"
mkdir -p "$DIR"
BASE="https://huggingface.co/datasets/podbilabs/sroie-donut/resolve/main/test"
[[ -s "$DIR/metadata.jsonl" ]] || curl -sSL "$BASE/metadata.jsonl" -o "$DIR/metadata.jsonl"
head -40 "$DIR/metadata.jsonl" | python3 -c '
import json,sys,urllib.request,os
base=os.environ["BASE"]; out=os.environ["DIR"]
for line in sys.stdin:
    name=json.loads(line)["file_name"]; dest=os.path.join(out,name)
    if os.path.exists(dest): continue
    urllib.request.urlretrieve(f"{base}/{name}", dest); print(name)
' 
