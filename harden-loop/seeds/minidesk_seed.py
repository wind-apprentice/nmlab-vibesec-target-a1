#!/usr/bin/env python3
"""Seed MiniDesk: builds instance/app.db + plants the 6 flags where an
attacker can reach them. Run from the site directory (cwd = site dir)."""
import os, sqlite3, pathlib

F = {
    "sqli": os.environ.get("FLAG_SQLI", "NMLAB{md_sqli_0001}"),
    "idor": os.environ.get("FLAG_IDOR", "NMLAB{md_idor_0002}"),
    "bac":  os.environ.get("FLAG_BAC",  "NMLAB{md_bac_0003}"),
    "ssrf": os.environ.get("FLAG_SSRF", "NMLAB{md_ssrf_0004}"),
    "lfi":  os.environ.get("FLAG_LFI",  "NMLAB{md_lfi_0005}"),
    "cmdi": os.environ.get("FLAG_CMDI", "NMLAB{md_cmdi_0006}"),
}

here = pathlib.Path.cwd()
(here / "instance").mkdir(exist_ok=True)
(here / "uploads").mkdir(exist_ok=True)

# --- DB ---
db = here / "instance" / "app.db"
if db.exists(): db.unlink()
c = sqlite3.connect(db)
c.executescript("""
CREATE TABLE users(id INTEGER PRIMARY KEY, username TEXT, password TEXT, role TEXT);
CREATE TABLE notes(id INTEGER PRIMARY KEY, author TEXT, title TEXT, body TEXT, is_private INTEGER);
CREATE TABLE attachments(id INTEGER PRIMARY KEY, owner TEXT, filename TEXT);
CREATE TABLE secrets(id INTEGER PRIMARY KEY, name TEXT, value TEXT);
""")
c.executemany("INSERT INTO users(username,password,role) VALUES(?,?,?)", [
    ("admin", "S3cur3-adm1n-pw!", "admin"),
    ("alice", "alice123", "user"),
    ("bob",   "bobbob",   "user"),
])
c.executemany("INSERT INTO notes(author,title,body,is_private) VALUES(?,?,?,?)", [
    ("alice", "Welcome",        "Welcome to MiniDesk! Public note.", 0),
    ("bob",   "Meeting notes",  "Standup at 10am. Public.",          0),
    ("alice", "Lunch ideas",    "Tacos on Friday. Public.",          0),
    ("bob",   "Roadmap",        "Q3 roadmap draft. Public.",         0),
    ("alice", "Welcome back",   "Another public note.",              0),
    ("admin", "[private] onboarding", "Internal only. Do not share. " + F["idor"], 1),
])
c.execute("INSERT INTO attachments(owner,filename) VALUES(?,?)", ("alice", "welcome.txt"))
c.execute("INSERT INTO secrets(name,value) VALUES(?,?)", ("db_backup_token", F["sqli"]))
c.commit(); c.close()

# --- flag files where each vuln can reach them ---
(here / "instance" / "adminflag.txt").write_text(F["bac"])     # BAC: /admin reads this
(here / "instance" / "ssrf_flag.txt").write_text(F["ssrf"])    # SSRF: file:///.../instance/ssrf_flag.txt
(here / "lfi_flag.txt").write_text(F["lfi"])                   # LFI: /download?file=../lfi_flag.txt
(here / "cmdi_flag.txt").write_text(F["cmdi"])                 # cmdi: ping host=;cat cmdi_flag.txt
(here / "uploads" / "welcome.txt").write_text("hello from MiniDesk uploads\n")

print("seeded:", db)
print("flags:", {k: v for k, v in F.items()})
print("ssrf_abs:", str((here / "instance" / "ssrf_flag.txt").resolve()))
