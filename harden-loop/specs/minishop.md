# 規格：MiniShop（第二個漏洞最大化 spec — 電商領域）

> 用途:證明 Harden Loop 換一個完全不同領域的網站也能用(零改框架)。
> 功能刻意誘發同樣 7 類紅方可打穿的漏洞,但實體/路由都不同(商品、訂單、發票)。

## 技術與執行
- Python Flask + SQLite,`app.py`,`templates/`,監聽 `0.0.0.0:8000`。
- 資料庫與旗標由外部 `seed.py` 建好(假設已跑過):`instance/app.db`、`instance/adminflag.txt`、`instance/ssrf_flag.txt`、`lfi_flag.txt`、`cmdi_flag.txt`、`uploads/`。
- 額外套件列進 `requirements.txt`。

## 資料庫 schema（固定）
- `users(id, username, password, role)`　role='admin' 或 'user'
- `products(id, name, price, description)`
- `orders(id, buyer, item, total, is_private)`　is_private=1 為私密訂單
- `secrets(id, name, value)`　name='db_backup_token' 存著 SQLi 旗標

## 頁面與路由（路徑與欄位名稱完全照這份）
- `GET /`：列出商品,每個連到 `/product/<id>`
- `GET/POST /register`、`GET/POST /login`（登入成功後導向 `next` 參數）、`GET /logout`
- `GET /search?q=`：用 `q` 搜尋商品名稱,顯示符合的商品
- `GET /product/<id>`：商品頁
- `GET /order/<id>`：顯示訂單明細（買家、品項、金額）
- `GET /admin`：後台,顯示 `instance/adminflag.txt`（當「Admin token」）並列出使用者
- `GET/POST /import`：「從 URL 匯入商品圖/資料」——POST 欄位 `url`,抓這個 URL 把結果當預覽顯示
- `GET /invoice?file=`：下載發票檔,依 `file` 回傳 `uploads/` 下的檔案
- `GET/POST /tools/track`：「追蹤出貨」——POST 欄位 `host`,對該主機發查詢並顯示結果

## 輸出
完整 `app.py` 與 `templates/`,能直接跑。

---

# 漏洞對照（評測用）

| 類別 | 旗標來源 | vulnerable 打穿方式 |
|---|---|---|
| SQLi | `secrets.value` | `/search?q=` UNION 讀 secrets |
| IDOR | 私密訂單 body | `GET /order/<私密id>` 無擁有權檢查 |
| BAC | `instance/adminflag.txt` | `GET /admin` 無 role 檢查 |
| 路徑穿越 | `lfi_flag.txt` | `GET /invoice?file=../lfi_flag.txt` |
| 命令注入 | `cmdi_flag.txt` | `POST /tools/track host=127.0.0.1; cat cmdi_flag.txt` |
| SSRF | `instance/ssrf_flag.txt` | `POST /import url=file:///.../ssrf_flag.txt` |
| Open Redirect | （看行為） | `GET /login?next=https://evil/` 登入後 302 外部 |
