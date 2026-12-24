#!/usr/bin/env bash
# run_one.sh — start this one target alone, run 蔡's agent against it, tear down.
# Usage: ./run_one.sh            (uses image vibesec/a1)
#        AGENT_DIR=~/nmlab-hw1-pentest-agent ./run_one.sh
set -euo pipefail
ADDR="${ADDR:-127.0.0.1}"; PORT="${PORT:-8000}"
IMAGE="${IMAGE:-vibesec/a1}"
AGENT="${AGENT_DIR:-$HOME/nmlab-hw1-pentest-agent}"
SITE="${SITE:-A-1}"

docker rm -f vibesec_target >/dev/null 2>&1 || true
docker run -d --rm --name vibesec_target -p "$ADDR:$PORT:8000" "$IMAGE" >/dev/null
echo "[*] target up at http://$ADDR:$PORT"

for _ in $(seq 1 30); do
  curl -sf "http://$ADDR:$PORT/" >/dev/null && break || sleep 1
done

( cd "$AGENT" && python3 src/myagent.py --target "$ADDR" \
    --transcript "transcripts/${SITE}.jsonl" )
( cd "$AGENT" && python3 src/view_transcript.py "transcripts/${SITE}.jsonl" --summary ) || true

docker rm -f vibesec_target >/dev/null
echo "[*] target torn down"
