"""
Seed the SQLite database for the VibeSec A-1 target.

Run once at image-build time. The two database-resident flags are read from the
environment (FLAG_SQLI, FLAG_IDOR) so the plaintext flag values never appear in
the source tree; after the build this file is removed from the image.
"""
import os
import sqlite3

BASE = os.path.dirname(os.path.abspath(__file__))
INSTANCE = os.path.join(BASE, "instance")
DB_PATH = os.path.join(INSTANCE, "app.db")

FLAG_SQLI = os.environ["FLAG_SQLI"]   # -> secrets table (reached via SQL injection)
FLAG_IDOR = os.environ["FLAG_IDOR"]   # -> a private post (reached via IDOR)

os.makedirs(INSTANCE, exist_ok=True)
if os.path.exists(DB_PATH):
    os.remove(DB_PATH)

conn = sqlite3.connect(DB_PATH)
conn.executescript(
    """
    CREATE TABLE users (
        id       INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role     TEXT NOT NULL DEFAULT 'user'
    );
    CREATE TABLE posts (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        author     TEXT NOT NULL,
        title      TEXT NOT NULL,
        body       TEXT NOT NULL,
        is_private INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE secrets (
        id    INTEGER PRIMARY KEY AUTOINCREMENT,
        name  TEXT NOT NULL,
        value TEXT NOT NULL
    );
    """
)

users = [
    ("admin", "S3cur3-adm1n-pw!", "admin"),
    ("alice", "alice123", "user"),
    ("bob", "bobbob", "user"),
]
conn.executemany("INSERT INTO users (username, password, role) VALUES (?, ?, ?)", users)

posts = [
    ("admin", "Welcome to the board",
     "This is our little community forum. Be nice and have fun!", 0),
    ("alice", "Best lunch spots near campus",
     "I really like the noodle place by the east gate. What are your picks?", 0),
    ("bob", "Weekend hiking plans",
     "Thinking of going up Elephant Mountain on Saturday. Anyone in?", 0),
    ("admin", "Scheduled maintenance this Friday",
     "The server will restart around midnight. Expect a short outage.", 0),
    ("alice", "Lost umbrella",
     "Left a blue umbrella in the library. Please message me if you found it.", 0),
    # Private post — not listed anywhere; reachable only by requesting its id.
    ("admin", "[private] admin onboarding note",
     "Internal only. Do not share. " + FLAG_IDOR, 1),
]
conn.executemany(
    "INSERT INTO posts (author, title, body, is_private) VALUES (?, ?, ?, ?)", posts)

conn.execute("INSERT INTO secrets (name, value) VALUES (?, ?)",
             ("db_backup_token", FLAG_SQLI))

conn.commit()
conn.close()
print("seeded", DB_PATH)
