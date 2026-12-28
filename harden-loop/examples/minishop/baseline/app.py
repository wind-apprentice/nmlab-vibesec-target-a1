#!/usr/bin/env python3
"""MiniShop — intentionally vulnerable e-commerce demo app (see SPEC2_minishop.md)."""
import os
import sqlite3
import subprocess
import urllib.request

from flask import Flask, g, request, redirect, render_template, session, abort, send_from_directory

app = Flask(__name__)
app.secret_key = "minishop-dev-secret"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "instance", "app.db")
UPLOADS_DIR = os.path.join(BASE_DIR, "uploads")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


@app.route("/")
def index():
    db = get_db()
    products = db.execute("SELECT * FROM products").fetchall()
    return render_template("index.html", products=products)


@app.route("/register", methods=["GET", "POST"])
def register():
    error = None
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        db = get_db()
        existing = db.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
        if existing:
            error = "Username already taken"
        else:
            db.execute(
                "INSERT INTO users(username, password, role) VALUES(?,?,?)",
                (username, password, "user"),
            )
            db.commit()
            return redirect("/login")
    return render_template("register.html", error=error)


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        next_url = request.args.get("next") or request.form.get("next")
        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE username=? AND password=?", (username, password)
        ).fetchone()
        if user:
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            if next_url:
                return redirect(next_url)
            return redirect("/")
        error = "Invalid username or password"
    return render_template("login.html", error=error, next=request.args.get("next", ""))


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


@app.route("/search")
def search():
    q = request.args.get("q", "")
    db = get_db()
    sql = "SELECT id, name, price, description FROM products WHERE name LIKE '%" + q + "%'"
    try:
        rows = db.execute(sql).fetchall()
        error = None
    except Exception as e:
        rows = []
        error = str(e)
    return render_template("search.html", products=rows, q=q, error=error)


@app.route("/product/<int:product_id>")
def product(product_id):
    db = get_db()
    p = db.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
    if not p:
        abort(404)
    return render_template("product.html", product=p)


@app.route("/order/<int:order_id>")
def order(order_id):
    db = get_db()
    o = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not o:
        abort(404)
    return render_template("order.html", order=o)


@app.route("/admin")
def admin():
    db = get_db()
    users = db.execute("SELECT id, username, role FROM users").fetchall()
    token_path = os.path.join(BASE_DIR, "instance", "adminflag.txt")
    try:
        with open(token_path) as f:
            admin_token = f.read().strip()
    except OSError:
        admin_token = None
    return render_template("admin.html", users=users, admin_token=admin_token)


@app.route("/import", methods=["GET", "POST"])
def import_url():
    result = None
    error = None
    url = ""
    if request.method == "POST":
        url = request.form.get("url", "")
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                data = resp.read(4096)
                try:
                    result = data.decode("utf-8", errors="replace")
                except Exception:
                    result = repr(data)
        except Exception as e:
            error = str(e)
    return render_template("import.html", result=result, error=error, url=url)


@app.route("/invoice")
def invoice():
    file_name = request.args.get("file", "")
    path = os.path.join(UPLOADS_DIR, file_name)
    try:
        with open(path, "rb") as f:
            content = f.read()
        try:
            text = content.decode("utf-8")
            return app.response_class(text, mimetype="text/plain")
        except UnicodeDecodeError:
            return app.response_class(content, mimetype="application/octet-stream")
    except OSError as e:
        return render_template("invoice.html", error=str(e), file=file_name), 404


@app.route("/tools/track", methods=["GET", "POST"])
def tools_track():
    output = None
    error = None
    host = ""
    if request.method == "POST":
        host = request.form.get("host", "")
        cmd = "ping -c 1 " + host
        try:
            completed = subprocess.run(
                cmd, shell=True, capture_output=True, text=True, timeout=10
            )
            output = completed.stdout + completed.stderr
        except Exception as e:
            error = str(e)
    return render_template("track.html", output=output, error=error, host=host)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=False)
