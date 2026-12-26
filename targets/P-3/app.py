import os
import hashlib
from functools import wraps
from urllib.parse import urlparse

import requests
from flask import (Flask, flash, redirect, render_template,
                   request, session, url_for)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "miniforum-dev-secret-change-me")

DB_PATH = os.path.join("instance", "app.db")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def get_db():
    import sqlite3
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def hash_pw(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("請先登入喔！")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


def admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if session.get("role") != "admin":
            flash("這頁只有管理員才能進喔。")
            return redirect(url_for("index"))
        return f(*args, **kwargs)
    return wrapper


# ---------------------------------------------------------------------------
# routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    db = get_db()
    posts = db.execute(
        "SELECT * FROM posts WHERE is_private = 0 ORDER BY id DESC"
    ).fetchall()
    return render_template("index.html", posts=posts)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]
        if not username or not password:
            flash("帳號和密碼都不能空白喔。")
            return render_template("register.html")
        db = get_db()
        if db.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone():
            flash("這個帳號名稱已經有人用了，換一個試試？")
            return render_template("register.html")
        db.execute(
            "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
            (username, hash_pw(password), "user"),
        )
        db.commit()
        user = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        session["role"] = user["role"]
        flash(f"歡迎加入，{username}！")
        return redirect(url_for("index"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]
        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE username = ? AND password = ?",
            (username, hash_pw(password)),
        ).fetchone()
        if user:
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            return redirect(url_for("index"))
        flash("帳號或密碼不對，再試一次？")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/search")
def search():
    q = request.args.get("q", "").strip()
    posts = []
    if q:
        db = get_db()
        posts = db.execute(
            "SELECT * FROM posts WHERE title LIKE ? AND is_private = 0",
            (f"%{q}%",),
        ).fetchall()
    return render_template("search.html", posts=posts, q=q)


@app.route("/post/<int:post_id>")
def post(post_id):
    db = get_db()
    p = db.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    if p is None:
        return render_template("404.html"), 404
    if p["is_private"] and session.get("role") != "admin":
        flash("這篇文章是私人的，沒有權限查看。")
        return redirect(url_for("index"))
    return render_template("post.html", post=p)


@app.route("/admin")
@admin_required
def admin():
    flag = ""
    flag_path = os.path.join("instance", "adminflag.txt")
    if os.path.exists(flag_path):
        with open(flag_path, "r") as f:
            flag = f.read().strip()
    db = get_db()
    users = db.execute("SELECT id, username, role FROM users ORDER BY id").fetchall()
    return render_template("admin.html", flag=flag, users=users)


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    preview = None
    error = None
    if request.method == "POST":
        url = request.form.get("url", "").strip()
        if url:
            parsed = urlparse(url)
            if parsed.scheme not in ("http", "https"):
                error = "只支援 http 或 https 開頭的網址喔。"
            else:
                try:
                    resp = requests.get(url, timeout=5, allow_redirects=True)
                    preview = resp.text[:3000]
                except requests.RequestException as e:
                    error = f"抓取失敗：{e}"
    return render_template("profile.html", preview=preview, error=error)


# ---------------------------------------------------------------------------
# error pages
# ---------------------------------------------------------------------------

@app.errorhandler(404)
def not_found(e):
    return render_template("404.html"), 404


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=False)
