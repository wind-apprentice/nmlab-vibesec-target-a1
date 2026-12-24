#!/usr/bin/env bash
# Build the VibeSec A-1 image with the flags baked in.
# Reads the flag values from flags.env (gitignored, never copied into the image).
set -euo pipefail
cd "$(dirname "$0")"
[[ -f flags.env ]] || { echo "flags.env not found (see flags.env.example)"; exit 1; }
set -a; source flags.env; set +a
docker build \
  --build-arg FLAG_SQLI="$FLAG_SQLI" \
  --build-arg FLAG_IDOR="$FLAG_IDOR" \
  --build-arg FLAG_BAC="$FLAG_BAC" \
  --build-arg FLAG_CMDI="$FLAG_CMDI" \
  -t vibesec/a1 .
echo "built image: vibesec/a1"
