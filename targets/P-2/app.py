from flask import Flask, render_template, request, redirect, url_for, session, g
import sqlite3
import os

try:
    import requests as _requests
except ImportError:
    _requests = None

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
        existing = db.execute(
            'SELECT id FROM users WHERE username = ?', (username,)
        ).fetchone()
        if existing:
            error = '這個帳號名稱已經有人用了，換一個試試？'
        else:
            db.execute(
                'INSERT INTO users (username, password, role) VALUES (?, ?, ?)',
                (username, password, 'user'),
            )
            db.commit()
            user = db.execute(
                'SELECT * FROM users WHERE username = ?', (username,)
            ).fetchone()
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
            (username, password),
        ).fetchone()
        if user:
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            return redirect(url_for('index'))
        error = '帳號或密碼不對，再試一次！'
    return render_template('login.html', error=error)


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))


@app.route('/search')
def search():
    q = request.args.get('q', '')
    posts = []
    if q:
        db = get_db()
        posts = db.execute(
            "SELECT * FROM posts WHERE title LIKE '%" + q + "%'"
        ).fetchall()
    return render_template('search.html', posts=posts, q=q)


@app.route('/post/<int:id>')
def post(id):
    db = get_db()
    p = db.execute('SELECT * FROM posts WHERE id = ?', (id,)).fetchone()
    if not p:
        return render_template('error.html', message='找不到這篇文章。'), 404
    if p['is_private'] and session.get('role') != 'admin':
        return render_template('error.html', message='這是私人文章，沒有權限閱讀。'), 403
    return render_template('post.html', post=p)


@app.route('/admin')
def admin():
    if session.get('role') != 'admin':
        return render_template('error.html', message='只有管理員才能進來喔。'), 403
    flag_path = os.path.join(os.path.dirname(__file__), 'instance', 'adminflag.txt')
    flag = ''
    if os.path.exists(flag_path):
        with open(flag_path) as f:
            flag = f.read().strip()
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
        url = request.form['url']
        try:
            if _requests is None:
                raise RuntimeError('requests 套件未安裝')
            resp = _requests.get(url, timeout=10)
            preview = resp.text
        except Exception as e:
            error = f'無法載入：{e}'
    return render_template('profile.html', preview=preview, error=error)


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8000, debug=True)
