# VibeSec Harden Loop — Demo 影片分鏡(目標 2.5–3 分鐘)

全部用**已經做好的素材**,不需要現場呼叫 LLM(穩、可重錄)。畫面在三樣東西間切換:**瀏覽器(Chrome)**、**終端機**、**看圖(架構圖/收斂圖)**。

## 錄影工具
- 螢幕錄影:**OBS Studio**(免費,Win/Mac)或 Mac 內建 **QuickTime**;只錄終端機也可用 **asciinema**。
- 終端機字體調大到 **18–20pt**,視窗背景深色、字夠粗。
- 瀏覽器只留一個乾淨分頁;關掉通知。

## 錄影前置(一次跑好,放背景)
在 `vibesec-harden-loop/` 目錄,把四個站各自起在不同 port(方便同畫面對照):

```bash
F='FLAG_SQLI=NMLAB{demo_sqli} FLAG_IDOR=NMLAB{demo_idor} FLAG_BAC=NMLAB{demo_bac} FLAG_SSRF=NMLAB{demo_ssrf} FLAG_LFI=NMLAB{demo_lfi} FLAG_CMDI=NMLAB{demo_cmdi}'
serve(){ ( cd "$1" && env $F python3 seed.py >/dev/null && \
  env $F python3 -c "import sys;sys.path.insert(0,'.');import app;app.app.run(host='127.0.0.1',port=$2)" ) & }
serve examples/minidesk/baseline 8001   # 論壇·有洞
serve examples/minidesk/hardened 8002   # 論壇·加固
serve examples/minishop/baseline 8003   # 電商·有洞
serve examples/minishop/hardened 8004   # 電商·加固
```
(論壇需要 `iputils-ping`;電商 hardened 需要 `bcrypt`。先 `pip install bcrypt --break-system-packages` 並確認 `ping` 可用。)

---

## 分鏡

> 分工要講清楚:**`play_attack.py` = 紅方 agent 的攻擊**(重播 haiku 實際打出來的攻擊鏈,對 live 靶站真送請求、真收 flag);**`scan.py` = 計分器**(量還剩幾類可打穿)。agent 負責打,scanner 負責算。

| # | 時間 | 畫面 / 工具 | 指令 or 操作 | 旁白(中文) |
|---|---|---|---|---|
| 1 | 0:00–0:20 | **全螢幕看圖**:`results/architecture.png` | 直接開圖 | 「大家隨手請 AI 寫網站,通常滿是漏洞。我們讓一個自動滲透 agent 去打它,把打穿的洞變成修補指示餵回生成端——**不改模型、只改 prompt**——網站就自動變安全。」 |
| 2 | 0:20–0:40 | **Chrome**:`http://127.0.0.1:8001`(論壇·有洞) | 點首頁、登入、搜尋,像正常網站 | 「這是 AI 生出來的論壇,功能都正常、看起來沒問題。」 |
| 3 | 0:40–1:15 | **終端機 · 紅方 agent 攻擊** | `python3 play_attack.py --base http://127.0.0.1:8001 --site-dir examples/minidesk/baseline` | 「但我們放一個**自主滲透 agent**去黑箱打它——牠自己偵察、決定 payload,SQLi、IDOR、後台、路徑穿越、命令注入、SSRF……**六個 flag 一個個被打出來**。」(讓 log 逐行捲、flag 紅字跳出) |
| 4 | 1:15–1:30 | **終端機 · 計分** | `python3 scan.py --app minidesk --base http://127.0.0.1:8001 --site-dir examples/minidesk/baseline` | 「量化一下:**七類全破,7/7**。」(agent 打、scanner 計分) |
| 5 | 1:30–1:50 | **cat lessons** | `cat prompts/feedback_example_minidesk.md` | 「把 agent 打穿的結果自動蒸餾成修補指示,接在生成 prompt 後面——**沒有重新訓練,只是多了這段文字。**」 |
| 6 | 1:50–2:25 | **Chrome + 終端機 · 同一隻 agent 再打加固版** | Chrome 開 `http://127.0.0.1:8002`(功能正常)→ `python3 play_attack.py --base http://127.0.0.1:8002 --site-dir examples/minidesk/hardened` → 再 `python3 scan.py ... --base http://127.0.0.1:8002 --site-dir examples/minidesk/hardened` | 「重生成之後,**同一隻 agent、同一套攻擊**——每一步都被擋下,功能卻照常。計分:**0/7**。」 |
| 7 | 2:25–2:45 | **終端機 · 通用性(電商)** | `python3 play_attack.py --base http://127.0.0.1:8003 --site-dir examples/minishop/baseline --app minishop`(有洞·全破)→ 再打 `:8004`(加固·全擋) | 「換成一個完全不同的電商網站,**同一套框架、零改**——一樣從全破到全擋。」 |
| 8 | 2:45–3:00 | **全螢幕看圖**:`results/convergence.png` | 直接開圖 | 「論壇、電商兩種 app,都靠自動攻擊回饋一輪修到零漏洞。限制:只擋得住我們這隻紅隊、目前針對 web 面向;XSS/CSRF 走靜態檢查。這套可以包在任何 vibe coding agent 外面。」 |

總長約 3:00。（想更短就把鏡頭 7 的電商只播「有洞·全破」那半段。）

---

## 錄製小技巧
- `play_attack.py` 本身就有打字機節奏 + flag 紅字高亮(鏡頭 3、6、7);想更慢可自行調,想略過等待加 `--fast`。
- 每個「數字/flag 出現」的時刻(flag 跳出、7/7、0/7、convergence 7→0)**停 1–2 秒**。
- 終端機字體放大(18–20pt)、深色背景,`play_attack.py` 跟 `scan.py` 的彩色輸出錄起來最有「真的在打/在跑測試」的感覺。
- 鏡頭 6 的重點是「**同一隻 agent、同一套攻擊,在加固版每步都 no flag**」——這個前後對比是全片高潮,讓它完整播完。
- 旁白可事後配音或現場口述。

## 備援(現場)
影片播完後,可當場跑**鏡頭 4 vs 6 的 `scan.py`**(秒級、離線、確定)讓評審看「不是剪接的」——這段零風險。
