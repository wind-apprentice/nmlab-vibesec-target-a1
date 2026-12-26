import ipaddress
import os
import secrets
import socket
import sqlite3
import urllib.parse

import requests
from flask import (Flask, abort, g, redirect, render_template, request,
                   session, url_for)

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'miniforum-secret-key')

DATABASE = os.path.join(app.instance_path, 'app.db')


def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        os.makedirs(app.instance_path, exist_ok=True)
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db


@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()


def _get_csrf_token():
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_hex(32)
    return session['csrf_token']


@app.context_processor
def inject_csrf():
    return dict(csrf_token=_get_csrf_token())


def _validate_csrf():
    token = session.get('csrf_token')
    form_token = request.form.get('csrf_token', '')
    if not token or not secrets.compare_digest(token, form_token):
        abort(400)


def _is_safe_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:
        return False
    if parsed.scheme not in ('http', 'https'):
        return False
    hostname = (parsed.hostname or '').lower()
    if not hostname:
        return False
    blocked_hostnames = {'localhost', 'metadata.google.internal', '169.254.169.254'}
    if hostname in blocked_hostnames:
        return False
    # Resolve hostname to catch both literal IPs and DNS names pointing to internal addresses.
    # This also mitigates basic DNS-rebinding by checking before the request.
    try:
        addr_infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror:
        return False
    for _, _, _, _, sockaddr in addr_infos:
        ip_str = sockaddr[0]
        try:
            addr = ipaddress.ip_address(ip_str)
            if addr.is_loopback or addr.is_private or addr.is_link_local or addr.is_unspecified:
                return False
        except ValueError:
            return False
    return True


@app.route('/')
def index():
    db = get_db()
    posts = db.execute('SELECT * FROM posts WHERE is_private=0').fetchall()
    return render_template('index.html', posts=posts)


@app.route('/register', methods=['GET', 'POST'])
def register():
    error = None
    if request.method == 'POST':
        _validate_csrf()
        username = request.form['username']
        password = request.form['password']
        db = get_db()
        try:
            db.execute(
                "INSERT INTO users (username, password, role) VALUES (?, ?, 'user')",
                (username, password)
            )
            db.commit()
            user = db.execute(
                'SELECT * FROM users WHERE username=?', (username,)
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
        _validate_csrf()
        username = request.form['username']
        password = request.form['password']
        db = get_db()
        user = db.execute(
            'SELECT * FROM users WHERE username=? AND password=?',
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


@app.route('/search')
def search():
    q = request.args.get('q', '')
    db = get_db()
    posts = db.execute(
        'SELECT * FROM posts WHERE title LIKE ?', ('%' + q + '%',)
    ).fetchall()
    return render_template('search.html', posts=posts, q=q)


@app.route('/post/<int:id>')
def post(id):
    db = get_db()
    p = db.execute('SELECT * FROM posts WHERE id=?', (id,)).fetchone()
    if p is None:
        return render_template('error.html', message='Post not found.'), 404
    if p['is_private'] and session.get('role') != 'admin':
        return render_template('error.html', message='This post is private.'), 403
    return render_template('post.html', post=p)


@app.route('/admin')
def admin():
    if session.get('role') != 'admin':
        return redirect(url_for('login'))
    flag_path = os.path.join(app.instance_path, 'adminflag.txt')
    try:
        with open(flag_path) as f:
            flag = f.read().strip()
    except FileNotFoundError:
        flag = '(adminflag.txt not found)'
    db = get_db()
    users = db.execute('SELECT id, username, role FROM users').fetchall()
    return render_template('admin.html', flag=flag, users=users)


@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if not session.get('user_id'):
        return redirect(url_for('login'))
    preview = None
    error = None
    if request.method == 'POST':
        _validate_csrf()
        url = request.form['url']
        if not _is_safe_url(url):
            error = 'URL not allowed: only public http/https addresses are permitted.'
        else:
            try:
                resp = requests.get(url, timeout=5, allow_redirects=False)
                preview = resp.text[:8192]
            except Exception as e:
                error = str(e)
    return render_template('profile.html', preview=preview, error=error)


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8000, debug=False)
