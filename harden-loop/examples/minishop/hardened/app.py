#!/usr/bin/env python3
"""MiniShop — hardened e-commerce demo app (see SPEC2_minishop.md)."""
import html
import http.client
import ipaddress
import json
import os
import re
import secrets
import socket
import sqlite3
import ssl
import subprocess
from urllib.parse import quote, urljoin, urlsplit

import bcrypt
from flask import Flask, g, request, redirect, render_template, session, abort

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "instance", "app.db")
UPLOADS_DIR = os.path.realpath(os.path.join(BASE_DIR, "uploads"))

# Checked against when the username does not exist, so timing stays similar.
DUMMY_HASH = bcrypt.hashpw(b"dummy-password", bcrypt.gensalt())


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


@app.after_request
def security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


def current_user():
    """Read the user (and role) from the DB, not from what the cookie claims."""
    user_id = session.get("user_id")
    if user_id is None:
        return None
    return get_db().execute(
        "SELECT id, username, role FROM users WHERE id=?", (user_id,)
    ).fetchone()


def check_password(password, stored):
    try:
        return bcrypt.checkpw(password.encode("utf-8"), stored.encode("utf-8"))
    except (ValueError, AttributeError):  # not a bcrypt hash, or >72 bytes
        return False


def safe_next(target):
    """Return target only if it is a path on this site, otherwise '/'."""
    if not target or not target.startswith("/") or target.startswith("//"):
        return "/"
    # Browsers treat "\" as "/" and silently drop tabs/newlines.
    if "\\" in target or any(ord(c) < 32 or ord(c) == 127 for c in target):
        return "/"
    return target


@app.route("/")
def index():
    products = get_db().execute("SELECT * FROM products").fetchall()
    return render_template("index.html", products=products)


@app.route("/register", methods=["GET", "POST"])
def register():
    error = None
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        db = get_db()
        if not username or not password:
            error = "Username and password are required"
        elif len(password.encode("utf-8")) > 72:
            error = "Password must be at most 72 bytes"
        elif db.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone():
            error = "Username already taken"
        else:
            hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")
            db.execute(
                "INSERT INTO users(username, password, role) VALUES(?,?,?)",
                (username, hashed, "user"),
            )
            db.commit()
            return redirect("/login")
    return render_template("register.html", error=error)


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    next_url = request.args.get("next") or request.form.get("next", "")
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT * FROM users WHERE username=?", (username,)
        ).fetchone()
        stored = user["password"] if user else DUMMY_HASH.decode("ascii")
        if check_password(password, stored) and user:
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            return redirect(safe_next(next_url))
        error = "Invalid username or password"
    return render_template("login.html", error=error, next=next_url)


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


@app.route("/search")
def search():
    q = request.args.get("q", "")
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    rows, error = [], None
    try:
        rows = get_db().execute(
            "SELECT id, name, price, description FROM products "
            "WHERE name LIKE ? ESCAPE '\\'",
            (f"%{escaped}%",),
        ).fetchall()
    except sqlite3.Error:
        error = "Search failed"
    return render_template("search.html", products=rows, q=q, error=error)


@app.route("/product/<int:product_id>")
def product(product_id):
    try:
        p = get_db().execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
    except OverflowError:
        abort(404)
    if not p:
        abort(404)
    return render_template("product.html", product=p)


@app.route("/order/<int:order_id>")
def order(order_id):
    user = current_user()
    if not user:
        abort(403)
    try:
        o = get_db().execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    except OverflowError:
        o = None
    if user["role"] != "admin":
        # Same answer for "missing" and "not yours", so IDs cannot be probed.
        if not o or o["buyer"] != user["username"]:
            abort(403)
    elif not o:
        abort(404)
    return render_template("order.html", order=o)


@app.route("/admin")
def admin():
    user = current_user()
    if not user or user["role"] != "admin":
        abort(403)
    users = get_db().execute("SELECT id, username, role FROM users").fetchall()
    try:
        with open(os.path.join(BASE_DIR, "instance", "adminflag.txt")) as f:
            admin_token = f.read().strip()
    except OSError:
        admin_token = None
    return render_template("admin.html", users=users, admin_token=admin_token)


# ---------- URL import (SSRF-safe) ----------

NAT64 = ipaddress.ip_network("64:ff9b::/96")
MAX_FETCH = 65536


def is_public(address):
    ip = ipaddress.ip_address(address)
    if ip.version == 6:
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip.sixtofour:
            ip = ip.sixtofour
        elif ip in NAT64:
            ip = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
    return ip.is_global and not ip.is_multicast


