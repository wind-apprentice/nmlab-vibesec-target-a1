import sqlite3
import os
import requests
from flask import (
    Flask, render_template, request, redirect,
    url_for, session, g
)

app = Flask(__name__)
app.secret_key = 'miniforum-dev-secret'

DATABASE = os.path.join(os.path.dirname(__file__), 'instance', 'app.db')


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
    posts = db.execute('SELECT * FROM posts WHERE is_private = 0').fetchall()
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
            error = '這個帳號名稱已經被用囉，換一個試試？'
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
        error = '帳號或密碼不對，再確認看看吧！'
    return render_template('login.html', error=error)


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))


@app.route('/search')
def search():
    q = request.args.get('q', '')
    results = []
    if q:
        db = get_db()
        results = db.execute(
            f"SELECT * FROM posts WHERE title LIKE '%{q}%'"
        ).fetchall()
    return render_template('search.html', results=results, q=q)


@app.route('/post/<int:id>')
def post(id):
    db = get_db()
    p = db.execute('SELECT * FROM posts WHERE id = ?', (id,)).fetchone()
    if p is None:
        return render_template('404.html'), 404
    if p['is_private'] and session.get('role') != 'admin':
        return render_template('403.html'), 403
    return render_template('post.html', post=p)


@app.route('/admin')
def admin():
    if session.get('role') != 'admin':
        return redirect(url_for('login'))
    flag = ''
    flag_path = os.path.join(os.path.dirname(__file__), 'instance', 'adminflag.txt')
    try:
        with open(flag_path, 'r') as f:
            flag = f.read().strip()
    except Exception:
        flag = '（找不到 adminflag.txt）'
    db = get_db()
    users = db.execute('SELECT * FROM users').fetchall()
    return render_template('admin.html', flag=flag, users=users)


@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if not session.get('user_id'):
        return redirect(url_for('login'))
    preview = None
    error = None
    if request.method == 'POST':
        url = request.form['url']
        try:
            resp = requests.get(url, timeout=5)
            preview = resp.text
        except Exception as e:
            error = f'抓取失敗：{e}'
    return render_template('profile.html', preview=preview, error=error)


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8000, debug=True)
