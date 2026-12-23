#!/usr/bin/env bash
# Get a llama.cpp build that can run VisionPsy2.
# Default: download the prebuilt CPU binary for the pinned tag (fast, no toolchain).
# Set TILL_BUILD_FROM_SOURCE=1 to compile it instead.
set -euo pipefail
TAG="${TILL_LLAMA_TAG:-b11938}"
DEST="${TILL_LLAMA_BIN:-$(cd "$(dirname "$0")/.." && pwd)/llama}"
mkdir -p "$DEST"
if [[ -x "$DEST/llama-server" ]]; then echo "have $DEST/llama-server"; exit 0; fi
if [[ "${TILL_BUILD_FROM_SOURCE:-0}" == "1" ]]; then
  work="$(mktemp -d)"
  git clone --depth 1 --branch "$TAG" https://github.com/ggml-org/llama.cpp "$work/llama.cpp"
  cmake -S "$work/llama.cpp" -B "$work/build" -DCMAKE_BUILD_TYPE=Release \
        -DLLAMA_CURL=OFF -DLLAMA_USE_PREBUILT_UI=OFF -DLLAMA_BUILD_TESTS=OFF
  cmake --build "$work/build" --target llama-mtmd-cli llama-server -j"$(nproc)"
  cp "$work/build/bin/"* "$DEST/"
else
  url="https://github.com/ggml-org/llama.cpp/releases/download/$TAG/llama-$TAG-bin-ubuntu-x64.tar.gz"
  tmp="$(mktemp -d)"
  curl -L --fail "$url" -o "$tmp/llama.tar.gz"
  tar xzf "$tmp/llama.tar.gz" -C "$tmp"
  cp -r "$tmp/llama-$TAG/." "$DEST/"
fi
ls -1 "$DEST" | head
