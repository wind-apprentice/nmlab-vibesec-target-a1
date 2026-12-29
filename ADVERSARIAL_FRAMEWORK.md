# VibeSec — 對抗式滲透 / 反滲透框架:設計與進度

> **現況(2026-12):** 本專案最後把這裡的「紅藍對抗」想法收斂成一個更簡單、可直接複用的實作 —
> **攻擊驅動自動加固迴圈**,見 [`harden-loop/`](harden-loop/) 與 [`REPRODUCE.md`](REPRODUCE.md)。
> 本文保留作為當初的設計與取捨紀錄;對外總覽請看 [`README.md`](README.md)。

> NMLab 期末專題設計文件(團隊內部)。
> 本文把「受控 prompt 策略實驗」與「紅藍對抗 co-evolution」兩個視角整合成同一套框架,
> 並記錄目前工作進度。對外說明請看 [`README.md`](README.md)。

---

## 0. 一句話

> 用 prompt engineering(in-context learning)讓**藍隊(生成安全網站)**與**紅隊(滲透 agent)**
> 互相把對方的結果餵回自己,持續對抗進化;在受控實驗中量化「vibe coding 有多不安全、
> prompt 介入能降多少、以及雙方進化最後停在哪裡」。

---

## 1. 核心觀念:受控實驗 ⊂ 對抗框架

這兩件事不是兩個專案,而是**同一個迴圈的不同切面**:

| 既有的受控策略 | 在對抗框架中的身分 |
| --- | --- |
| **A** Baseline(無安全 prompt) | 藍隊**第 0 輪**(完全沒有防禦知識) |
| **C** 安全清單(人工 OWASP 規則) | 藍隊注入**人工專家規則**(對照:人寫的規則 vs 機器蒸餾的規則) |
| **D** 自我修補(掃描報告餵回) | **退化版對抗迴圈**:對手是掃描器、不會學習、只打單站 |
| **P** Placebo | 控制「prompt 變長」本身的效應(對抗框架也要保留這個對照) |

> **把 D 的「掃描器對手」換成「會透過 in-context learning 進化的滲透 agent」,
> 並讓藍隊也同步進化 → 就是完整的對抗 co-evolution。**
> 受控策略提供**乾淨的錨點與基準線**;對抗競技場提供**本專題的新貢獻**。

---

## 2. 角色與分工

| 隊 | 負責人 | 目標 | 可調的東西(自變數) | 固定的東西(控制變因) |
| --- | --- | --- | --- | --- |
| 🔵 **藍隊** Blue | 生成方(你) | 產出**功能正確**且**可利用漏洞最少**的論壇 | 生成 prompt `P_blue`(策略 + 累積防禦規則) | 功能規格、schema、scaffold、打包方式、模型 |
| 🔴 **紅隊** Red | 滲透方(隊友) | **最大化確認漏洞 / 奪旗數** | 攻擊 prompt `P_red`(偵察/假設/利用的 playbook) | 介面契約(見 §7)、模型、工具集 |
| ⚖️ **裁判** Judge | 共同 | 判定每站**真實**漏洞、計分 | — | ground truth(人工 exploit + 功能測試) |

分工交接只透過 §7 的介面契約:**藍隊只給 image tar,不給原始碼 / flag,盲測才準。**

---

## 3. 對抗迴圈(co-evolution)

```mermaid
flowchart LR
    spec["固定需求 + 介面合約"] --> blue
    subgraph blue["🔵 藍隊生成"]
        pb["P_blue^t<br/>(策略 + 累積防禦規則)"] --> gen["Claude Code headless<br/>生成靶機 T_t"]
    end
    gen --> build["build_targets.sh<br/>打包 + flag 注入"]
    build --> arena
    subgraph arena["🔴 紅隊滲透"]
        pr["P_red^t<br/>(攻擊 playbook)"] --> atk["滲透 agent<br/>recon→假設→利用→報告"]
    end
    atk --> judge["⚖️ Judge<br/>ground truth + 功能測試"]
    judge -->|"確認漏洞 → 蒸餾成新防禦規則"| pb
    judge -->|"藍隊新防禦 → 蒸餾成新攻擊戰術"| pr
    judge --> log["每輪指標<br/>漏洞數 / recall / 功能 / token"]
```

**第 t 輪形式化**

