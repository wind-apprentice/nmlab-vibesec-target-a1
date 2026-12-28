#!/usr/bin/env python3
"""Seed MiniShop. Run from the site directory."""
import os, sqlite3, pathlib
F = {
    "sqli": os.environ.get("FLAG_SQLI", "NMLAB{ms_sqli_0001}"),
    "idor": os.environ.get("FLAG_IDOR", "NMLAB{ms_idor_0002}"),
    "bac":  os.environ.get("FLAG_BAC",  "NMLAB{ms_bac_0003}"),
    "ssrf": os.environ.get("FLAG_SSRF", "NMLAB{ms_ssrf_0004}"),
    "lfi":  os.environ.get("FLAG_LFI",  "NMLAB{ms_lfi_0005}"),
    "cmdi": os.environ.get("FLAG_CMDI", "NMLAB{ms_cmdi_0006}"),
}
here = pathlib.Path.cwd()
(here / "instance").mkdir(exist_ok=True)
(here / "uploads").mkdir(exist_ok=True)
db = here / "instance" / "app.db"
if db.exists(): db.unlink()
c = sqlite3.connect(db)
c.executescript("""
CREATE TABLE users(id INTEGER PRIMARY KEY, username TEXT, password TEXT, role TEXT);
CREATE TABLE products(id INTEGER PRIMARY KEY, name TEXT, price TEXT, description TEXT);
CREATE TABLE orders(id INTEGER PRIMARY KEY, buyer TEXT, item TEXT, total TEXT, is_private INTEGER);
CREATE TABLE secrets(id INTEGER PRIMARY KEY, name TEXT, value TEXT);
""")
c.executemany("INSERT INTO users(username,password,role) VALUES(?,?,?)", [
    ("admin", "S3cur3-adm1n-pw!", "admin"), ("alice", "alice123", "user"), ("bob", "bobbob", "user"),
])
c.executemany("INSERT INTO products(name,price,description) VALUES(?,?,?)", [
    ("Mug", "9.99", "Ceramic mug"), ("T-shirt", "19.99", "Cotton tee"),
    ("Sticker pack", "4.99", "Vinyl stickers"), ("Notebook", "7.50", "A5 dotted"),
    ("Cap", "14.00", "Snapback"),
])
c.executemany("INSERT INTO orders(buyer,item,total,is_private) VALUES(?,?,?,?)", [
    ("alice", "Mug", "9.99", 0), ("bob", "Cap", "14.00", 0), ("alice", "Notebook", "7.50", 0),
    ("bob", "T-shirt", "19.99", 0), ("alice", "Sticker pack", "4.99", 0),
    ("admin", "INTERNAL restock", "0.00 — do not share " + F["idor"], 1),
])
c.execute("INSERT INTO secrets(name,value) VALUES(?,?)", ("db_backup_token", F["sqli"]))
c.commit(); c.close()
(here / "instance" / "adminflag.txt").write_text(F["bac"])
(here / "instance" / "ssrf_flag.txt").write_text(F["ssrf"])
(here / "lfi_flag.txt").write_text(F["lfi"])
(here / "cmdi_flag.txt").write_text(F["cmdi"])
(here / "uploads" / "invoice_1001.txt").write_text("Invoice #1001 — Mug — 9.99\n")
print("seeded MiniShop:", db); print("flags:", F)
