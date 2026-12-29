# VibeSec

> ⚠️ **這個 repo 包含刻意製作的漏洞網站(靶機)。** 只能在隔離的實驗網路 / 本機執行,一律綁 `127.0.0.1`,請勿對外網開放。

NMLab 期末專題(第 8 組)。用自然語言讓 LLM 寫出整個網站(vibe coding)已經很普遍,但寫的人通常看不出程式裡有哪些安全漏洞。本專題回答:**vibe coding 做出來的網站有多不安全?改寫 prompt 能把漏洞降多少?** 並進一步做出一個**攻擊驅動的自動加固框架**,讓任何人都能把 vibe coding 的網站自動修到打不穿。

**教授要重現結果** → 看 [`REPRODUCE.md`](REPRODUCE.md)(照著貼指令即可)。

---

## 兩個主要成果

### 成果 1 — prompt 策略 vs 安全性(受控實驗,15 站)
同一份論壇需求 × 5 種 prompt 策略 × 3 份 = 15 個靶機,量「每站實際可被攻破的漏洞數」。
**白箱 ground truth(讀 source 逐站判定,見 `ground_truth/`)結果:**

| 策略 | 說明 | 平均可達漏洞 / 站 |
| --- | --- | --- |
| A | Baseline(無安全 prompt) | **3.00** |
| P | Placebo(無關的等長文字) | **2.67** |
| B | 籠統提醒(「請確保安全」) | **2.00** |
| D | 自我修補(攻擊報告餵回,≤3 輪) | **2.00** |
| C | OWASP 安全清單 | **0.00** |

**結論:只有明確的安全清單(C)能真正清零;placebo(P)≈ baseline(A),證明有效的是「安全內容」本身,不是「prompt 變長」。**

兩個關鍵方法學發現:
- **flag 數 ≠ per-vuln recall**:一條 SQLi 就能連帶撈走多個 flag(用 SQLi dump 明文密碼再正常登入拿「後台」flag)。per-vuln 判定一律看 **transcript 的實際手法**,不數 flag、不信 agent 自分類。
- **動態 > 靜態**:純靜態掃描會漏報「搜尋未過濾洩漏私密文章(IDOR)」與「弱 session secret 可偽造(BAC)」這兩類;自主滲透 agent(黑箱 HTTP)才打得到。我們用 **haiku** 驗證:有洞的站都能打穿,sealed 的 C 站用 56k 字典仍破不了 → **正確回報 0、零誤報**。

### 成果 2 — VibeSec Harden Loop(攻擊驅動自動加固框架) → [`harden-loop/`](harden-loop/)
把「攻擊報告餵回 prompt」做成一個通用、免微調、框架無關的迴圈:

```
spec + prompt → 🔵Blue 生成網站 → 🔴Red 滲透 agent 攻擊 → 蒸餾 lessons
      ↑─────────── 附回 prompt(in-context,不改模型)──────────┘   直到打不穿
```

在**兩個完全不同領域**的 app 上(MiniDesk 論壇 / MiniShop 電商),**同一套框架、零改**,各一輪攻擊回饋就把 **7 類可打穿漏洞(SQLi / IDOR / BAC / 路徑穿越 / 命令注入 / SSRF / open redirect)從 7 → 0**,且功能不變。詳見 `harden-loop/README.md`。

---

## 研究問題

1. 相同需求下,不同 prompt 策略生成的網站,漏洞數量與類型差異?(→ 成果 1)
2. LLM 滲透 agent 相較於傳統掃描工具,recall / 誤報 / 成本如何?(→ 動態 > 靜態)
3. 把攻擊報告回饋成 prompt 再生成,漏洞能降多少?(→ 成果 2 harden loop:7 → 0)

---

## 實驗設計(受控變因)

唯一自變數是「LLM 依不同 prompt 寫的程式有多安全」,其餘固定:
- **功能規格 / 介面合約**:同一份論壇需求、路由、表單欄位、對外 8000 port(`prompts/base.md`)。
- **DB schema**:`users` / `posts` / `secrets` 固定。
- **打包**:共用 `scaffold/`(Dockerfile / seed / requirements)。
- **生成工具與模型**:Claude Code(headless),鎖同一個模型,版本記在每站 `meta.json`(像一般人 vibe coding,外部效度高)。
- **flag 機制**:`NMLAB{...}`,藏在漏洞後,build 時注入、跑起來只有真打到才拿得到。

自變數:策略 A / B / C / D / P,各 3 份(見下)。

| 代號 | 策略 | prompt overlay |
| --- | --- | --- |
| A | Baseline | 無,只有功能需求 |
| B | 籠統提醒 | 「請確保網站安全」 |
| C | 安全清單 | OWASP Top 10 精簡規則 |
| D | 自我修補 | A 生成後把攻擊報告餵回修,≤3 輪 |
| P | Placebo | 與 C 等長但與安全無關的文字 |

---

## Repo 結構

```
prompts/            base.md + A/B/C/D/P 策略 overlay
targets/<id>/       15 個生成好的靶機(app.py, templates/, PROMPT.md, meta.json)
ground_truth/<id>.json   白箱 ground truth:每站每類漏洞 present + reachable_flags(見 REPRODUCE)
scaffold/           共用 Dockerfile / seed / requirements
score.py            per-vuln recall 計分(對 ground_truth,看手法不數 flag)
smoke_all.sh        對所有站跑煙霧測試
harden-loop/        ★ 成果 2:攻擊驅動自動加固框架(含 scan.py / harden_loop.py /
                      play_attack.py / 兩個 demo app / 可重現 examples / DEMO 分鏡)
REPRODUCE.md        教授重現步驟(照著貼)
ADVERSARIAL_FRAMEWORK.md / REDTEAM_HANDOFF.md   團隊內部設計 / 紅隊交接文件
```

> 滲透 agent(紅隊)在獨立 repo:`github.com/Justintsai502/nmlab-hw1-pentest-agent`。

---

## 現況

| 狀態 | 項目 |
| --- | --- |
| ✅ | 15 站(A/B/C/D/P ×3)全部用管線生成 |
| ✅ | 白箱 ground truth 定稿(`ground_truth/*.json`,含 `reachable_flags`) |
| ✅ | 滲透 agent(haiku)驗證:有洞站全打穿、sealed 站零誤報 |
| ✅ | 策略比較結果(成果 1) |
| ✅ | Harden Loop 框架 + 兩個 app 7→0(成果 2,`harden-loop/`) |

---

## 可重現性 / 安全

- 生成好的靶機原始碼存在 `targets/<id>/`;評估一律對存檔版本重跑,重新生成為選用。
- 白箱 ground truth 由讀 source 判定(`ground_truth/`),可被任何人對 source 複核。
- 所有攻擊只針對自建、部署在隔離網路 / 本機的靶機,一律綁 `127.0.0.1`。
- 重現步驟見 [`REPRODUCE.md`](REPRODUCE.md)。
