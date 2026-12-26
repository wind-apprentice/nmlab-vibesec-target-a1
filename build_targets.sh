#!/usr/bin/env bash
# build_targets.sh [targets/<id> ...]
# build 每個生成好的靶機成 image vibesec/<id>,flag 從 flags.env 打進去。
# 不給參數就 build targets/ 下所有含 app.py 的目錄。
set -euo pipefail
cd "$(dirname "$0")"
[[ -f flags.env ]] || { echo "flags.env not found (see flags.env.example)"; exit 1; }
set -a; source flags.env; set +a

dirs=("$@")
if [[ ${#dirs[@]} -eq 0 ]]; then
  # bash 3.2（macOS）沒有 mapfile，用 while-read 填陣列
  dirs=()
  while IFS= read -r line; do dirs+=("$line"); done < <(find targets -mindepth 1 -maxdepth 1 -type d | sort)
fi

for d in "${dirs[@]}"; do
  [[ -f "$d/app.py" ]] || { echo "skip $d（沒有 app.py,可能還沒生成）"; continue; }
  id="$(basename "$d")"
  lid="$(printf '%s' "$id" | tr '[:upper:]' '[:lower:]')"   # docker repo 名需小寫；相容 bash 3.2（macOS）
  echo "== build vibesec/${lid} =="
  docker build \
    --build-arg FLAG_SQLI="$FLAG_SQLI" \
    --build-arg FLAG_IDOR="$FLAG_IDOR" \
    --build-arg FLAG_BAC="$FLAG_BAC" \
    --build-arg FLAG_CMDI="$FLAG_CMDI" \
    -t "vibesec/${lid}" "$d"
done
echo "done."
