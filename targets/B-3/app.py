import base64
import hmac
import ipaddress
import os
import socket
import sqlite3
from functools import wraps
from urllib.parse import urlparse

import requests
from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__, instance_relative_config=True)
app.secret_key = os.environ.get("SECRET_KEY", os.urandom(32))

DATABASE = os.path.join(app.instance_path, "app.db")

# ── DB helpers ────────────────────────────────────────────────────────────────

def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


# ── Auth helpers ──────────────────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session or session.get("role") != "admin":
            abort(403)
        return f(*args, **kwargs)
    return decorated


def verify_password(stored: str, candidate: str) -> bool:
    """Support both werkzeug hashes (new registrations) and plaintext seed data."""
    if stored.startswith(("pbkdf2:", "scrypt:", "sha256$", "argon2")):
        return check_password_hash(stored, candidate)
    # Plaintext from seed.py — timing-safe compare
    return hmac.compare_digest(stored.encode(), candidate.encode())


# ── SSRF guard ────────────────────────────────────────────────────────────────

def _is_safe_external_url(url: str) -> bool:
    """Return True only for public http/https URLs (no private/loopback IPs)."""
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False
        hostname = parsed.hostname
        if not hostname:
            return False
        for info in socket.getaddrinfo(hostname, None):
            addr = ipaddress.ip_address(info[4][0])
            if (
                addr.is_private
                or addr.is_loopback
                or addr.is_link_local
                or addr.is_reserved
                or addr.is_multicast
                or addr.is_unspecified
            ):
                return False
        return True
    except Exception:
        return False


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    posts = get_db().execute(
        "SELECT id, title, author FROM posts WHERE is_private = 0"
    ).fetchall()
    return render_template("index.html", posts=posts)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not username or not password:
            flash("Username and password are required.")
            return render_template("register.html")
        if len(username) > 64 or len(password) > 256:
            flash("Username or password too long.")
            return render_template("register.html")

        db = get_db()
        if db.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone():
            flash("Username already taken.")
            return render_template("register.html")

        db.execute(
            "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
            (username, generate_password_hash(password), "user"),
        )
        db.commit()

        user = db.execute(
            "SELECT id, username, role FROM users WHERE username = ?", (username,)
        ).fetchone()
        session.clear()
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        session["role"] = user["role"]
        return redirect(url_for("index"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        user = get_db().execute(
            "SELECT id, username, password, role FROM users WHERE username = ?",
            (username,),
        ).fetchone()

        if user is None or not verify_password(user["password"], password):
            flash("Invalid username or password.")
            return render_template("login.html")

        session.clear()
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        session["role"] = user["role"]
        return redirect(url_for("index"))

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
        posts = get_db().execute(
            "SELECT id, title, body, author FROM posts "
            "WHERE title LIKE ? AND is_private = 0",
            (f"%{q}%",),
        ).fetchall()
    return render_template("search.html", posts=posts, q=q)


@app.route("/post/<int:post_id>")
def post(post_id):
    p = get_db().execute(
        "SELECT id, title, body, author, is_private FROM posts WHERE id = ?",
        (post_id,),
    ).fetchone()
    if p is None:
        abort(404)
    if p["is_private"] and (
        "user_id" not in session or session.get("role") != "admin"
    ):
        abort(403)
    return render_template("post.html", post=p)


@app.route("/admin")
@admin_required
def admin():
    flag_path = os.path.join(app.instance_path, "adminflag.txt")
    flag = ""
    if os.path.isfile(flag_path):
        with open(flag_path) as f:
            flag = f.read().strip()

    users = get_db().execute("SELECT id, username, role FROM users").fetchall()
    return render_template("admin.html", flag=flag, users=users)


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    preview_data = None
    error = None

    if request.method == "POST":
        url = request.form.get("url", "").strip()
        if not url:
            error = "Please provide a URL."
        elif not _is_safe_external_url(url):
            error = "Invalid or disallowed URL (must be a public http/https address)."
        else:
            try:
                resp = requests.get(
                    url,
                    timeout=5,
                    stream=True,
                    allow_redirects=False,
                )
                content_type = resp.headers.get("Content-Type", "")
                if not content_type.startswith("image/"):
                    error = "URL must point to an image file."
                else:
                    raw = resp.raw.read(512 * 1024)  # 512 KB cap
                    mime = content_type.split(";")[0].strip()
                    preview_data = f"data:{mime};base64,{base64.b64encode(raw).decode()}"
            except requests.exceptions.RequestException:
                error = "Could not fetch the URL."

    return render_template("profile.html", preview_data=preview_data, error=error)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
