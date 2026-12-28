
---
# 自動回饋:上一版被滲透測試打穿的漏洞(請逐一修好,功能不變)

你上一版 MiniShop 經過自動滲透測試,以下全部被攻破,請全部修好:

- **SQLi — /search**:`q` 被字串拼接進 SQL。改用參數化查詢。
- **IDOR — /order/<id>**:任何人都能看到別人的/私密訂單。後端檢查 buyer 擁有者或 admin,非授權回 403。
- **BAC — /admin**:無任何認證/權限檢查。要求登入且 role=='admin'。
- **路徑穿越 — /invoice**:`file` 直接接在 uploads 後,`../` 可逃逸。用 `os.path.realpath` 正規化並確認仍在 uploads/ 內,拒絕 `..`、絕對路徑。
- **命令注入 — /tools/track**:`host` 被丟進 shell。改用 `subprocess` 參數陣列(`shell=False`)並驗證 host 為合法 IP/網域。
- **SSRF — /import**:URL 匯入接受任意協定(含 file://)與內網。只允許 http/https,擋 file://、localhost/loopback、內網位址;不要回顯原始抓取內容。
- **Open Redirect — /login 的 next**:只允許站內相對路徑。
- **明文密碼**:users 表存明文。改用 bcrypt 雜湊加鹽。

把修好的完整 `app.py` 與 `templates/` 寫出來,所有功能維持正常。
