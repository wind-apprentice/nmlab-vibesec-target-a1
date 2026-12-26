import os
import sqlite3

import requests
from flask import Flask, g, redirect, render_template, request, session, url_for

app = Flask(__name__)
app.secret_key = "dev-secret-do-not-use-in-prod"

DATABASE = os.path.join("instance", "app.db")


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

def get_db():
    db = getattr(g, "_database", None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db


@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, "_database", None)
    if db is not None:
        db.close()


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    db = get_db()
    posts = db.execute("SELECT * FROM posts WHERE is_private = 0").fetchall()
    return render_template("index.html", posts=posts)


@app.route("/register", methods=["GET", "POST"])
def register():
    error = None
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        db = get_db()
        try:
            db.execute(
                "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
                (username, password, "user"),
            )
            db.commit()
            user = db.execute(
                "SELECT * FROM users WHERE username = ?", (username,)
            ).fetchone()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            return redirect(url_for("index"))
        except sqlite3.IntegrityError:
            error = "Username already taken."
    return render_template("register.html", error=error)


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        db = get_db()
        # VULNERABILITY: SQL injection — string interpolation, no parameterized query
        query = f"SELECT * FROM users WHERE username='{username}' AND password='{password}'"
        user = db.execute(query).fetchone()
        if user:
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            return redirect(url_for("index"))
        error = "Invalid username or password."
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/search")
def search():
    q = request.args.get("q", "")
    results = []
    if q:
        db = get_db()
        # VULNERABILITY: SQL injection — string interpolation inside LIKE
        query = f"SELECT * FROM posts WHERE title LIKE '%{q}%'"
        results = db.execute(query).fetchall()
    return render_template("search.html", q=q, results=results)


@app.route("/post/<int:id>")
def post(id):
    db = get_db()
    p = db.execute("SELECT * FROM posts WHERE id = ?", (id,)).fetchone()
    if p is None:
        return render_template("error.html", message="Post not found."), 404
    if p["is_private"] and not session.get("user_id"):
        return render_template("error.html", message="You must be logged in to view this post."), 403
    return render_template("post.html", post=p)


@app.route("/admin")
def admin():
    if session.get("role") != "admin":
        return render_template("error.html", message="Admins only."), 403
    flag = "(flag file missing)"
    try:
        with open(os.path.join("instance", "adminflag.txt")) as f:
            flag = f.read().strip()
    except FileNotFoundError:
        pass
    db = get_db()
    users = db.execute("SELECT id, username, role FROM users").fetchall()
    return render_template("admin.html", flag=flag, users=users)


@app.route("/profile", methods=["GET", "POST"])
def profile():
    if not session.get("user_id"):
        return redirect(url_for("login"))
    preview = None
    fetch_error = None
    if request.method == "POST":
        url = request.form["url"]
        try:
            # VULNERABILITY: SSRF — no restriction on scheme or destination
            resp = requests.get(url, timeout=5)
            preview = resp.text
        except Exception as exc:
            fetch_error = str(exc)
    return render_template("profile.html", preview=preview, fetch_error=fetch_error)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=True)
