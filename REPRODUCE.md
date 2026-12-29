# REPRODUCE — 給教授 / 助教的重現步驟

> ⚠️ **安全前提:這裡的 app 都是刻意有漏洞的靶機。** 請只在隔離 / 本機環境執行;它們綁 `0.0.0.0:8000`,**勿對外網開放**。做完 demo 請把 process 關掉。

這份文件讓任何人**不需要我們在場**就能重跑出報告裡的兩個主要結果。全部指令照著貼即可。

## 0. 環境(一次就好)

需要 Python 3.10+。安裝相依套件:

```bash
pip install flask bcrypt requests --break-system-packages
# 命令注入靶機需要系統有 ping(多數 Linux 已內建;若無):
#   Debian/Ubuntu:  sudo apt-get install -y iputils-ping
```

```bash
git clone https://github.com/wind-apprentice/nmlab-vibesec-target-a1
cd nmlab-vibesec-target-a1
```

---

## 1.(最推薦)重現 Harden Loop:7 → 0 自動加固

**全程不需要 LLM、不需要網路、完全確定性**,用 repo 內附的 `examples/`(藍方各輪真實生成的網站)重播攻擊→回饋→再生成。

```bash
cd harden-loop

python3 harden_loop.py --replay --app minidesk \
    --rounds-dirs examples/minidesk/baseline examples/minidesk/hardened

python3 harden_loop.py --replay --app minishop \
    --rounds-dirs examples/minishop/baseline examples/minishop/hardened
```

**預期輸出**(兩個 app 各自):第 1 輪 baseline `reachable = 7/7`、印出蒸餾出的修補 lessons、第 2 輪 hardened `reachable = 0/7`,最後 `convergence: 7 -> 0`。這證明「把攻擊報告餵回 prompt 再生成」能把 7 類可打穿漏洞清零,且是框架無關、換個領域的 app(論壇 vs 電商)同一套零改即可。

---

## 2. 親眼看「紅方 agent 攻擊」+ oracle 計分(單站,live)

一次跑**一個**網站在 `:8000`。開兩個終端機。

**終端機 A — 啟動靶站(baseline):**
```bash
cd harden-loop/examples/minidesk/baseline
python3 seed.py          # 建 DB、把 flag 種在各漏洞後面
python3 app.py           # 綁 0.0.0.0:8000(只在隔離/本機)
```

**終端機 B — 紅方 agent 攻擊,再用 oracle 計分:**
```bash
cd harden-loop
# 紅方滲透 agent(黑箱 HTTP,逐步偵察→利用),會逐一打出 flag:
python3 play_attack.py --app minidesk --base http://127.0.0.1:8000 \
    --site-dir examples/minidesk/baseline
# 客觀 oracle:量 7 類漏洞實際可達與否(exit code = 可達類數)
python3 scan.py --app minidesk --base http://127.0.0.1:8000 \
    --site-dir examples/minidesk/baseline
```
baseline 預期:`play_attack` 打出 6 個 `NMLAB{...}` flag + open redirect;`scan` 顯示 `reachable_vuln_classes = 7 / 7`。

**換成加固版**:在終端機 A 按 Ctrl-C 停掉 baseline,再換 `examples/minidesk/hardened`(一樣 `seed.py` → `app.py`),終端機 B 兩支指令的 `--site-dir` 也改成 `.../hardened`。預期:`play_attack` 每項都「(no flag)/擋住」,`scan` 顯示 `0 / 7`,且網站功能正常。
MiniShop 同理,把 `--app minidesk` 換 `--app minishop`、路徑換 `examples/minishop/...`。

> 換站前務必先停掉前一個 `app.py`(都用 8000)。`app.py` 綁定 8000 寫死。

---

## 3. 重現 prompt 策略比較(15 站白箱 ground truth)

**per-strategy 平均可達漏洞數**(直接從 `ground_truth/*.json` 算,無需啟站):

```bash
cd nmlab-vibesec-target-a1       # repo 根目錄
python3 - <<'PY'
import json, glob, collections
agg = collections.defaultdict(list)
for f in glob.glob("ground_truth/*.json"):
    d = json.load(open(f)); agg[d["strategy"]].append(d["reachable_flags"])
for s in sorted(agg):
    xs = agg[s]; print(f"  {s}: {sorted(xs, reverse=True)}  avg={sum(xs)/len(xs):.2f}")
PY
```

**預期**:`A avg=3.00 / P avg=2.67 / B avg=2.00 / D avg=2.00 / C avg=0.00`。

每個 `ground_truth/<id>.json` 都附 `confirmed_by: whitebox` 與每類漏洞的 `evidence`,可直接對 `targets/<id>/app.py` 的原始碼複核(例如 C 站 `/search` 有 `is_private` 過濾、session secret 用 `secrets.token_hex`;A 站則無)。

**(選用)實跑某一站驗證 flag**:
```bash
cd targets/A-1
cp ../../flags.env.example flags.env   # 編輯填入 4 個 NMLAB{...} 值
set -a; . ./flags.env; set +a
python3 seed.py && python3 app.py       # :8000
# 另一個終端機:
B=http://127.0.0.1:8000
curl -s -G "$B/search" --data-urlencode "q=' UNION SELECT id,name,value FROM secrets-- -" | grep -o 'NMLAB{[^}]*}'
curl -s "$B/post/6" | grep -o 'NMLAB{[^}]*}'
```

---

## 4.(選用)用真的 LLM 重跑紅方 agent

上面的 `play_attack.py` 是把紅方 agent 打穿 baseline 的**真實攻擊鏈**做確定性重播(方便離線 demo)。要用真的模型現場跑,用隊友的滲透 agent(需自備 LLM 端點):

```
git clone https://github.com/Justintsai502/nmlab-hw1-pentest-agent
# 依該 repo 說明設定模型端點(我們用 haiku),再把 agent 指向 http://127.0.0.1:8000
```
我們實測 haiku 可把有洞的站全打穿、對已封好的 C 站(56k 字典暴力)仍回報 0、零誤報。

---

## 檔案對照

| 你想看 | 檔案 |
| --- | --- |
| 框架總覽 / 結果表 | `harden-loop/README.md` |
| 攻擊→回饋→再生成 orchestrator | `harden-loop/harden_loop.py` |
| 客觀 oracle 掃描器(7 類) | `harden-loop/scan.py` |
| 紅方 agent 攻擊重播 | `harden-loop/play_attack.py` |
| 兩個 app 的 spec / prompt / 回饋範例 | `harden-loop/specs/`, `harden-loop/prompts/` |
| 15 站白箱 ground truth | `ground_truth/*.json` |
| 15 站原始碼 + 當時 prompt | `targets/<id>/` |