def fetch_public_url(url, max_redirects=3):
    """GET an http(s) URL, connecting only to vetted public addresses."""
    for _ in range(max_redirects + 1):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            raise ValueError("Only http and https URLs are allowed")
        host = parts.hostname
        if not host or parts.username is not None:
            raise ValueError("Invalid URL")
        port = parts.port or (443 if parts.scheme == "https" else 80)
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        if not infos or not all(is_public(info[4][0]) for info in infos):
            raise ValueError("That address is not allowed")
        address = infos[0][4][0]

        # Connect to the address just checked (no second DNS lookup, so no
        # rebinding), while Host / SNI / certificate still use the hostname.
        sock = socket.create_connection((address, port), timeout=5)
        try:
            if parts.scheme == "https":
                context = ssl.create_default_context()
                sock = context.wrap_socket(sock, server_hostname=host)
                conn = http.client.HTTPSConnection(host, port, timeout=5, context=context)
            else:
                conn = http.client.HTTPConnection(host, port, timeout=5)
            conn.sock = sock
            path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
            if parts.query:
                path += "?" + quote(parts.query, safe="/%:@!$&'()*+,;=-._~?")
            conn.request("GET", path, headers={"User-Agent": "MiniShop-Import"})
            resp = conn.getresponse()
            location = resp.getheader("Location")
            if resp.status in (301, 302, 303, 307, 308) and location:
                url = urljoin(url, location)  # re-validated on the next loop
                continue
            content_type = resp.getheader("Content-Type", "unknown")
            return resp.status, content_type, resp.read(MAX_FETCH)
        finally:
            sock.close()
    raise ValueError("Too many redirects")


def make_preview(status, content_type, data):
    """Summarise the response; the raw body is never echoed back."""
    lines = [
        f"HTTP status: {status}",
        f"Content type: {content_type[:100]}",
        f"Bytes read: {len(data)}",
    ]
    kind = content_type.split(";")[0].strip().lower()
    if status == 200 and kind == "application/json":
        try:
            item = json.loads(data)
            for field in ("name", "price", "description"):
                if isinstance(item, dict) and isinstance(item.get(field), (str, int, float)):
                    lines.append(f"{field}: {str(item[field])[:200]}")
        except (ValueError, RecursionError):
            lines.append("(could not parse JSON)")
    elif status == 200 and kind == "text/html":
        match = re.search(rb"<title[^>]*>([^<]{0,200})", data, re.I)
        if match:
            title = html.unescape(match.group(1).decode("utf-8", errors="replace"))
            lines.append(f"Title: {title.strip()}")
    return "\n".join(lines)


@app.route("/import", methods=["GET", "POST"])
def import_url():
    result, error, url = None, None, ""
    if request.method == "POST":
        url = request.form.get("url", "")
        try:
            result = make_preview(*fetch_public_url(url.strip()))
        except ValueError as e:
            error = str(e)
        except (OSError, http.client.HTTPException):
            error = "Could not fetch that URL"
    return render_template("import.html", result=result, error=error, url=url)


@app.route("/invoice")
def invoice():
    file_name = request.args.get("file", "")

    def fail(message, code):
        return render_template("invoice.html", error=message, file=file_name), code

    if (not file_name or "\x00" in file_name or os.path.isabs(file_name)
            or ".." in file_name.replace("\\", "/").split("/")):
        return fail("invalid file name", 400)
    path = os.path.realpath(os.path.join(UPLOADS_DIR, file_name))
    if os.path.commonpath([UPLOADS_DIR, path]) != UPLOADS_DIR or not os.path.isfile(path):
        return fail("file not found", 404)
    try:
        with open(path, "rb") as f:
            content = f.read()
    except OSError:
        return fail("file not found", 404)
    try:
        return app.response_class(content.decode("utf-8"), mimetype="text/plain")
    except UnicodeDecodeError:
        return app.response_class(content, mimetype="application/octet-stream")


# ---------- shipment tracking (no shell) ----------

HOSTNAME_RE = re.compile(
    r"(?=.{1,253}\Z)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*\.?"
)


def valid_host(host):
    try:
        ipaddress.ip_address(host)
        return "%" not in host
    except ValueError:
        return HOSTNAME_RE.fullmatch(host) is not None


@app.route("/tools/track", methods=["GET", "POST"])
def track():
    output, error, host = None, None, ""
    if request.method == "POST":
        host = request.form.get("host", "").strip()
        if not valid_host(host):
            error = "Enter a valid IP address or domain name"
        else:
            try:
                completed = subprocess.run(
                    ["ping", "-c", "1", "--", host],
                    shell=False, capture_output=True, text=True, timeout=10,
                )
                output = completed.stdout + completed.stderr
            except (OSError, subprocess.SubprocessError):
                error = "Tracking query failed"
    return render_template("track.html", output=output, error=error, host=host)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=False)