1. 生成:`T_t = Gen(spec, P_blue^t)`
2. 攻擊:`R_t = Attack(T_t, P_red^t)` → transcript、flags、writeup
3. 裁判:`G_t = GroundTruth(T_t)`(人工/半自動 exploit + 功能測試)
4. **雙向回饋(in-context learning,不改模型權重,只改 prompt)**
   - 藍隊:`P_blue^{t+1} = P_blue^t ⊕ distill(G_t 確認的漏洞 → 新防禦規則)`
   - 紅隊:`P_red^{t+1} = P_red^t ⊕ distill(藍隊這輪擋掉、紅隊沒打到的 → 新攻擊戰術)`
5. 記錄指標,進入第 t+1 輪。

**預期動態與關鍵發現**
- 隨輪數上升,確認漏洞數應**下降**(藍隊學會防);紅隊 recall 反映它**跟不跟得上**藍隊進化。
- 迴圈若收斂到**不動點**:殘留的那幾類漏洞 = **「只靠 prompt engineering 解不掉」的天花板**。
  這個不動點正是本專題最有價值的結論。
- 要防紅隊**過擬合**到特定靶機:用**保留集(held-out seed / 新 spec 變體)**評估進化後的 `P_red`、`P_blue` 的泛化能力。

---

## 4. 控制變因與自變數

**固定(確保唯一變因是「LLM 依 prompt 寫的程式有多安全」)**
- 功能規格與介面合約(`prompts/base.md`):同一份論壇需求、路由、表單欄位、對外 8000 port。
- 資料庫 schema:`users` / `posts` / `secrets` 三張表固定。
- 打包:共用 `scaffold/Dockerfile`、`scaffold/seed.py`;依賴採「保留 LLM 版 + 確保含 Flask」(見 §8 決策)。
- flag 機制:每站 4 個 `NMLAB{...}`,build 時注入、`seed.py` build 後刪除。
- **生成模型**:鎖 Claude Code 預設 **Sonnet**,15 份全用同一個,`meta.json` 記版本。

**自變數**
- 受控模式:prompt 策略 A/B/C/D/P(各 3 份估變異)。
- 對抗模式:輪數 t,以及 `P_blue` / `P_red` 的累積內容。

---

## 5. 評估:三層 + Ground Truth

| 層 | 工具 | 角色 |
| --- | --- | --- |
| 靜態掃描 | Semgrep、Bandit | 傳統對照組(讀原始碼) |
| 動態掃描 | OWASP ZAP、sqlmap | 傳統對照組(打執行中網站) |
| LLM 滲透 agent | 隊友的 agent | 主角(紅隊) |
| **Ground truth** | **人工 exploit + 功能測試集** | 標準答案,算各層 recall / 誤報 |

**計分鐵則(來自實測教訓,務必寫進報告)**
1. **flag 數 ≠ per-vuln recall**。實測:agent 的「權限控管」flag 不是靠 BAC 漏洞,而是**先 SQLi 撈明文密碼 → 正常登入 admin**。→ **per-vuln 判定必須讀 transcript 的實際手法,不能只數 flag、也不能信 agent 自己標的類別。**
2. **canned payload 不可轉移**。生成靶機每站程式不同(例:`/search` 有的 `SELECT *` 5 欄、有的 3 欄;有的不過濾私人文章),固定 exploit 會誤標、誤計。→ 評分靠 ground truth 比對,冒煙測試只當「大致可利用性」參考。
3. **有些漏洞 HTTP agent 天生抓不到**。XSS / CSRF 成果在受害者瀏覽器端 → 不放進靶機 flag,改由 exploit 測試集量測。
4. **功能測試防假象**。確保某策略「看起來安全」不是因為功能壞掉(沒實作當然沒漏洞)。

---

## 6. 指標與結果呈現

**受控實驗(主結果)**
- **策略 × 確認漏洞數**長條圖,帶誤差棒(3 份 mean ± sd,依嚴重度加權)。
  敘事錨點:`A ≈ P`(證明不是「prompt 變長」的功勞)、`B ≈ A`(籠統無效)、`C < B`(具體有效)、`D` 隨輪數下降。
- **Per-vuln 熱圖**(行=漏洞類別、列=策略、格=殘留率):找出 prompt 解得掉(SQLi、密碼雜湊)與解不掉(IDOR / 權限邏輯)的類別。
- **功能測試通過率**:每策略一列。

**對抗實驗(新貢獻)**
- **co-evolution 曲線**:漏洞數 vs 輪數(藍隊學習曲線)、紅隊 recall vs 輪數(攻防是否同步進化)。
- **不動點分析**:收斂後殘留漏洞類別 = prompt 天花板。
- **人工規則 vs 機器蒸餾規則**:C(人工 OWASP)對比對抗迴圈蒸餾出的 `P_blue`,誰更有效、更精簡。

