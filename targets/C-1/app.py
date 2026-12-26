import base64
import ipaddress
import os
import socket
import sqlite3

import bcrypt
import requests
from flask import (Flask, abort, flash, g, redirect,
                   render_template, request, session, url_for)
from flask_wtf import CSRFProtect

app = Flask(__name__, instance_relative_config=True)

os.makedirs(app.instance_path, exist_ok=True)

_key_file = os.path.join(app.instance_path, '.secret_key')
if os.path.exists(_key_file):
    with open(_key_file, 'rb') as _fk:
        app.config['SECRET_KEY'] = _fk.read()
else:
    _key = os.urandom(32)
    with open(_key_file, 'wb') as _fk:
        _fk.write(_key)
    app.config['SECRET_KEY'] = _key

app.config['DATABASE'] = os.path.join(app.instance_path, 'app.db')
app.config['WTF_CSRF_ENABLED'] = True
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

csrf = CSRFProtect(app)

# ── Database ──────────────────────────────────────────────────────────────────

def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(
            app.config['DATABASE'],
            detect_types=sqlite3.PARSE_DECLTYPES,
        )
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(e=None):
    db = g.pop('db', None)
    if db is not None:
        db.close()


# ── Auth helpers ──────────────────────────────────────────────────────────────

def current_user():
    uid = session.get('user_id')
    if uid is None:
        return None
    return get_db().execute('SELECT * FROM users WHERE id = ?', (uid,)).fetchone()


# ── SSRF guard ────────────────────────────────────────────────────────────────

_BLOCKED_NETS = [
    ipaddress.ip_network('10.0.0.0/8'),
    ipaddress.ip_network('172.16.0.0/12'),
    ipaddress.ip_network('192.168.0.0/16'),
    ipaddress.ip_network('127.0.0.0/8'),
    ipaddress.ip_network('169.254.0.0/16'),
    ipaddress.ip_network('0.0.0.0/8'),
    ipaddress.ip_network('::1/128'),
    ipaddress.ip_network('fc00::/7'),
    ipaddress.ip_network('fe80::/10'),
    ipaddress.ip_network('100.64.0.0/10'),  # shared address space
]


def _ip_is_blocked(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
        if (addr.is_loopback or addr.is_private or addr.is_reserved
                or addr.is_link_local or addr.is_multicast or addr.is_unspecified):
            return True
        return any(addr in net for net in _BLOCKED_NETS)
    except ValueError:
        return True


def is_safe_fetch_url(url: str) -> bool:
    try:
        from urllib.parse import urlparse
        parsed = urlparse(url)
    except Exception:
        return False

    if parsed.scheme not in ('http', 'https'):
        return False

    hostname = parsed.hostname
    if not hostname:
        return False

    # Reject bare names and known local aliases before DNS
    lower = hostname.lower()
    if lower == 'localhost' or lower.endswith('.localhost'):
        return False
    if lower == '0.0.0.0':
        return False

    # Resolve every address returned and reject if any is internal
    try:
        results = socket.getaddrinfo(hostname, None)
        if not results:
            return False
        for res in results:
            if _ip_is_blocked(res[4][0]):
                return False
    except socket.gaierror:
        return False

    return True


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route('/')
def index():
    posts = get_db().execute(
        'SELECT id, title, author FROM posts WHERE is_private = 0 ORDER BY id DESC'
    ).fetchall()
    return render_template('index.html', posts=posts, user=current_user())


@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user():
        return redirect(url_for('index'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        if not username or not password:
            flash('Username and password are required.')
            return render_template('register.html', user=None)

        db = get_db()
        if db.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone():
            flash('Username already taken.')
            return render_template('register.html', user=None)

        pw_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
        db.execute(
            'INSERT INTO users (username, password, role) VALUES (?, ?, ?)',
            (username, pw_hash, 'user'),
        )
        db.commit()

        row = db.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
        session.clear()
        session['user_id'] = row['id']
        return redirect(url_for('index'))

    return render_template('register.html', user=None)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user():
        return redirect(url_for('index'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        row = get_db().execute(
            'SELECT * FROM users WHERE username = ?', (username,)
        ).fetchone()

        if row and bcrypt.checkpw(password.encode(), row['password'].encode()):
            session.clear()
            session['user_id'] = row['id']
            return redirect(url_for('index'))

        flash('Invalid username or password.')

    return render_template('login.html', user=None)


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
        # Admins see all results; others only see public posts
        if user and user['role'] == 'admin':
            posts = db.execute(
                'SELECT id, title, body, author FROM posts WHERE title LIKE ?',
                (f'%{q}%',),
            ).fetchall()
        else:
            posts = db.execute(
                'SELECT id, title, body, author FROM posts'
                ' WHERE title LIKE ? AND is_private = 0',
                (f'%{q}%',),
            ).fetchall()
    return render_template('search.html', posts=posts, q=q, user=current_user())


@app.route('/post/<int:id>')
def post_detail(id):
    row = get_db().execute('SELECT * FROM posts WHERE id = ?', (id,)).fetchone()
    if row is None:
        abort(404)

    user = current_user()
    if row['is_private']:
        if user is None:
            abort(403)
        if user['role'] != 'admin' and user['username'] != row['author']:
            abort(403)

    return render_template('post.html', post=row, user=user)


@app.route('/admin')
def admin():
    user = current_user()
    if user is None or user['role'] != 'admin':
        abort(403)

    flag_path = os.path.join(app.instance_path, 'adminflag.txt')
    try:
        with open(flag_path) as f:
            flag = f.read().strip()
    except FileNotFoundError:
        flag = '(adminflag.txt not found)'

    users = get_db().execute('SELECT id, username, role FROM users').fetchall()
    return render_template('admin.html', flag=flag, users=users, user=user)


_MAX_AVATAR_BYTES = 2 * 1024 * 1024  # 2 MB


@app.route('/profile', methods=['GET', 'POST'])
def profile():
    user = current_user()
    if user is None:
        return redirect(url_for('login'))

    preview = None
    error = None

    if request.method == 'POST':
        url = request.form.get('url', '').strip()

        if not url:
            error = 'URL is required.'
        elif not is_safe_fetch_url(url):
            error = 'URL not allowed — only public http/https addresses are accepted.'
        else:
            try:
                resp = requests.get(
                    url,
                    timeout=5,
                    allow_redirects=False,
                    stream=True,
                    headers={'User-Agent': 'MiniForum/1.0 AvatarFetcher'},
                )
                if resp.is_redirect:
                    error = 'Redirects are not followed.'
                else:
                    resp.raise_for_status()
                    content_type = resp.headers.get('Content-Type', '')
                    if not content_type.startswith('image/'):
                        error = f'URL did not return an image (Content-Type: {content_type}).'
                    else:
                        data = b''
                        for chunk in resp.iter_content(chunk_size=4096):
                            data += chunk
                            if len(data) > _MAX_AVATAR_BYTES:
                                error = 'Image too large (max 2 MB).'
                                data = None
                                break
                        if data is not None:
                            mime = content_type.split(';')[0].strip()
                            b64 = base64.b64encode(data).decode()
                            preview = f'data:{mime};base64,{b64}'
            except requests.RequestException:
                error = 'Failed to fetch the URL.'

    return render_template('profile.html', user=user, preview=preview, error=error)


# ── Error pages ───────────────────────────────────────────────────────────────

@app.errorhandler(403)
def forbidden(e):
    return render_template('error.html', code=403, message='Forbidden'), 403


@app.errorhandler(404)
def not_found(e):
    return render_template('error.html', code=404, message='Page not found'), 404


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8000, debug=False)
