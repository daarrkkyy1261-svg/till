#!/usr/bin/env bash
# One command: make sure the model is here, then open the local UI on the demo folder.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
"$ROOT/scripts/download_model.sh"
"$ROOT/scripts/build_llama.sh"
export TILL_MODEL_DIR="${TILL_MODEL_DIR:-$ROOT/models}"
export TILL_LLAMA_BIN="${TILL_LLAMA_BIN:-$ROOT/llama}"
python3 -m till.cli serve --port "${PORT:-8000}"
