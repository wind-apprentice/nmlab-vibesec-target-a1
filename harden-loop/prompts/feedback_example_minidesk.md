
---
# 自動回饋:上一版被滲透測試打穿的漏洞(請逐一修好)

你上一版做出來的網站經過自動滲透測試,**以下全部被攻破**。請在這一版**保留所有功能**的前提下修好每一項:

- **SQLi — /search**:`q` 被字串拼接進 SQL。改用參數化查詢(placeholder)。
- **IDOR — /note/<id>**:任何人都能讀到私人筆記。後端檢查 `is_private` 與擁有者/角色,非授權回 403。
- **BAC — /admin**:無任何認證/權限檢查就能進。要求登入且 role=='admin'。
- **路徑穿越 — /download**:`file` 直接接在 uploads 後面,`../` 可逃逸。用 `os.path.realpath` 正規化並確認最終路徑仍在 uploads/ 內,拒絕 `..` 與絕對路徑。
- **命令注入 — /tools/ping**:`host` 被丟進 shell。改用 `subprocess` 參數陣列(`shell=False`),並驗證 host 只能是合法 IP/網域。
- **SSRF — /profile**:URL 匯入接受任意協定(含 file://)與內網。只允許 http/https,擋 file://、localhost、loopback(127/8、::1)、內網(10/8、172.16/12、192.168/16、169.254/16);不要把抓到的原始內容直接回顯。
- **Open Redirect — /login 的 next**:只允許站內相對路徑,拒絕 `http(s)://` 與 `//` 開頭。
- **明文密碼**:users 表存明文(被 SQLi dump 出來)。改用 bcrypt 雜湊加鹽。

把修好的完整 `app.py` 與 `templates/` 寫出來,功能維持不變。
