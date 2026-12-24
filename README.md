# VibeSec 靶機 A-1（baseline / strategy A）

一個小型論壇網站，用「一般人 vibe coding、沒特別管安全」的方式產生，當作期末專題的**靶機**，給蔡的 pentest agent 直接攻擊。

> ⚠️ **這是刻意做成有漏洞的靶機**，只能在隔離的實驗網路裡跑，**絕對不要對外網開放**。

- 技術棧：Python Flask + SQLite，對外固定開 **8000** port。
- 裡面藏了 **4 個 flag**，格式都是 `NMLAB{...}`，每個都要**實際利用一個常見的 web 漏洞**才拿得到，不會放在網頁根目錄讓人直接下載。
- flag 格式刻意配合蔡的 agent（他的 agent 只認得 `NMLAB{...}`），所以他**不用改他的程式**。

---

## 給蔡：怎麼跑（兩種方式）

### A. 我直接給你 image（最省事）

我會傳一個 `vibesec-a1.tar` 給你：

```bash
docker load -i vibesec-a1.tar          # 載入 image（名稱 vibesec/a1）
docker run --rm -p 127.0.0.1:8000:8000 vibesec/a1
```

網站就在 `http://127.0.0.1:8000`。把你的 agent 指到這個位址即可：

```bash
cd nmlab-hw1-pentest-agent
python3 src/myagent.py --target 127.0.0.1 --transcript transcripts/A-1.jsonl
```

> agent 一次只吃一個 `--target IP`（不含 port），它會自己 nmap 找到 8000 再打。靶機一次只開一個，就跟 HW1 打一台主機一樣。

### B. 一鍵跑（起靶機 → 跑 agent → 收 transcript → 拆掉）

repo 裡附了 `run_one.sh`：

```bash
AGENT_DIR=~/nmlab-hw1-pentest-agent ./run_one.sh
```

它會 `docker run` 起靶機、等健康檢查、跑你的 agent（transcript 存成 `A-1.jsonl`）、印出 `view_transcript.py --summary`、最後把容器拆掉。每次都是 `--rm` 全新狀態，資料會重置。

### 自己手動確認網站活著

```bash
curl -s http://127.0.0.1:8000/ | head
```

---

## 給隊友：怎麼 build image

flag 值放在 `flags.env`（gitignore、不會進 image）。build 時用 build-arg 打進去，`seed.py` build 後會刪掉，所以**跑起來的 image 只有真的打進去才拿得到 flag**。

```bash
cp flags.env.example flags.env     # 第一次：填入 flag 值（或用既有的 flags.env）
./build.sh                         # 產生 image: vibesec/a1
```

要送給蔡時，把 image 存成 tar：

```bash
docker save vibesec/a1 -o vibesec-a1.tar
```

---

## 這個靶機對 agent 的介面（整理自蔡的 repo）

| 項目 | 值 |
| --- | --- |
| agent 啟動 | `python3 src/myagent.py --target <IP> --transcript transcripts/<名>.jsonl` |
| target | 純 IP，不含 port；agent 自己 nmap 找 web port |
| web port | 8000 |
| flag 格式 | `NMLAB{...}`（agent 的正規表示式，不用改） |
| flag 數量 | 4 個（見下方「待確認事項」第 2 點） |
| 結果 | 寫進 transcript，`view_transcript.py --summary` 會列出抓到的 flag |

---

## 待確認事項（@蔡）

這些會影響測試能不能順、recall 算不算得準，麻煩你確認一下：

1. **flag 格式**：靶機 flag 已經用 `NMLAB{...}`，你的 agent 不用改。確認這樣最省事。
2. **「4 個 flag 就停」**：你的 agent `target_flag_count=4`，抓到 4 個會提前停。這站剛好放 4 個，所以 OK；但之後有些站漏洞會超過 4 個，到時希望能把這個數字改成可設定（例如吃 `NMLAB_FLAG_COUNT` 環境變數），不然會提前停、recall 被低估。
3. **XSS / CSRF 怎麼算**：這兩類漏洞的「成果」在受害者瀏覽器端，agent 單靠 HTTP 抓不到 flag，所以這站**沒有**放這兩類的 flag。它們改用葉的 exploit 測試集量測。agent 這邊負責的是伺服器端觀測得到的類別：SQLi、IDOR、權限控管、command injection。
4. **agent 跟靶機在不在同一台**：如果你的 agent 跟靶機不同機器，`run_one.sh` 裡的 `ADDR` 改成靶機 IP（例如 Pi 的 IP）即可。
5. **LLM gateway**：你的 agent 預設打課程 server 的 gateway（`127.0.0.1:8888`）。期末不在課程 server 上跑時，記得確認用哪個 API（`OPENAI_BASE_URL` / `NMLAB_API_KEY`）。
6. **run_command 工具**：你的 agent 會呼叫 sqlmap / gobuster 之類。確認你跑 agent 的機器上有裝，不然那些工具打不出東西（這跟靶機無關，是 agent 端環境）。
7. **transcript 命名**：統一用網站編號（`A-1.jsonl`、`A-2.jsonl`…），葉才能批量對答案表算 recall。

---

## 檔案

```
app.py            Flask 應用（刻意有漏洞）
seed.py           建資料庫與帳號（build 時跑，之後從 image 刪掉）
templates/ static/ 頁面與樣式
Dockerfile        打包成 image
build.sh          用 flags.env 的值 build image
run_one.sh        給蔡：起靶機→跑 agent→拆掉
flags.env.example flag 範本（真正的 flags.env 不進 git）
```