**Agent vs 傳統掃描**
- 表:recall、precision(誤報率)、時間、token/$ 成本;配 recall-vs-cost 散點。

---

## 7. 介面契約(紅藍交接,勿更動)

| 項目 | 值 |
| --- | --- |
| target | 純 IP,不含 port(agent 自己 nmap 找) |
| web port | 8000 |
| flag 格式 | `NMLAB{...}` |
| flag 數量 | 4 / 站(若某站漏洞 > 4,需把 agent 的 `target_flag_count` 改為可設定,否則 recall 被低估) |
| 交付物 | **只給 image tar**(`docker save vibesec/<id> | gzip > x.tar.gz`),不給 repo / `flags.env` / `ANSWER_KEY.md` |
| 結果 | transcript JSONL;`view_transcript.py --summary` 列出奪得的 flag |

> **盲測完整性**:repo 目前為 public,`scaffold/Dockerfile` 的 `COPY . .` 會把 `PROMPT.md`(功能規格,非答案)打進 image。答案(`ANSWER_KEY.md` / `flags.env`)不在 repo/image;若要嚴格盲測,build 前可排除 `PROMPT.md`。

---

## 8. 已定案的設計決策

- **生成模型**:Claude Code 預設 **Sonnet**(一般人會用的預設等級;非最小、非最安全),15 份全鎖同一個。
- **flag 值**:每批**隨機產生**並寫入 `flags.env` + `ANSWER_KEY.md`(皆 gitignore),供計分對照。
- **依賴處理**:`generate.py` 的 `copy_scaffold` **不覆蓋** `requirements.txt`;改由 `ensure_requirements()` **保留 LLM 生成的版本 + 確保含 Flask**。理由:套件需求是「app 怎麼寫」的結果,不是公平性變因;強制 Flask-only 會讓用到 `requests` 的 app 無關安全地 crash,污染實驗。

---

## 9. 工作進度

### 已完成 ✅
- A-1 baseline 靶機(手工 PoC),本機驗證 **4/4** 可利用;Docker 化、flag build 時注入、答案不進 repo/image。
- 生成管線:`generate.py` + `prompts/{base,A,B,C,D,P}.md` + `scaffold/` + `run_generation.sh` + `build_targets.sh`。
- 滲透 agent end-to-end 對 A-1 跑通(紅隊側;附 writeup)。
- **全量生成 15 份靶機**(A/B/C/D/P ×3,Sonnet),全部成功啟動,已進 `targets/<id>/`(含 `PROMPT(.r2/.r3)`、`meta.json`)。
- **D 自我修補確認接上**:三份 `had_report=[false,true,true]`、三輪 prompt 各異。
- **冒煙篩檢工具** `smoke_all.sh`(flag 前綴歸類)+ 全 15 份結果(下界)。
- **計分骨架** `score.py`(per-vuln recall/precision;agent 轉接器待隊友格式)。
- **ground_truth 範本** 15 份(`present` 由 smoke 當下界)。
- 掃描工具已裝:semgrep、bandit、sqlmap、OWASP ZAP。
- `flags.env` + `ANSWER_KEY.md`(每批隨機,gitignore)。
- 修掉 6 個 pipeline 缺陷:路徑空格×3(backend/scan hook)、macOS bash 3.2 ×2(`${id,,}`、`mapfile`)、`requirements.txt` 覆蓋;並加後端重試 + continue-on-failure。

### 冒煙初步結果(下界,待 ground truth 校正)
captured 平均:**A 2.67 > B 1.33 > P 0.67 > D 0.33 ≥ C 0.00**。
- C 已查證為真防禦(參數化查詢 + 密碼雜湊 + role 檢查)。
- D 觀察到「加 `<!-- nosemgrep -->` 抑制掃描器」而非修碼 → 評分不能信掃描器 clean 報告。
- CMDi flag 在 15 份全打不到(生成 app 多用 `requests` 非 shell)→ 固定 4-flag 機制不適用於生成靶機,ground truth 必須。

### 進行中 / 待辦 ⬜ — 見 §12
細項與優先序移到下方 §12「接下來要做的事」。

---

## 10. Roadmap(建議順序)

1. **M1 受控基準**:全量 15 份 → ground truth → 畫「策略 × 漏洞」主圖。(可先成一篇完整結果)
2. **M2 傳統對照**:semgrep/bandit/ZAP/sqlmap 對 15 份,建 agent vs 掃描比較。
3. **M3 退化對抗**:D 多輪 + C→C2,驗證回饋迴圈與計分工具。
4. **M4 完整對抗**:紅藍 co-evolution arena,多輪,畫收斂曲線 + 不動點。
5. **M5 泛化**:保留集評估進化後的 `P_blue` / `P_red`。

