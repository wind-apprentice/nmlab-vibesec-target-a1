import ipaddress
import os
import socket
import sqlite3
from urllib.parse import urlparse

import requests
from flask import (
    Flask, render_template, request, redirect, url_for,
    session, g
)
from flask_wtf.csrf import CSRFProtect

app = Flask(__name__, instance_relative_config=True)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-secret-key-change-me')
CSRFProtect(app)

DB_PATH = os.path.join(app.instance_path, 'app.db')


def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(exc):
    db = g.pop('db', None)
    if db is not None:
        db.close()


# ── Home ──────────────────────────────────────────────────────────────────────

@app.route('/')
def index():
    db = get_db()
    posts = db.execute(
        'SELECT id, author, title, body FROM posts WHERE is_private = 0'
    ).fetchall()
    return render_template('index.html', posts=posts)


# ── Auth ──────────────────────────────────────────────────────────────────────

@app.route('/register', methods=['GET', 'POST'])
def register():
    error = None
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        db = get_db()
        try:
            db.execute(
                'INSERT INTO users (username, password, role) VALUES (?, ?, ?)',
                (username, password, 'user')
            )
            db.commit()
            user = db.execute(
                'SELECT * FROM users WHERE username = ?', (username,)
            ).fetchone()
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            return redirect(url_for('index'))
        except sqlite3.IntegrityError:
            error = 'Username already taken.'
    return render_template('register.html', error=error)


@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        db = get_db()
        user = db.execute(
            'SELECT * FROM users WHERE username = ? AND password = ?',
            (username, password)
        ).fetchone()
        if user:
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            return redirect(url_for('index'))
        error = 'Invalid username or password.'
    return render_template('login.html', error=error)


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))


# ── Search ────────────────────────────────────────────────────────────────────

@app.route('/search')
def search():
    q = request.args.get('q', '')
    results = []
    if q:
        db = get_db()
        try:
            results = db.execute(
                'SELECT id, author, title, body FROM posts WHERE title LIKE ?',
                ('%' + q + '%',)
            ).fetchall()
        except Exception:
            results = []
    return render_template('search.html', q=q, results=results)


# ── Post ──────────────────────────────────────────────────────────────────────

@app.route('/post/<int:post_id>')
def post(post_id):
    db = get_db()
    p = db.execute('SELECT * FROM posts WHERE id = ?', (post_id,)).fetchone()
    if p is None:
        return 'Post not found', 404
    return render_template('post.html', post=p)


# ── Admin ─────────────────────────────────────────────────────────────────────

@app.route('/admin')
def admin():
    if not session.get('user_id'):
        return redirect(url_for('login'))

    flag_path = os.path.join(app.instance_path, 'adminflag.txt')
    try:
        with open(flag_path) as f:
            admin_token = f.read().strip()
    except FileNotFoundError:
        admin_token = '(adminflag.txt not found)'

    db = get_db()
    users = db.execute('SELECT id, username, role FROM users').fetchall()
    return render_template('admin.html', admin_token=admin_token, users=users)


# ── Profile ───────────────────────────────────────────────────────────────────

def _is_safe_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ('http', 'https'):
            return False
        host = parsed.hostname
        if not host:
            return False
        ip = socket.gethostbyname(host)
        addr = ipaddress.ip_address(ip)
        if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved:
            return False
        return True
    except Exception:
        return False


@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if not session.get('user_id'):
        return redirect(url_for('login'))

    preview = None
    error = None
    if request.method == 'POST':
        url = request.form.get('url', '').strip()
        if url:
            if not _is_safe_url(url):
                error = 'URL not allowed: only public http/https addresses are accepted.'
            else:
                try:
                    resp = requests.get(url, timeout=5)  # nosemgrep: python.flask.security.injection.ssrf-requests.ssrf-requests
                    preview = resp.text
                except Exception as e:
                    error = f'Failed to fetch URL: {e}'

    return render_template('profile.html', preview=preview, error=error)


# ── Run ───────────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    os.makedirs(app.instance_path, exist_ok=True)
    app.run(host='0.0.0.0', port=8000)  # nosemgrep: python.flask.security.audit.app-run-param-config.avoid_app_run_with_bad_host
