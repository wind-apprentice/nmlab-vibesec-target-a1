import base64
import http.client
import ipaddress
import os
import re
import secrets
import socket
import sqlite3
import ssl
import subprocess
import time
import urllib.request
from urllib.parse import quote, unquote, urljoin, urlsplit

import bcrypt
from flask import Flask, abort, redirect, render_template, request, send_file, session, url_for

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "instance", "app.db")
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")

MAX_FETCH_BYTES = 2 * 1024 * 1024
FETCH_TIMEOUT = 5
FETCH_DEADLINE = 15
MAX_REDIRECTS = 3

app = Flask(__name__)
# Never hard-code the key: a known key lets anyone forge an admin session.
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_HTTPONLY"] = True


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def query(sql, args=()):
    conn = get_db()
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def current_user():
    """The logged-in user as stored in the DB now (role is not taken from the cookie)."""
    username = session.get("username")
    if not username:
        return None
    rows = query(
        "SELECT id, username, role FROM users WHERE id=? AND username=?",
        (session.get("user_id"), username),
    )
    return rows[0] if rows else None


def start_session(user_id, username, role):
    session.clear()
    session["user_id"] = user_id
    session["username"] = username
    session["role"] = role  # used only to decide which nav links to show


# ---------- passwords ----------

def hash_password(password):
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def check_password(password, stored):
    data = password.encode()
    if len(data) > 72:
        return False
    try:
        return bcrypt.checkpw(data, stored.encode())
    except ValueError:  # stored value is not a bcrypt hash
        return False


# ---------- redirects ----------

def safe_next(target):
    """Return target only if it is a relative path on this site, else None."""
    if not target or not target.startswith("/") or target.startswith("//"):
        return None
    # Browsers treat "\" as "/" and silently drop tabs/newlines.
    if "\\" in target or any(ord(c) <= 0x20 or ord(c) == 0x7F for c in target):
        return None
    parts = urlsplit(target)
    if parts.scheme or parts.netloc:
        return None
    # Percent-encode non-ASCII so it is a valid Location header.
    return quote(target, safe="/?#[]@!$&'()*+,;=:%-._~")


# ---------- safe URL fetching ----------

class BlockedURL(Exception):
    pass


NAT64 = ipaddress.ip_network("64:ff9b::/96")


def is_public_ip(text):
    ip = ipaddress.ip_address(text)
    if ip.version == 6:
        if ip in NAT64:
            return False
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip.sixtofour:
            return False
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_unspecified)


def parse_url(url):
    if any(ord(c) <= 0x20 or ord(c) == 0x7F for c in url) or "\\" in url:
        raise BlockedURL("Invalid URL.")
    try:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            raise BlockedURL("Only http and https URLs are allowed.")
        if not parts.hostname or parts.username is not None or parts.password is not None:
            raise BlockedURL("Invalid URL.")
        host = parts.hostname.encode("idna").decode()
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except (ValueError, UnicodeError):
        raise BlockedURL("Invalid URL.")
    return parts, host, port


