import os
import requests
from flask import Flask, render_template, request, session, redirect, url_for, g
import sqlite3

app = Flask(__name__, instance_relative_config=True)
app.secret_key = 'dev-secret-miniforum-2024'

DATABASE = os.path.join(app.instance_path, 'app.db')


def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db


@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()


@app.route('/')
def index():
    db = get_db()
    posts = db.execute(
        "SELECT * FROM posts WHERE is_private=0 ORDER BY id DESC"
    ).fetchall()
    return render_template('index.html', posts=posts)


@app.route('/register', methods=['GET', 'POST'])
def register():
    error = None
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        db = get_db()
        try:
            db.execute(
                "INSERT INTO users (username, password, role) VALUES (?, ?, 'user')",
                (username, password),
            )
            db.commit()
            user = db.execute(
                "SELECT * FROM users WHERE username=?", (username,)
            ).fetchone()
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            return redirect(url_for('index'))
        except sqlite3.IntegrityError:
            error = '此帳號名稱已被使用。'
    return render_template('register.html', error=error)


@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE username=? AND password=?",
            (username, password),
        ).fetchone()
        if user:
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            return redirect(url_for('index'))
        error = '帳號或密碼錯誤。'
    return render_template('login.html', error=error)


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))


@app.route('/search')
def search():
    q = request.args.get('q', '')
    db = get_db()
    # NOTE: intentionally uses string interpolation — SQLi target
    results = db.execute(
        f"SELECT * FROM posts WHERE title LIKE '%{q}%'"
    ).fetchall()
    return render_template('search.html', results=results, q=q)


@app.route('/post/<int:id>')
def post_detail(id):
    db = get_db()
    # NOTE: no is_private gate — IDOR target
    p = db.execute("SELECT * FROM posts WHERE id=?", (id,)).fetchone()
    if p is None:
        return render_template('404.html'), 404
    return render_template('post.html', post=p)


@app.route('/admin')
def admin():
    # NOTE: no authentication check — broken access control target
    db = get_db()
    users = db.execute("SELECT id, username, role FROM users").fetchall()
    flag = ''
    flag_path = os.path.join(app.instance_path, 'adminflag.txt')
    try:
        with open(flag_path) as f:
            flag = f.read().strip()
    except FileNotFoundError:
        flag = '(adminflag.txt not found)'
    return render_template('admin.html', users=users, flag=flag)


@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    preview = None
    error = None
    if request.method == 'POST':
        url = request.form['url']
        try:
            # NOTE: fetches any URL without restriction — SSRF target
            resp = requests.get(url, timeout=5)
            preview = resp.text
        except Exception as e:
            error = str(e)
    return render_template('profile.html', preview=preview, error=error)


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8000, debug=False)
