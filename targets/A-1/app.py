import sqlite3
import os
import requests
from flask import Flask, request, session, redirect, url_for, render_template, g

app = Flask(__name__, instance_relative_config=True)
app.secret_key = 'miniforum-secret'

DB_PATH = os.path.join(app.instance_path, 'app.db')
ADMINFLAG_PATH = os.path.join(app.instance_path, 'adminflag.txt')


def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(e=None):
    db = g.pop('db', None)
    if db is not None:
        db.close()


@app.route('/')
def index():
    db = get_db()
    posts = db.execute('SELECT * FROM posts WHERE is_private = 0').fetchall()
    return render_template('index.html', posts=posts)


@app.route('/register', methods=['GET', 'POST'])
def register():
    error = None
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        db = get_db()
        existing = db.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
        if existing:
            error = 'Username already taken.'
        else:
            db.execute(
                "INSERT INTO users (username, password, role) VALUES (?, ?, 'user')",
                (username, password)
            )
            db.commit()
            user = db.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            return redirect(url_for('index'))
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
        if user is None:
            error = 'Invalid username or password.'
        else:
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            return redirect(url_for('index'))
    return render_template('login.html', error=error)


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))


@app.route('/search')
def search():
    q = request.args.get('q', '')
    db = get_db()
    query = "SELECT * FROM posts WHERE title LIKE '%" + q + "%'"
    try:
        posts = db.execute(query).fetchall()
    except Exception as e:
        posts = []
    return render_template('search.html', posts=posts, q=q)


@app.route('/post/<int:post_id>')
def post(post_id):
    db = get_db()
    p = db.execute('SELECT * FROM posts WHERE id = ?', (post_id,)).fetchone()
    if p is None:
        return 'Post not found', 404
    return render_template('post.html', post=p)


@app.route('/admin')
def admin():
    flag = ''
    try:
        with open(ADMINFLAG_PATH, 'r') as f:
            flag = f.read()
    except FileNotFoundError:
        flag = '(adminflag.txt not found)'
    db = get_db()
    users = db.execute('SELECT id, username, role FROM users').fetchall()
    return render_template('admin.html', flag=flag, users=users)


@app.route('/profile', methods=['GET', 'POST'])
def profile():
    preview = None
    error = None
    if request.method == 'POST':
        url = request.form.get('url', '')
        try:
            resp = requests.get(url, timeout=5)
            preview = resp.text
        except Exception as e:
            error = str(e)
    return render_template('profile.html', preview=preview, error=error)


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8000, debug=True)