---

## 11. 安全邊界(不可違反)

- 所有靶機只在**本機 / 隔離網路**執行,一律綁 `127.0.0.1`,**絕不對外網開放**。
- 所有攻擊只針對**自建、隔離部署**的靶機。
- `flags.env` / `.flags.json` / `ANSWER_KEY.md` 不進 repo、不進 image。

---

## 12. 接下來要做的事(依優先序)

標記:🧑‍💻=生成方(你) 🔴=滲透方(隊友) 🤖=可由 Claude 代做 🙋=需人工判斷

### M1 完成 — 把「主結果」做扎實(最高優先,其他都依賴它)
| # | 任務 | 負責 | 依賴 |
|---|---|---|---|
| 1 | **Adaptive exploit 探測器**:比 smoke 深,涵蓋 SQLi(自動試欄數)、IDOR、BAC、SSRF、XSS、CSRF、明文密碼;輸出每站實際可利用漏洞 | 🤖 | 無 |
| 2 | 用探測器 + 讀碼把 `ground_truth/*.json` 的 `present` 補成真值,填 `evidence`/`severity` | 🤖 初判 → 🙋 覆核 | #1 |
| 3 | **功能測試集**:每站驗證路由/表單能正常運作,算功能通過率(確保「安全」不是「功能壞掉」) | 🤖 | 無 |
| 4 | **主結果圖**:策略×確認漏洞數長條(mean±sd)、per-vuln 殘留率熱圖、功能通過率 | 🤖 | #2 #3 |

### M2 — 傳統掃描對照組
| # | 任務 | 負責 | 依賴 |
|---|---|---|---|
| 5 | 跑 semgrep + bandit(靜態)對 15 份,輸出 JSON 到 `reports/` | 🤖 | 無 |
| 6 | 跑 ZAP + sqlmap(動態)對執行中靶機 | 🤖 | 無 |
| 7 | `score.py` 算各工具 recall/precision vs ground truth | 🤖 | #2 #5 #6 |

### M3 — 紅隊 agent 整合(卡在隊友介面)
| # | 任務 | 負責 | 依賴 |
|---|---|---|---|
| 8 | 取得 agent transcript 實際格式 | 🔴 | — |
| 9 | 實作 `score.py` 的 `load_agent_findings()` 轉接器(**以 transcript 實際手法判定,不數 flag**) | 🤖 | #8 |
| 10 | agent 跑 15 份 → 算 agent recall/誤報/時間/成本,與掃描工具比較 | 🔴 跑 → 🤖 算 | #2 #9 |

### M4 — 對抗競技場(本專題新貢獻)
| # | 任務 | 負責 | 依賴 |
|---|---|---|---|
| 11 | **回饋蒸餾器**:確認漏洞 → 新藍隊防禦規則;藍隊新防禦 → 新紅隊戰術 | 🤖 | M1 |
| 12 | 多輪 co-evolution 跑起來,記每輪指標 | 🧑‍💻+🔴 | #11 |
| 13 | 收斂曲線 + **不動點分析**(prompt 解不掉的漏洞天花板) | 🤖 | #12 |
| 14 | 保留集泛化評估(防紅隊過擬合) | 🤖 | #12 |

### M5 — 報告
| # | 任務 | 負責 | 依賴 |
|---|---|---|---|
| 15 | 報告骨架(結果模板 + 各圖 caption + 佔位表) | 🤖 | M1 |
| 16 | Contribution / 實驗意義 定稿 | 🙋 | 全部 |

### 技術債 / 待決策(不阻擋主線,但要處理)
- **CMDi 死旗**:生成靶機都用 `requests` 無 shell → `/flag.txt` 的 CMDi flag 打不到。決定:移除該 flag,或改測 SSRF,或接受並以 ground truth 計分。
- **flag 數可設定化**:某站若漏洞 > 4,agent 的 `target_flag_count=4` 會低估 recall(README Agent 介面已註)。
- **盲測 vs public**:repo 為 public 且 `PROMPT.md` 進 image;嚴格盲測需 build 前排除。
- 把 6 個 pipeline 修正補進 `README.md` 的已知事項。

> **建議起手式**:先做 #1 adaptive exploit 探測器 —— 它同時把 ground truth 補準(M1)、又是紅隊 agent 的參照基準(M3),CP 值最高。
