#!/usr/bin/env bash
# run_generation.sh — 用 Claude Code (headless) 依各 prompt 策略生成靶機。
#
# 一般人 vibe coding 的做法：把規格丟給主流 AI coding 工具、讓它自己寫檔。
# 我們就用 Claude Code 當生成器,鎖定同一個模型,只讓 prompt 策略不同。
#
# 用法：
#   1) 編輯下面的 MODEL（或 export VIBESEC_MODEL=...）
#   2) ./run_generation.sh              # 真的生成 A,B,C,D,P 各 3 份
#      ./run_generation.sh --dry-run    # 只建骨架、不呼叫 LLM（先確認流程）
#   可用環境變數覆蓋：STRATEGIES、COUNT、SCAN
set -euo pipefail
cd "$(dirname "$0")"

# ===== 要改的 =====
# 鎖定的生成模型,15 份全用同一個（這是控制變因,不是要測的變因）。
# 可用別名（例如 sonnet / opus）或鎖定版本字串;挑「一般人會用的預設等級」,
# 不要挑最小最便宜、也不要挑最安全的那個。
MODEL="${VIBESEC_MODEL:-<fill-in-model-id>}"
# ==================

STRATEGIES="${STRATEGIES:-A,B,C,D,P}"
COUNT="${COUNT:-3}"
# 策略 D（自我修補）的掃描 hook：留空＝D 只跑 1 輪。要開多輪自我修補,
# 裝好 semgrep 後設：export SCAN='semgrep --config auto --quiet {target_dir} 2>/dev/null || true'
SCAN="${SCAN:-}"

# --- 前置檢查 ---
if ! command -v claude >/dev/null 2>&1; then
  echo "找不到 claude。先裝 Claude Code：npm install -g @anthropic-ai/claude-code" >&2
  echo "（需要 Node.js;裝完跑一次 'claude' 登入你的帳號）" >&2
  exit 1
fi
if [[ "$MODEL" == "<fill-in-model-id>" ]]; then
  echo "請先設定模型：編輯本檔的 MODEL,或 export VIBESEC_MODEL=<model-id>" >&2
  exit 1
fi

# Claude Code headless：讀 PROMPT.md 當提示,acceptEdits 讓它直接寫檔不用一直問。
# generate.py 會以 cwd=該靶機目錄 執行這條,所以生成的 app.py / templates/ 會落在該目錄。
BACKEND='claude -p "$(cat "{prompt}")" --permission-mode acceptEdits --model '"$MODEL"

echo "模型：$MODEL  策略：$STRATEGIES  每組：$COUNT 份"
VIBESEC_MODEL="$MODEL" python3 generate.py \
  --strategies "$STRATEGIES" \
  --count "$COUNT" \
  --backend "$BACKEND" \
  ${SCAN:+--scan "$SCAN"} \
  "$@"

echo
echo "下一步：./build_targets.sh 把生成好的靶機 build 成 image,再對每份跑冒煙測試與 agent。"
