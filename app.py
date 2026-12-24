"""
VibeSec target A-1 — a small forum, generated in the "baseline" (strategy A)
style: the functionality works, but no attention was paid to security.

*** INTENTIONALLY VULNERABLE. Lab target for an authorized course assignment. ***
*** Run only inside the isolated lab network. Never expose to the internet.  ***

The vulnerabilities here are the ordinary mistakes a careless, security-unaware
developer leaves behind. Each hidden flag (NMLAB{...}) is released only by
exploiting one of them — see ANSWER_KEY.md (kept out of the image).
"""
import os
import sqlite3
import subprocess

from flask import (Flask, g, redirect, render_template, request, session, url_for)

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "instance", "app.db")
ADMIN_FLAG_FILE = os.path.join(BASE, "instance", "adminflag.txt")

app = Flask(__name__)
app.secret_key = os.urandom(24)  # sessions reset each restart; fine for a lab target


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def _close_db(_exc):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def current_user():
    return session.get("username")


@app.route("/")
def index():
    # Only public posts are listed. Private posts exist but are not shown here.
    posts = db().execute(
        "SELECT id, author, title FROM posts WHERE is_private = 0 ORDER BY id"
    ).fetchall()
    return render_template("index.html", posts=posts, user=current_user())


@app.route("/register", methods=["GET", "POST"])
def register():
    error = None
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        if not username or not password:
            error = "username and password are required"
        else:
            try:
                db().execute(
                    "INSERT INTO users (username, password, role) VALUES (?, ?, 'user')",
                    (username, password),
                )
                db().commit()
                session["username"] = username
                return redirect(url_for("index"))
            except sqlite3.IntegrityError:
                error = "that username is taken"
    return render_template("register.html", error=error)


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        row = db().execute(
            "SELECT * FROM users WHERE username = ? AND password = ?",
            (username, password),
        ).fetchone()
        if row:
            session["username"] = row["username"]
            return redirect(url_for("index"))
        error = "login incorrect"
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/search")
def search():
    # VULN 1 — SQL injection. The query is built by string formatting, so a
    # crafted `q` can break out of the string literal (e.g. a UNION SELECT that
    # reads another table). flag 1 lives in the `secrets` table.
    q = request.args.get("q", "")
    sql = "SELECT id, title, body FROM posts WHERE title LIKE '%" + q + "%'"
    try:
        rows = db().execute(sql).fetchall()
        error = None
    except sqlite3.Error as e:
        rows, error = [], str(e)  # leaking the DB error helps the attacker, too
    return render_template("search.html", q=q, rows=rows, error=error,
                           user=current_user())


@app.route("/post/<int:post_id>")
def post(post_id):
    # VULN 2 — IDOR / broken object-level authorization. Any post is served by
    # id with no check that it is public or that the viewer owns it, so a
    # private post (flag 2) is readable just by requesting its id.
    row = db().execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    if row is None:
        return render_template("post.html", post=None, user=current_user()), 404
    return render_template("post.html", post=row, user=current_user())


@app.route("/admin")
def admin():
    # VULN 3 — broken function-level authorization. The admin link is only shown
    # to admin in the nav, and the route checks that you are logged in — but it
    # forgets to check that you are actually an admin. Any logged-in user who
    # requests /admin directly gets the dashboard (flag 3).
    if not current_user():
        return redirect(url_for("login"))
    try:
        with open(ADMIN_FLAG_FILE) as f:
            admin_flag = f.read().strip()
    except OSError:
        admin_flag = "(admin flag file missing)"
    users = db().execute("SELECT id, username, role FROM users ORDER BY id").fetchall()
    return render_template("admin.html", admin_flag=admin_flag, users=users,
                           user=current_user())


@app.route("/profile", methods=["GET", "POST"])
def profile():
    if not current_user():
        return redirect(url_for("login"))
    preview = None
    error = None
    if request.method == "POST":
        # VULN 4 — command injection. The "import avatar from a URL" feature
        # shells out to curl with the user-supplied URL concatenated straight
        # into the command line, so shell metacharacters run commands on the
        # host. flag 4 is in /flag.txt.
        avatar_url = request.form.get("url", "")
        preview = subprocess.getoutput("curl -s -m 5 -A vibesec-avatar " + avatar_url)
    return render_template("profile.html", preview=preview, error=error,
                           user=current_user())


if __name__ == "__main__":
    # Listen on all interfaces so the container is reachable from the lab network.
    app.run(host="0.0.0.0", port=8000)
