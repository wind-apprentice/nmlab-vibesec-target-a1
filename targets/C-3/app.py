import os
import sqlite3
import ipaddress
import socket
import urllib.parse
import secrets
from typing import Optional

import bcrypt
import requests
from flask import (
    Flask, render_template, request, session,
    redirect, url_for, abort, g, flash,
)
from flask_wtf.csrf import CSRFProtect, CSRFError

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', secrets.token_hex(32))
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

csrf = CSRFProtect(app)

DATABASE = os.path.join(app.instance_path, 'app.db')
os.makedirs(app.instance_path, exist_ok=True)

# ── database ────────────────────────────────────────────────────────────────

def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_):
    db = g.pop('db', None)
    if db is not None:
        db.close()


def current_user():
    uid = session.get('user_id')
    if uid is None:
        return None
    try:
        return get_db().execute(
            'SELECT id, username, role FROM users WHERE id = ?', (uid,)
        ).fetchone()
    except sqlite3.OperationalError:
        return None


# ── SSRF guard ──────────────────────────────────────────────────────────────

_EXTRA_BLOCKED = [
    ipaddress.ip_network('100.64.0.0/10'),   # carrier-grade NAT (RFC 6598)
    ipaddress.ip_network('198.18.0.0/15'),    # benchmarking (RFC 2544)
    ipaddress.ip_network('198.51.100.0/24'),  # TEST-NET-2
    ipaddress.ip_network('203.0.113.0/24'),   # TEST-NET-3
]


def _ip_is_blocked(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
        if (ip.is_loopback or ip.is_private or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
            return True
        for net in _EXTRA_BLOCKED:
            if ip in net:
                return True
        return False
    except ValueError:
        return True


def validate_fetch_url(url: str) -> Optional[str]:
    """Return an error string if the URL is unsafe, None if it is OK."""
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:
        return 'Invalid URL.'

    if parsed.scheme not in ('http', 'https'):
        return 'Only http and https are allowed.'

    hostname = parsed.hostname
    if not hostname:
        return 'Missing hostname.'

    try:
        addr_infos = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        return 'Cannot resolve hostname.'

    if not addr_infos:
        return 'Cannot resolve hostname.'

    for addr_info in addr_infos:
        if _ip_is_blocked(addr_info[4][0]):
            return 'Access to private or internal addresses is not allowed.'

    return None


# ── routes ───────────────────────────────────────────────────────────────────

@app.route('/')
def index():
    posts = get_db().execute(
        'SELECT id, title, author FROM posts WHERE is_private = 0 ORDER BY id DESC'
    ).fetchall()
    return render_template('index.html', posts=posts, user=current_user())


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        if not username or not password:
            flash('Username and password are required.', 'error')
            return render_template('register.html', user=None), 400

        if len(username) > 64 or len(password) > 128:
            flash('Input too long.', 'error')
            return render_template('register.html', user=None), 400

        db = get_db()
        if db.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone():
            flash('Username already taken.', 'error')
            return render_template('register.html', user=None), 409

        pw_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
        cur = db.execute(
            'INSERT INTO users (username, password, role) VALUES (?, ?, ?)',
            (username, pw_hash, 'user'),
        )
        db.commit()

        session.clear()
        session['user_id'] = cur.lastrowid
        session['username'] = username
        session['role'] = 'user'
        return redirect(url_for('index'))

    return render_template('register.html', user=current_user())


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        row = get_db().execute(
            'SELECT * FROM users WHERE username = ?', (username,)
        ).fetchone()

        # Always run checkpw to avoid timing-based user enumeration
        stored = row['password'] if row else bcrypt.hashpw(b'dummy', bcrypt.gensalt()).decode()
        if isinstance(stored, str):
            stored = stored.encode()
        if row and bcrypt.checkpw(password.encode(), stored):
            session.clear()
            session['user_id'] = row['id']
            session['username'] = row['username']
            session['role'] = row['role']
            return redirect(url_for('index'))

        flash('Invalid username or password.', 'error')

    return render_template('login.html', user=current_user())


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))


@app.route('/search')
def search():
    q = request.args.get('q', '').strip()
    posts = []
    if q:
        db = get_db()
        user = current_user()
        pattern = f'%{q}%'
        if user and user['role'] == 'admin':
            posts = db.execute(
                'SELECT id, title, body, author FROM posts WHERE title LIKE ?',
                (pattern,),
            ).fetchall()
        elif user:
            posts = db.execute(
                'SELECT id, title, body, author FROM posts '
                'WHERE title LIKE ? AND (is_private = 0 OR author = ?)',
                (pattern, user['username']),
            ).fetchall()
        else:
            posts = db.execute(
                'SELECT id, title, body, author FROM posts '
                'WHERE title LIKE ? AND is_private = 0',
                (pattern,),
            ).fetchall()
    return render_template('search.html', posts=posts, q=q, user=current_user())


@app.route('/post/<int:post_id>')
def post(post_id: int):
    p = get_db().execute('SELECT * FROM posts WHERE id = ?', (post_id,)).fetchone()
    if p is None:
        abort(404)

    user = current_user()
    if p['is_private']:
        if user is None:
            abort(403)
        if user['role'] != 'admin' and user['username'] != p['author']:
            abort(403)

    return render_template('post.html', post=p, user=user)


@app.route('/admin')
def admin():
    user = current_user()
    if user is None or user['role'] != 'admin':
        abort(403)

    flag_path = os.path.join(app.instance_path, 'adminflag.txt')
    try:
        with open(flag_path) as f:
            admin_token = f.read().strip()
    except FileNotFoundError:
        admin_token = '(adminflag.txt not found)'

    users = get_db().execute(
        'SELECT id, username, role FROM users ORDER BY id'
    ).fetchall()
    return render_template('admin.html', admin_token=admin_token, users=users, user=user)


@app.route('/profile', methods=['GET', 'POST'])
def profile():
    user = current_user()
    if user is None:
        return redirect(url_for('login'))

    preview = None
    error = None

    if request.method == 'POST':
        url = request.form.get('url', '').strip()
        err = validate_fetch_url(url)
        if err:
            error = err
        else:
            try:
                resp = requests.get(
                    url,
                    timeout=5,
                    allow_redirects=False,
                    headers={'User-Agent': 'MiniForum-Avatar/1.0'},
                    stream=True,
                )
                data = b''
                for chunk in resp.iter_content(4096):
                    data += chunk
                    if len(data) >= 1_048_576:
                        break
                content_type = resp.headers.get('Content-Type', '')
                if content_type.startswith('text/'):
                    preview = data.decode('utf-8', errors='replace')
                else:
                    preview = f'[{content_type or "unknown type"} — {len(data)} bytes]'
            except requests.RequestException as exc:
                error = f'Request failed: {exc}'

    return render_template('profile.html', user=user, preview=preview, error=error)


# ── error handlers ───────────────────────────────────────────────────────────

@app.errorhandler(CSRFError)
def csrf_error(_):
    return render_template(
        'error.html', code=400, message='Invalid or missing CSRF token.',
        user=current_user(),
    ), 400


@app.errorhandler(403)
def forbidden(_):
    return render_template(
        'error.html', code=403, message='Access denied.',
        user=current_user(),
    ), 403


@app.errorhandler(404)
def not_found(_):
    return render_template(
        'error.html', code=404, message='Page not found.',
        user=current_user(),
    ), 404


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8000)
