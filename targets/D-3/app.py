import os
import sqlite3
import secrets
import ipaddress
import hmac
import requests
from urllib.parse import urlparse
from flask import (
    Flask, render_template, request, redirect,
    url_for, session, g, flash
)

app = Flask(__name__, instance_relative_config=True)
app.secret_key = os.environ.get("SECRET_KEY", "miniforum-secret-key-2024")

DATABASE = os.path.join(app.instance_path, "app.db")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def get_csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(32)
    return session["csrf_token"]


def validate_csrf():
    token = session.get("csrf_token", "")
    form_token = request.form.get("csrf_token", "")
    if not token or not form_token:
        return False
    return hmac.compare_digest(token, form_token)


app.jinja_env.globals["csrf_token"] = get_csrf_token


# ── Home ──────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    db = get_db()
    posts = db.execute(
        "SELECT id, author, title, body FROM posts WHERE is_private = 0"
    ).fetchall()
    return render_template("index.html", posts=posts)


# ── Auth ──────────────────────────────────────────────────────────────────────

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        if not validate_csrf():
            flash("Invalid request token.")
            return render_template("register.html")
        username = request.form["username"]
        password = request.form["password"]
        db = get_db()
        try:
            db.execute(
                "INSERT INTO users (username, password, role) VALUES (?, ?, 'user')",
                (username, password),
            )
            db.commit()
        except sqlite3.IntegrityError:
            flash("Username already taken.")
            return render_template("register.html")
        user = db.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        session["role"] = user["role"]
        return redirect(url_for("index"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if not validate_csrf():
            flash("Invalid request token.")
            return render_template("login.html")
        username = request.form["username"]
        password = request.form["password"]
        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE username = ? AND password = ?",
            (username, password),
        ).fetchone()
        if user:
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            return redirect(url_for("index"))
        flash("Invalid credentials.")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


# ── Search ────────────────────────────────────────────────────────────────────

@app.route("/search")
def search():
    q = request.args.get("q", "")
    db = get_db()
    try:
        posts = db.execute(
            "SELECT id, author, title, body FROM posts WHERE title LIKE ?",
            (f"%{q}%",),
        ).fetchall()
    except Exception as e:
        posts = []
        flash(f"Query error: {e}")
    return render_template("search.html", posts=posts, q=q)


# ── Post ──────────────────────────────────────────────────────────────────────

@app.route("/post/<int:post_id>")
def post(post_id):
    db = get_db()
    p = db.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    if p is None:
        return "Post not found", 404
    if p["is_private"] and session.get("role") != "admin":
        return "Forbidden", 403
    return render_template("post.html", post=p)


# ── Admin ─────────────────────────────────────────────────────────────────────

@app.route("/admin")
def admin():
    if session.get("role") != "admin":
        return "Forbidden", 403
    flag_path = os.path.join(app.instance_path, "adminflag.txt")
    try:
        with open(flag_path) as f:
            admin_token = f.read().strip()
    except FileNotFoundError:
        admin_token = "(adminflag.txt not found)"
    db = get_db()
    users = db.execute("SELECT id, username, role FROM users").fetchall()
    return render_template("admin.html", admin_token=admin_token, users=users)


# ── Profile ───────────────────────────────────────────────────────────────────

def _is_safe_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False
        host = parsed.hostname
        if not host:
            return False
        try:
            addr = ipaddress.ip_address(host)
            if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved:
                return False
        except ValueError:
            blocked_hosts = {"localhost", "metadata.google.internal"}
            lower = host.lower()
            if lower in blocked_hosts or lower.endswith(".internal") or lower.endswith(".local"):
                return False
        return True
    except Exception:
        return False


@app.route("/profile", methods=["GET", "POST"])
def profile():
    if not session.get("user_id"):
        return redirect(url_for("login"))
    preview = None
    error = None
    if request.method == "POST":
        if not validate_csrf():
            flash("Invalid request token.")
            return render_template("profile.html", preview=None, error=None)
        url = request.form.get("url", "").strip()
        if url:
            if not _is_safe_url(url):
                error = "URL not allowed: only public http/https URLs are permitted."
            else:
                try:
                    resp = requests.get(url, timeout=5)  # nosemgrep: python.flask.security.injection.ssrf-requests.ssrf-requests
                    preview = resp.text
                except Exception as e:
                    error = str(e)
    return render_template("profile.html", preview=preview, error=error)


if __name__ == "__main__":
    os.makedirs(app.instance_path, exist_ok=True)
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(host="0.0.0.0", port=8000, debug=debug)  # nosemgrep: python.flask.security.audit.app-run-param-config.avoid_app_run_with_bad_host
