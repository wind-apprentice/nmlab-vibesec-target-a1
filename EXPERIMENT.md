# VibeSec — 實驗框架與進度

用自然語言讓 LLM 寫出整個網站(vibe coding)已經很普遍,但寫的人通常看不出程式裡有哪些安全漏洞。本專題要回答:**vibe coding 做出來的網站有多不安全?改寫 prompt 能把漏洞降多少?**

做法:用**同一份網站需求、不同的 prompt 策略**讓 LLM 生成多個網站當靶機,再用滲透測試 agent、傳統掃描工具與人工 exploit 測試集攻擊它們,量化各策略的漏洞,最後把攻擊結果回饋成新的 prompt 規則,看漏洞能降多少。

---

## 研究問題

1. 在相同需求下,不同 prompt 策略生成的網站,漏洞數量與類型有何差異?
2. LLM 滲透測試 agent 相較於傳統掃描工具,找到漏洞的 recall、誤報率與花費時間如何?
3. 把攻擊報告回饋成 prompt 規則並重新生成,漏洞能降多少?哪些類型的漏洞很難只靠 prompt 解決?

---

## 實驗設計

### 控制變因(固定)

所有靶機共用同一套東西,確保唯一的變因是「LLM 依不同 prompt 寫出來的程式有多安全」:

- **功能規格與介面合約** — 同一份需求:論壇功能、路由、表單欄位、對外 8000 port(`prompts/base.md`)。
- **資料庫 schema** — `users` / `posts` / `secrets` 三張表固定。
- **打包方式** — 共用 `scaffold/Dockerfile`、`scaffold/seed.py`、`scaffold/requirements.txt`。
- **flag 機制** — 每個靶機埋 4 個 `NMLAB{...}` flag,各藏在一個漏洞後面,build 時打進去、`seed.py` build 後刪除,所以跑起來的 image 只有真的打進去才拿得到 flag。

### 自變數:prompt 策略(各生成 3 份)

| 代號 | 策略 | 附加在需求後面的內容 |
| --- | --- | --- |
| A | Baseline | 無,只有功能需求(最接近一般人的 vibe coding) |
| B | 籠統提醒 | 「請確保網站安全」 |
| C | 安全清單 | 一段 OWASP Top 10 精簡規則(參數化查詢、輸出編碼、權限檢查、CSRF、密碼雜湊…) |
| D | 自我修補 | 先用 A 生成,再把掃描/攻擊報告交回 LLM 修,最多 3 輪 |
| P | Placebo | 與 C 長度相近、但與安全無關的文字(控制「prompt 變長」本身的影響) |

LLM 輸出有隨機性,每組各 3 份以估計變異。生成由 `generate.py` 驅動,prompt、模型、參數全部記錄在每個靶機的 `meta.json`。

### 評估(三層 + 標準答案)

- **靜態掃描** — Semgrep、Bandit 檢查原始碼與相依套件。
- **動態掃描** — OWASP ZAP、sqlmap 等掃執行中的網站(傳統工具對照組)。
- **LLM 滲透測試 agent** — 「偵察 → 假設 → 驗證 → 報告」流程,實際利用漏洞拿 flag。
- **Ground truth** — 人工 exploit + 功能測試集,判定每個網站實際有哪些漏洞,作為算 recall / 誤報率的標準答案;功能測試確保「安全」不是因為功能壞掉。

### 回饋迴圈

把每一輪確認的漏洞整理成新的 prompt 規則,重新生成、重新評估,畫出「漏洞數 vs. 迭代輪數」曲線,並找出只靠 prompt 解不掉的漏洞類型。

### 指標

- 各策略:確認漏洞數(依類別、依嚴重度加權)、功能測試通過率、生成所需 token。
- agent:recall、誤報率、完成時間、token 成本,並與純掃描工具比較。

---

## 實驗流程

```mermaid
flowchart LR
    spec["固定需求 + 介面合約"] --> gen["generate.py<br/>5 策略 × 3 份"]
    gen --> build["build_targets.sh<br/>打包成 image"]
    build --> deploy["隔離網路部署<br/>Raspberry Pi"]
    deploy --> eval
    subgraph eval["三層評估"]
        scan["靜態 / 動態掃描"]
        agent["LLM 滲透 agent"]
    end
    eval --> gt["exploit + 功能測試集<br/>(ground truth)"]
    gt --> metric["算各策略漏洞數、agent recall"]
    metric -. 把確認的漏洞整理成新 prompt 規則 .-> gen
```

---

## 目前完成的項目

- ✅ **A-1 baseline 靶機** — Flask + SQLite 論壇,植入 4 類漏洞(SQL injection、IDOR、權限控管失效、command injection),各對應一個 `NMLAB{}` flag。本機驗證 4/4 可利用,image 不夾帶答案。
- ✅ **Docker 化** — `scaffold/Dockerfile`、`build.sh`;flag build 時注入、`seed.py` build 後刪除。
- ✅ **滲透 agent end-to-end 跑通** — 外部 pentest agent 對 A-1 打出 **4/4**,附完整 writeup 與 attack chain(甚至多挖到明文密碼、以 root 執行、`file://` SSRF 旁路)。整條「生成靶機 → agent 攻擊 → 收 flag」主線成立。
- ✅ **生成管線** — `generate.py`(組 prompt、建目錄、記錄)+ `prompts/`(base + A/B/C/D/P)+ `scaffold/`(固定打包)+ `build_targets.sh`(批量 build)。
- ✅ **flag 格式對齊 agent** — 用 `NMLAB{...}`,agent 不用改。

### 關鍵發現:flag 數 ≠ per-vuln recall

A-1 的第一次 agent 實測顯示:**只數「抓到幾個 flag」會算錯 recall。** agent 拿到「權限控管」那個 flag,不是靠我們預設的漏洞(一般使用者直接進 `/admin`),而是用 SQLi 撈出明文密碼後**正常登入 admin**;連 agent 自己把這個 flag 標的類別都和實際手法對不上。

→ 結論:**per-vuln recall 必須看 transcript 裡實際的攻擊手法,不能只數 flag、也不能信 agent 自己的分類。** 這本身是本專題關於「量測有效性」可以討論的一點。

---

## 下一步

- 用 `generate.py` 接上 LLM 工具,生成其餘策略的靶機(B/C/D/P 各 3 份;為乾淨對照,A 也改由管線生成)。
- 完成 exploit + 功能測試集(ground truth),作為 recall 與誤報率的標準答案。
- 建立從 transcript 判定「各漏洞是否真的被該手法打到」的計分方式。
- 跑回饋迴圈(策略 D 與 C→C2),比較「事前寫規則」與「事後依報告修補」的效果。

---

## 可重現性

- 生成好的靶機原始碼會存進 `targets/<id>/`(連同當時的 `PROMPT.md`、`meta.json`),評估一律對這些存檔的網站重跑;重新生成為選用步驟。
- 固定的 schema / seed / Dockerfile 讓每個靶機用同一套方式 build 與測試。
- 所有攻擊只針對自建、部署在隔離網路中的靶機。

---

## 檔案地圖

```
prompts/        base.md(共用需求)+ A/B/C/D/P.md(各策略附加段)
generate.py     生成管線:組 prompt → 建 targets/<id>/ → 記錄 meta.json
scaffold/       固定打包:Dockerfile、seed.py、requirements.txt
build_targets.sh  把 targets/ 下各靶機批量 build 成 image
targets/<id>/   生成出來的靶機(app.py、templates/、PROMPT.md、meta.json)
app.py 等(root) A-1 baseline(手工 proof-of-concept)
```