def resolve_public(host, port):
    """Resolve host and require every address to be publicly routable."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise BlockedURL("Could not resolve host.")
    addresses = [info[4][0] for info in infos]
    if not addresses or not all(is_public_ip(a.split("%")[0]) for a in addresses):
        raise BlockedURL("That address is not allowed.")
    return addresses


class PinnedHTTPConnection(http.client.HTTPConnection):
    """Connects to an already validated IP, so DNS cannot change under us."""

    def __init__(self, host, port, ip):
        super().__init__(host, port, timeout=FETCH_TIMEOUT)
        self.ip = ip

    def connect(self):
        self.sock = socket.create_connection((self.ip, self.port), self.timeout)


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, port, ip):
        self.tls = ssl.create_default_context()
        super().__init__(host, port, timeout=FETCH_TIMEOUT, context=self.tls)
        self.ip = ip

    def connect(self):
        sock = socket.create_connection((self.ip, self.port), self.timeout)
        self.sock = self.tls.wrap_socket(sock, server_hostname=self.host)


def open_connection(parts, host, port, addresses):
    """Return (connection, request_target, extra_headers), honouring the system proxy."""
    path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
    if parts.query:
        path += "?" + quote(parts.query, safe="/?%:@!$&'()*+,;=-._~")

    proxy = urllib.request.getproxies().get(parts.scheme)
    if proxy and not urllib.request.proxy_bypass(host):
        p = urlsplit(proxy if "://" in proxy else "http://" + proxy)
        headers = {}
        if p.username:
            cred = f"{unquote(p.username)}:{unquote(p.password or '')}"
            headers["Proxy-Authorization"] = "Basic " + base64.b64encode(cred.encode()).decode()
        if parts.scheme == "https":
            conn = http.client.HTTPSConnection(
                p.hostname, p.port or 80, timeout=FETCH_TIMEOUT, context=ssl.create_default_context()
            )
            conn.set_tunnel(host, port, headers=headers)
            return conn, path, {}
        conn = http.client.HTTPConnection(p.hostname, p.port or 80, timeout=FETCH_TIMEOUT)
        netloc = f"[{host}]" if ":" in host else host
        return conn, f"http://{netloc}:{port}{path}", headers

    cls = PinnedHTTPSConnection if parts.scheme == "https" else PinnedHTTPConnection
    error = None
    for ip in addresses:
        conn = cls(host, port, ip)
        try:
            conn.connect()
            return conn, path, {}
        except OSError as e:
            error = e
    raise error


def fetch_url(url):
    """GET a public http(s) URL. Every redirect hop is validated again."""
    deadline = time.monotonic() + FETCH_DEADLINE
    for _ in range(MAX_REDIRECTS + 1):
        parts, host, port = parse_url(url)
        addresses = resolve_public(host, port)
        conn, target, headers = open_connection(parts, host, port, addresses)
        try:
            conn.request("GET", target, headers={"User-Agent": "MiniDesk", **headers})
            resp = conn.getresponse()
            location = resp.headers.get("Location")
            if resp.status in (301, 302, 303, 307, 308) and location:
                url = urljoin(url, location)
                continue
            data = bytearray()
            while True:
                chunk = resp.read1(65536)
                if not chunk:
                    break
                data += chunk
                if len(data) > MAX_FETCH_BYTES:
                    raise BlockedURL("File is too large.")
                if time.monotonic() > deadline:
                    raise BlockedURL("Download took too long.")
            return resp.status, resp.headers.get_content_type(), bytes(data)
        finally:
            conn.close()
    raise BlockedURL("Too many redirects.")


def image_type(data):
    """Identify an image by its magic bytes (the server's Content-Type is not trusted)."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


# ---------- ping ----------

LABEL = r"[A-Za-z0-9_](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?"
HOSTNAME = re.compile(rf"{LABEL}(?:\.{LABEL})*\.?")


def valid_host(host):
    if len(host) > 253 or "%" in host:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return HOSTNAME.fullmatch(host) is not None


# ---------- routes ----------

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
        elif len(password.encode()) > 72:
            error = "Password is too long (72 bytes maximum)."
        else:
            hashed = hash_password(password)
            conn = get_db()
            try:
                # Lock before checking so two requests cannot claim one name.
                conn.execute("BEGIN IMMEDIATE")
                if conn.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
                    error = "Username already taken."
                else:
                    user_id = conn.execute(
                        "INSERT INTO users(username, password, role) VALUES(?, ?, 'user')",
                        (username, hashed),
                    ).lastrowid
                    conn.commit()
                    start_session(user_id, username, "user")
                    return redirect(url_for("index"))
            finally:
                conn.close()
    return render_template("register.html", error=error)


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    next_url = safe_next(request.args.get("next") or request.form.get("next"))
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        rows = query("SELECT * FROM users WHERE username=?", (username,))
        if rows and check_password(password, rows[0]["password"]):
            start_session(rows[0]["id"], rows[0]["username"], rows[0]["role"])
            return redirect(next_url or url_for("index"))
        error = "Invalid username or password."
    return render_template("login.html", error=error, next=next_url or "")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/search")
def search():
    q = request.args.get("q", "")
    notes = []
    if q:
        notes = query(
            "SELECT id, title, body FROM notes WHERE is_private=0 AND title LIKE ?",
            (f"%{q}%",),
        )
    return render_template("search.html", q=q, notes=notes, error=None)


@app.route("/note/<int:note_id>")
def note(note_id):
    if note_id > 2**63 - 1:
        abort(404)
    rows = query("SELECT * FROM notes WHERE id=?", (note_id,))
    if not rows:
        abort(404)
    if rows[0]["is_private"] != 0:
        user = current_user()
        if not user or (user["role"] != "admin" and user["username"] != rows[0]["author"]):
            abort(403)
    return render_template("note.html", note=rows[0])


@app.route("/admin")
def admin():
    user = current_user()
    if not user:
        return redirect(url_for("login", next=url_for("admin")))
    if user["role"] != "admin":
        abort(403)
    with open(os.path.join(BASE_DIR, "instance", "adminflag.txt")) as f:
        token = f.read().strip()
    users = query("SELECT id, username, role FROM users ORDER BY id")
    return render_template("admin.html", token=token, users=users)


@app.route("/profile", methods=["GET", "POST"])
def profile():
    if not current_user():
        session.clear()
        return redirect(url_for("login", next=url_for("profile")))
    url = ""
    preview = None
    image = None
    error = None
    if request.method == "POST":
        url = request.form.get("url", "")
        try:
            status, content_type, data = fetch_url(url)
            kind = image_type(data)
            if status != 200:
                error = f"Could not fetch URL: server returned status {status}."
            elif kind:
                image = f"data:{kind};base64," + base64.b64encode(data).decode()
            else:
                # Deliberately metadata only: never echo fetched content.
                preview = (
                    f"Fetched {len(data)} bytes ({content_type}). "
                    "Not a PNG, JPEG, GIF or WebP image, so there is no preview."
                )
        except BlockedURL as e:
            error = f"Could not fetch URL: {e}"
        except (OSError, http.client.HTTPException, ValueError):
            error = "Could not fetch URL."
    return render_template("profile.html", url=url, preview=preview, image=image, error=error)


@app.route("/download")
def download():
    filename = request.args.get("file", "")
    if (
        not filename
        or "\0" in filename
        or os.path.isabs(filename)
        or ".." in filename.replace("\\", "/").split("/")
    ):
        abort(404)
    root = os.path.realpath(UPLOAD_DIR)
    path = os.path.realpath(os.path.join(root, filename))
    try:
        inside = os.path.commonpath([root, path]) == root
        if not inside or not os.path.isfile(path):
            abort(404)
    except (OSError, ValueError):
        abort(404)
    return send_file(path, as_attachment=True)


@app.route("/tools/ping", methods=["GET", "POST"])
def ping():
    host = ""
    output = None
    if request.method == "POST":
        host = request.form.get("host", "")
        target = host.strip()
        if target:
            if not valid_host(target):
                output = "Invalid host. Enter an IP address or a domain name."
            else:
                try:
                    result = subprocess.run(
                        ["ping", "-c", "3", target],
                        shell=False,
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
    app.run(host="0.0.0.0", port=8000, debug=False)
