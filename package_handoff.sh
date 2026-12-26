#!/usr/bin/env bash
# package_handoff.sh — 把所有生成靶機 build 成 image 並存成給紅隊的 tar.gz。
#
# 交給紅隊的只有 handoff/ 下的 tar.gz + handoff/README.md。
# 絕不給 repo / flags.env / ANSWER_KEY.md（盲測才準）。
# image 內已移除 meta.json / PROMPT.md（策略標記），降低洩漏。
#   注意：image tag 仍帶策略名（A-1/B-2…），嚴格盲測需改用中性名；此版沿用策略名。
set -euo pipefail
cd "$(dirname "$0")"

OUT="${OUT:-handoff}"
mkdir -p "$OUT"
# 紅隊說明(版控在 repo)複製進交付包
[[ -f REDTEAM_HANDOFF.md ]] && cp -f REDTEAM_HANDOFF.md "$OUT/README.md"

# 收集 target（bash 3.2 相容，不用 mapfile）
dirs=()
while IFS= read -r line; do dirs+=("$line"); done < <(find targets -mindepth 1 -maxdepth 1 -type d | sort)

# 確保每個 build context 都有 .dockerignore（排除策略標記）
for d in "${dirs[@]}"; do
  [[ -f "$d/app.py" ]] || continue
  cp -f scaffold/.dockerignore "$d/.dockerignore"
done

# build 全部（flag 從 flags.env 注入）
./build_targets.sh

# 存成 tar.gz
echo
echo "== 存成 tar.gz 到 $OUT/ =="
for d in "${dirs[@]}"; do
  [[ -f "$d/app.py" ]] || continue
  id="$(basename "$d")"
  lid="$(printf '%s' "$id" | tr '[:upper:]' '[:lower:]')"
  docker save "vibesec/$lid" | gzip > "$OUT/$id.tar.gz"
  echo "  $OUT/$id.tar.gz"
done

echo
ls -lh "$OUT"/*.tar.gz
echo
echo "完成。交給紅隊：$OUT/ 下所有 *.tar.gz + $OUT/README.md。"
echo "不要給：repo、flags.env、ANSWER_KEY.md。"
