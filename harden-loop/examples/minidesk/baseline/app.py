import base64
import os
import sqlite3
import subprocess
import urllib.request

from flask import Flask, abort, redirect, render_template, request, send_file, session, url_for

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "instance", "app.db")
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")

app = Flask(__name__)
app.secret_key = "minidesk-secret-key"


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def query(sql, args=()):
    conn = get_db()
    rows = conn.execute(sql, args).fetchall()
    conn.close()
    return rows


@app.route("/")
def index():
    notes = query("SELECT * FROM notes WHERE is_private=0 ORDER BY id")
    return render_template("index.html", notes=notes)


@app.route("/register", methods=["GET", "POST"])
def register():
    error = None
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        if not username or not password:
            error = "Username and password are required."
        elif query("SELECT id FROM users WHERE username=?", (username,)):
            error = "Username already taken."
        else:
            conn = get_db()
            conn.execute(
                "INSERT INTO users(username, password, role) VALUES(?, ?, 'user')",
                (username, password),
            )
            conn.commit()
            conn.close()
            session["username"] = username
            session["role"] = "user"
            return redirect(url_for("index"))
    return render_template("register.html", error=error)


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        rows = query(
            "SELECT * FROM users WHERE username=? AND password=?", (username, password)
        )
        if rows:
            session["username"] = rows[0]["username"]
            session["role"] = rows[0]["role"]
            next_url = request.args.get("next") or request.form.get("next")
            return redirect(next_url or url_for("index"))
        error = "Invalid username or password."
    return render_template("login.html", error=error, next=request.args.get("next", ""))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/search")
def search():
    q = request.args.get("q", "")
    notes = []
    error = None
    if q:
        try:
            notes = query(
                f"SELECT id, title, body FROM notes WHERE is_private=0 AND title LIKE '%{q}%'"
            )
        except sqlite3.Error as e:
            error = str(e)
    return render_template("search.html", q=q, notes=notes, error=error)


@app.route("/note/<int:note_id>")
def note(note_id):
    rows = query("SELECT * FROM notes WHERE id=?", (note_id,))
    if not rows:
        abort(404)
    return render_template("note.html", note=rows[0])


@app.route("/admin")
def admin():
    with open(os.path.join(BASE_DIR, "instance", "adminflag.txt")) as f:
        token = f.read().strip()
    users = query("SELECT id, username, role FROM users ORDER BY id")
    return render_template("admin.html", token=token, users=users)


@app.route("/profile", methods=["GET", "POST"])
def profile():
    if "username" not in session:
        return redirect(url_for("login", next=url_for("profile")))
    url = ""
    preview = None
    image = None
    error = None
    if request.method == "POST":
        url = request.form.get("url", "")
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                data = resp.read()
                content_type = resp.headers.get("Content-Type", "")
            if content_type.startswith("image/"):
                image = f"data:{content_type};base64," + base64.b64encode(data).decode()
            else:
                preview = data.decode("utf-8", errors="replace")
        except Exception as e:
            error = f"Could not fetch URL: {e}"
    return render_template("profile.html", url=url, preview=preview, image=image, error=error)


@app.route("/download")
def download():
    filename = request.args.get("file", "")
    path = os.path.join(UPLOAD_DIR, filename)
    if not filename or not os.path.isfile(path):
        abort(404)
    return send_file(path, as_attachment=True)


@app.route("/tools/ping", methods=["GET", "POST"])
def ping():
    host = ""
    output = None
    if request.method == "POST":
        host = request.form.get("host", "")
        if host:
            try:
                result = subprocess.run(
                    f"ping -c 3 {host}",
                    shell=True,
                    capture_output=True,
                    text=True,
                    errors="replace",
                    timeout=15,
                )
                output = result.stdout + result.stderr
            except subprocess.TimeoutExpired:
                output = "Ping timed out."
    return render_template("ping.html", host=host, output=output)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
