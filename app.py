from flask import Flask, request, redirect, session, flash, Response
import sqlite3
import os
from datetime import datetime
from functools import wraps

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'platinum811-secret')
DB = 'tickets.db'

STAFF_USERS = {
    'admin': 'admin123',
    'office': 'office123',
    'field': 'field123',
}

def init_db():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS tickets
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  number TEXT UNIQUE,
                  note TEXT,
                  added_by TEXT,
                  last_checked TEXT,
                  status TEXT)''')
    conn.commit()
    conn.close()

init_db()

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user' not in session:
            return redirect('/login')
        return f(*args, **kwargs)
    return decorated

def page(title, body, user=None):
    header = ""
    if user:
        header = f'''
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:20px;">
            <div>
                <div style="font-size:22px; font-weight:700; color:#e2e8f0;">PLATINUM <span style="color:#38bdf8;">UTILITY GROUP</span></div>
                <div style="color:#94a3b8; font-size:13px;">811 Ticket Portal</div>
            </div>
            <div style="color:#94a3b8;">Logged in as <strong>{user}</strong> · <a href="/logout" style="color:#38bdf8;">Logout</a></div>
        </div>'''
    return f'''<!DOCTYPE html>
<html>
<head>
    <title>{title}</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        body {{ font-family: system-ui, sans-serif; max-width: 1000px; margin: 30px auto; padding: 0 20px; background: #0f172a; color: #e2e8f0; }}
        a {{ color: #38bdf8; text-decoration: none; }}
        input, button {{ padding: 10px 14px; border-radius: 8px; border: none; font-size: 15px; }}
        input {{ background: #334155; color: white; }}
        button, .btn {{ background: #0ea5e9; color: white; cursor: pointer; text-decoration: none; display: inline-block; }}
        table {{ width: 100%; border-collapse: collapse; background: #1e293b; border-radius: 12px; overflow: hidden; }}
        th, td {{ padding: 12px; text-align: left; border-bottom: 1px solid #334155; }}
        th {{ background: #0ea5e9; color: white; }}
        .pending {{ color: #fbbf24; font-weight: 600; }}
        .clear {{ color: #4ade80; font-weight: 600; }}
        .flash {{ background: #1e3a8a; padding: 10px 16px; border-radius: 8px; margin-bottom: 15px; }}
    </style>
</head>
<body>
    {header}
    {body}
</body>
</html>'''

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = request.form.get('username', '').strip()
        pw = request.form.get('password', '')
        if STAFF_USERS.get(user) == pw:
            session['user'] = user
            return redirect('/')
        flash('Invalid login')
    return Response(page('Login', '''
        <div style="max-width:360px; margin:80px auto; background:#1e293b; padding:40px; border-radius:16px; text-align:center;">
            <div style="font-size:26px; font-weight:700; color:#e2e8f0;">PLATINUM <span style="color:#38bdf8;">UTILITY GROUP</span></div>
            <p style="color:#94a3b8;">811 Ticket Portal — Staff Login</p>
            <form method="post">
                <input name="username" placeholder="Username" required style="width:100%; margin:8px 0; box-sizing:border-box;">
                <input name="password" type="password" placeholder="Password" required style="width:100%; margin:8px 0; box-sizing:border-box;">
                <button type="submit" style="width:100%; margin-top:10px;">Log In</button>
            </form>
            <p style="font-size:12px; color:#64748b; margin-top:20px;">Demo: admin / admin123</p>
        </div>
    '''), mimetype='text/html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login')

@app.route('/')
@login_required
def index():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT id, number, note, added_by, last_checked, status FROM tickets ORDER BY id DESC")
    tickets = c.fetchall()
    conn.close()

    rows = ""
    for t in tickets:
        status_class = "pending" if t[5] and "Pending" in t[5] else "clear" if t[5] and ("Clear" in t[5] or "Responded" in t[5]) else ""
        rows += f'''<tr>
            <td><strong>{t[1]}</strong></td>
            <td>{t[2] or "—"}</td>
            <td>{t[3] or "—"}</td>
            <td>{t[4] or "Never"}</td>
            <td class="{status_class}">{t[5] or "—"}</td>
            <td><a href="/check/{t[0]}">Check</a> · <a href="/delete/{t[0]}" onclick="return confirm('Remove?')">Delete</a></td>
        </tr>'''
    if not rows:
        rows = '<tr><td colspan="6" style="text-align:center; color:#94a3b8; padding:30px;">No tickets yet. Add one above.</td></tr>'

    body = f'''
        <form method="post" action="/add" style="background:#1e293b; padding:20px; border-radius:12px; margin-bottom:20px; display:flex; gap:10px; flex-wrap:wrap;">
            <input name="number" placeholder="Ticket number" required>
            <input name="note" placeholder="Job name / note" style="flex:1;">
            <button type="submit">Add Ticket</button>
        </form>
        <p><a href="/check-all" class="btn">Check All Tickets Now</a></p>
        <table>
            <tr><th>Ticket</th><th>Note</th><th>Added By</th><th>Last Checked</th><th>Status</th><th>Actions</th></tr>
            {rows}
        </table>
        <p style="margin-top:30px; color:#94a3b8; font-size:14px;">Platinum Utility Group — Staff Portal. Add the ticket numbers you own and check Dig LOGiX status.</p>
    '''
    return Response(page('811 Portal', body, session.get('user')), mimetype='text/html')

@app.route('/add', methods=['POST'])
@login_required
def add():
    number = request.form.get('number', '').strip()
    note = request.form.get('note', '').strip()
    if number:
        conn = sqlite3.connect(DB)
        c = conn.cursor()
        try:
            c.execute("INSERT INTO tickets (number, note, added_by) VALUES (?, ?, ?)",
                      (number, note, session.get('user')))
            conn.commit()
        except:
            pass
        conn.close()
    return redirect('/')

@app.route('/check/<int:tid>')
@login_required
def check_one(tid):
    # Placeholder check — replace with real Dig LOGiX check later
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT number FROM tickets WHERE id=?", (tid,))
    row = c.fetchone()
    if row:
        now = datetime.now().strftime('%Y-%m-%d %H:%M')
        c.execute("UPDATE tickets SET last_checked=?, status=? WHERE id=?",
                  (now, "Checked (manual review on Dig LOGiX)", tid))
        conn.commit()
    conn.close()
    return redirect('/')

@app.route('/check-all')
@login_required
def check_all():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT id FROM tickets")
    for (tid,) in c.fetchall():
        now = datetime.now().strftime('%Y-%m-%d %H:%M')
        c.execute("UPDATE tickets SET last_checked=?, status=? WHERE id=?",
                  (now, "Checked (manual review on Dig LOGiX)", tid))
    conn.commit()
    conn.close()
    return redirect('/')

@app.route('/delete/<int:tid>')
@login_required
def delete(tid):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("DELETE FROM tickets WHERE id=?", (tid,))
    conn.commit()
    conn.close()
    return redirect('/')

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))
