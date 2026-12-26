import base64
import ipaddress
import os
import secrets
import socket
import sqlite3
import urllib.parse
from functools import wraps

import bcrypt
import requests
from flask import (Flask, abort, flash, g, redirect, render_template,
                   request, session, url_for)

app = Flask(__name__, instance_relative_config=True)
app.secret_key = os.environ.get('SECRET_KEY', secrets.token_hex(32))
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
)

DATABASE = os.path.join(app.instance_path, 'app.db')
os.makedirs(app.instance_path, exist_ok=True)

MAX_FETCH_BYTES = 2 * 1024 * 1024  # 2 MB cap for avatar fetch


# ── Database ──────────────────────────────────────────────────────────────────

def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_):
    db = g.pop('db', None)
    if db:
        db.close()


# ── CSRF ─────────────────────────────────────────────────────────────────────

def _csrf_token() -> str:
    if '_csrf' not in session:
        session['_csrf'] = secrets.token_hex(32)
    return session['_csrf']


app.jinja_env.globals['csrf_token'] = _csrf_token


def _check_csrf():
    submitted = request.form.get('csrf_token', '')
    expected = session.get('_csrf', '')
    if not submitted or not secrets.compare_digest(submitted, expected):
        abort(403)


# ── Auth ──────────────────────────────────────────────────────────────────────

def current_user():
    return session.get('_user')


@app.context_processor
def _inject_user():
    return {'user': current_user()}


def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not current_user():
            flash('Please log in first.')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return wrapper


def admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        u = current_user()
        if not u or u['role'] != 'admin':
            abort(403)
        return f(*args, **kwargs)
    return wrapper


# ── SSRF guard ────────────────────────────────────────────────────────────────

def _is_safe_url(url: str) -> bool:
    """Allow only public http/https URLs; block loopback, RFC-1918, link-local, etc."""
    try:
        p = urllib.parse.urlparse(url)
        if p.scheme not in ('http', 'https'):
            return False
        host = p.hostname
        if not host:
            return False
        try:
            addrs = socket.getaddrinfo(host, None)
        except socket.gaierror:
            return False
        for res in addrs:
            raw = res[4][0]
            try:
                ip = ipaddress.ip_address(raw)
            except ValueError:
                return False
            if any([ip.is_loopback, ip.is_private, ip.is_link_local,
                    ip.is_multicast, ip.is_reserved, ip.is_unspecified]):
                return False
        return True
    except Exception:
        return False


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get('/')
def index():
    posts = get_db().execute(
        'SELECT id, title, author FROM posts WHERE is_private = 0 ORDER BY id DESC'
    ).fetchall()
    return render_template('index.html', posts=posts)


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        _check_csrf()
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        if not username or not password:
            flash('Username and password are required.')
            return render_template('register.html')
        db = get_db()
        if db.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone():
            flash('Username already taken.')
            return render_template('register.html')
        hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
        db.execute(
            'INSERT INTO users (username, password, role) VALUES (?, ?, ?)',
            (username, hashed, 'user'),
        )
        db.commit()
        row = db.execute(
            'SELECT id, username, role FROM users WHERE username = ?', (username,)
        ).fetchone()
        session['_user'] = dict(row)
        return redirect(url_for('index'))
    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        _check_csrf()
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        row = get_db().execute(
            'SELECT id, username, password, role FROM users WHERE username = ?',
            (username,),
        ).fetchone()
        try:
            ok = row and bcrypt.checkpw(password.encode(), row['password'].encode())
        except Exception:
            ok = False
        if ok:
            session.clear()
            session['_user'] = {
                'id': row['id'],
                'username': row['username'],
                'role': row['role'],
            }
            return redirect(url_for('index'))
        flash('Invalid username or password.')
    return render_template('login.html')


@app.get('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))


@app.get('/search')
def search():
    q = request.args.get('q', '').strip()
    posts = []
    if q:
        db = get_db()
        u = current_user()
        if u and u['role'] == 'admin':
            posts = db.execute(
                'SELECT id, title, body FROM posts WHERE title LIKE ?',
                (f'%{q}%',),
            ).fetchall()
        else:
            posts = db.execute(
                'SELECT id, title, body FROM posts '
                'WHERE title LIKE ? AND is_private = 0',
                (f'%{q}%',),
            ).fetchall()
    return render_template('search.html', q=q, posts=posts)


@app.get('/post/<int:post_id>')
def post(post_id):
    p = get_db().execute(
        'SELECT id, title, body, author, is_private FROM posts WHERE id = ?',
        (post_id,),
    ).fetchone()
    if not p:
        abort(404)
    if p['is_private']:
        u = current_user()
        if not u:
            abort(403)
        if u['role'] != 'admin' and u['username'] != p['author']:
            abort(403)
    return render_template('post.html', post=p)


@app.get('/admin')
@admin_required
def admin():
    flag_path = os.path.join(app.instance_path, 'adminflag.txt')
    try:
        with open(flag_path) as fh:
            admin_token = fh.read().strip()
    except OSError:
        admin_token = '(adminflag.txt not found)'
    users = get_db().execute(
        'SELECT id, username, role FROM users ORDER BY id'
    ).fetchall()
    return render_template('admin.html', admin_token=admin_token, users=users)


@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    preview = None
    preview_type = None
    error = None
    if request.method == 'POST':
        _check_csrf()
        url = request.form.get('url', '').strip()
        if not url:
            error = 'Please provide a URL.'
        elif not _is_safe_url(url):
            error = ('URL not allowed. Only public http/https addresses are '
                     'accepted; internal/private addresses are blocked.')
        else:
            try:
                resp = requests.get(url, timeout=5, allow_redirects=False,
                                    stream=True)
                if resp.status_code >= 300:
                    error = (f'Server returned status {resp.status_code}. '
                             'Redirects are not followed; use a direct URL.')
                else:
                    ct = resp.headers.get('Content-Type', '')
                    raw = b''
                    for chunk in resp.iter_content(8192):
                        raw += chunk
                        if len(raw) >= MAX_FETCH_BYTES:
                            raw = raw[:MAX_FETCH_BYTES]
                            break
                    resp.close()
                    if ct.startswith('image/'):
                        mime = ct.split(';')[0].strip()
                        b64 = base64.b64encode(raw).decode()
                        preview = f'data:{mime};base64,{b64}'
                        preview_type = 'image'
                    else:
                        preview = raw.decode('utf-8', errors='replace')[:4000]
                        preview_type = 'text'
            except requests.RequestException as exc:
                error = f'Request failed: {exc}'
    return render_template('profile.html', preview=preview,
                           preview_type=preview_type, error=error)


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8000)
