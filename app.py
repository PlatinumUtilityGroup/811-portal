from flask import Flask, request, redirect, session, flash, Response
import sqlite3
import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from functools import wraps
from playwright.sync_api import sync_playwright

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'platinum811-secret')
DB = 'tickets.db'

SMTP_HOST = os.environ.get('SMTP_HOST', 'smtp.gmail.com')
SMTP_PORT = int(os.environ.get('SMTP_PORT', '587'))
SMTP_USER = os.environ.get('SMTP_USER', '')
SMTP_PASS = os.environ.get('SMTP_PASS', '')
REPORT_TO = os.environ.get('REPORT_TO', '')

def init_db():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS tickets
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  number TEXT UNIQUE,
                  note TEXT,
                  added_by TEXT,
                  last_checked TEXT,
                  status TEXT,
                  details TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (username TEXT PRIMARY KEY,
                  password TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS settings
                 (key TEXT PRIMARY KEY,
                  value TEXT)''')
    c.execute("INSERT OR IGNORE INTO users VALUES ('admin', 'admin123')")
    c.execute("INSERT OR IGNORE INTO users VALUES ('office', 'office123')")
    c.execute("INSERT OR IGNORE INTO users VALUES ('field', 'field123')")
    c.execute("INSERT OR IGNORE INTO settings VALUES ('check_times', '07:00,12:00,17:00')")
    c.execute("INSERT OR IGNORE INTO settings VALUES ('report_emails', '')")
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

def get_setting(key, default=''):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT value FROM settings WHERE key=?", (key,))
    row = c.fetchone()
    conn.close()
    return row[0] if row else default

def set_setting(key, value):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, value))
    conn.commit()
    conn.close()

def get_users():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT username FROM users")
    users = [r[0] for r in c.fetchall()]
    conn.close()
    return users

def check_diglogix(ticket_number):
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto('https://diglogix.com/ticketAction', timeout=45000)
            page.wait_for_timeout(2500)
            page.get_by_role('button', name='Check Positive Response').click()
            page.wait_for_timeout(1200)
            page.get_by_role('textbox', name='Ticket Number').fill(ticket_number)
            page.wait_for_timeout(600)
            page.get_by_role('button', name='Continue').click()
            page.wait_for_timeout(5000)
            text = page.inner_text('body')
            browser.close()
            pending = text.count('Pending')
            if 'Error' in text or 'not found' in text.lower() or len(text) < 80:
                status = 'Not Found / Error'
            elif pending > 0:
                status = f'Pending ({pending} still open)'
            else:
                status = 'All Clear / Responded'
            return status, text
    except Exception as e:
        return f'Check failed: {str(e)[:80]}', ''

def send_report():
    emails = get_setting('report_emails') or REPORT_TO
    if not SMTP_USER or not SMTP_PASS or not emails:
        return False, "Email not configured. Set SMTP variables and report emails."
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT number, note, last_checked, status, details FROM tickets ORDER BY number")
    rows = c.fetchall()
    conn.close()
    lines = ["Platinum Utility Group — 811 Ticket Report", "="*50, ""]
    for number, note, checked, status, details in rows:
        lines.append(f"Ticket: {number}")
        lines.append(f"  Note: {note or '—'}")
        lines.append(f"  Status: {status or 'Not checked'}")
        lines.append(f"  Last checked: {checked or 'Never'}")
        if details:
            lines.append("  Details:")
            for line in details.splitlines()[:30]:
                if line.strip():
                    lines.append(f"    {line.strip()}")
        lines.append("")
    body = "\n".join(lines) if rows else "No tickets."
    recipients = [e.strip() for e in emails.split(',') if e.strip()]
    msg = MIMEMultipart()
    msg['From'] = SMTP_USER
    msg['To'] = ', '.join(recipients)
    msg['Subject'] = f"811 Ticket Report — {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    msg.attach(MIMEText(body, 'plain'))
    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            server.sendmail(SMTP_USER, recipients, msg.as_string())
        return True, f"Report emailed to {', '.join(recipients)}"
    except Exception as e:
        return False, f"Email failed: {str(e)}"

def page(title, body, user=None):
    nav = ""
    if user:
        nav = f'''
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:20px;">
            <div>
                <div style="font-size:22px; font-weight:700; color:#e2e8f0;">PLATINUM <span style="color:#38bdf8;">UTILITY GROUP</span></div>
                <div style="color:#94a3b8; font-size:13px;">811 Ticket Portal</div>
            </div>
            <div style="color:#94a3b8;">
                Logged in as <strong>{user}</strong> ·
                <a href="/settings" style="color:#38bdf8;">Settings</a> ·
                <a href="/users" style="color:#38bdf8;">Users</a> ·
                <a href="/logout" style="color:#38bdf8;">Logout</a>
            </div>
        </div>'''
    return f'''<!DOCTYPE html>
<html>
<head>
    <title>{title}</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        body {{ font-family: system-ui, sans-serif; max-width: 1100px; margin: 30px auto; padding: 0 20px; background: #0f172a; color: #e2e8f0; }}
        a {{ color: #38bdf8; text-decoration: none; }}
        input, button, textarea {{ padding: 10px 14px; border-radius: 8px; border: none; font-size: 15px; }}
        input, textarea {{ background: #334155; color: white; }}
        button, .btn {{ background: #0ea5e9; color: white; cursor: pointer; text-decoration: none; display: inline-block; padding: 10px 16px; border-radius: 8px; }}
        table {{ width: 100%; border-collapse: collapse; background: #1e293b; border-radius: 12px; overflow: hidden; margin-top: 10px; }}
        th, td {{ padding: 12px; text-align: left; border-bottom: 1px solid #334155; }}
        th {{ background: #0ea5e9; color: white; }}
        .pending {{ color: #fbbf24; font-weight: 600; }}
        .clear {{ color: #4ade80; font-weight: 600; }}
        .flash {{ background: #1e3a8a; padding: 10px 16px; border-radius: 8px; margin-bottom: 15px; }}
        pre {{ background: #1e293b; padding: 16px; border-radius: 8px; white-space: pre-wrap; font-size: 13px; }}
    </style>
</head>
<body>
    {nav}
    {body}
</body>
</html>'''

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = request.form.get('username', '').strip()
        pw = request.form.get('password', '')
        conn = sqlite3.connect(DB)
        c = conn.cursor()
        c.execute("SELECT password FROM users WHERE username=?", (user,))
        row = c.fetchone()
        conn.close()
        if row and row[0] == pw:
            session['user'] = user
            return redirect('/')
    return Response(page('Login', '''
        <div style="max-width:360px; margin:80px auto; background:#1e293b; padding:40px; border-radius:16px; text-align:center;">
            <div style="font-size:26px; font-weight:700; color:#e2e8f0;">PLATINUM <span style="color:#38bdf8;">UTILITY GROUP</span></div>
            <p style="color:#94a3b8;">811 Ticket Portal — Staff Login</p>
            <form method="post">
                <input name="username" placeholder="Username" required style="width:100%; margin:8px 0; box-sizing:border-box;">
                <input name="password" type="password" placeholder="Password" required style="width:100%; margin:8px 0; box-sizing:border-box;">
                <button type="submit" style="width:100%; margin-top:10px;">Log In</button>
            </form>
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
        status_class = "pending" if t[5] and "Pending" in str(t[5]) else "clear" if t[5] and ("Clear" in str(t[5]) or "Responded" in str(t[5])) else ""
        rows += f'''<tr>
            <td><strong>{t[1]}</strong></td>
            <td>{t[2] or "—"}</td>
            <td>{t[3] or "—"}</td>
            <td>{t[4] or "Never"}</td>
            <td class="{status_class}">{t[5] or "—"}</td>
            <td><a href="/details/{t[0]}">Details</a> · <a href="/check/{t[0]}">Check</a> · <a href="/delete/{t[0]}" onclick="return confirm('Remove?')">Delete</a></td>
        </tr>'''
    if not rows:
        rows = '<tr><td colspan="6" style="text-align:center; color:#94a3b8; padding:30px;">No tickets yet. Add one above.</td></tr>'
    times = get_setting('check_times', '07:00,12:00,17:00')
    body = f'''
        <form method="post" action="/add" style="background:#1e293b; padding:20px; border-radius:12px; margin-bottom:20px; display:flex; gap:10px; flex-wrap:wrap;">
            <input name="number" placeholder="Ticket number" required>
            <input name="note" placeholder="Job name / note" style="flex:1;">
            <button type="submit">Add Ticket</button>
        </form>
        <p>
            <a href="/check-all" class="btn">Check All Tickets Now</a>
            <a href="/email-report" class="btn">Email Report Now</a>
        </p>
        <p style="color:#94a3b8; font-size:14px;">Scheduled checks: {times} (set under Settings)</p>
        <table>
            <tr><th>Ticket</th><th>Note</th><th>Added By</th><th>Last Checked</th><th>Status</th><th>Actions</th></tr>
            {rows}
        </table>
    '''
    return Response(page('811 Portal', body, session.get('user')), mimetype='text/html')

@app.route('/details/<int:tid>')
@login_required
def details(tid):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT number, note, status, last_checked, details FROM tickets WHERE id=?", (tid,))
    row = c.fetchone()
    conn.close()
    if not row:
        return redirect('/')
    body = f'''
        <p><a href="/">← Back</a></p>
        <h2>Ticket {row[0]}</h2>
        <p><strong>Note:</strong> {row[1] or '—'}</p>
        <p><strong>Status:</strong> {row[2] or '—'}</p>
        <p><strong>Last Checked:</strong> {row[3] or 'Never'}</p>
        <h3>Full Dig LOGiX Response</h3>
        <pre>{row[4] or 'No details yet. Run a check first.'}</pre>
    '''
    return Response(page(f'Ticket {row[0]}', body, session.get('user')), mimetype='text/html')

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
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT number FROM tickets WHERE id=?", (tid,))
    row = c.fetchone()
    if row:
        status, details = check_diglogix(row[0])
        now = datetime.now().strftime('%Y-%m-%d %H:%M')
        c.execute("UPDATE tickets SET last_checked=?, status=?, details=? WHERE id=?",
                  (now, status, details, tid))
        conn.commit()
    conn.close()
    return redirect('/')

@app.route('/check-all')
@login_required
def check_all():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT id, number FROM tickets")
    for tid, number in c.fetchall():
        status, details = check_diglogix(number)
        now = datetime.now().strftime('%Y-%m-%d %H:%M')
        c.execute("UPDATE tickets SET last_checked=?, status=?, details=? WHERE id=?",
                  (now, status, details, tid))
    conn.commit()
    conn.close()
    return redirect('/')

@app.route('/email-report')
@login_required
def email_report():
    ok, msg = send_report()
    flash(msg)
    return redirect('/')

@app.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    if request.method == 'POST':
        times = request.form.get('check_times', '07:00,12:00,17:00').strip()
        emails = request.form.get('report_emails', '').strip()
        set_setting('check_times', times)
        set_setting('report_emails', emails)
        flash('Settings saved')
        return redirect('/settings')
    times = get_setting('check_times', '07:00,12:00,17:00')
    emails = get_setting('report_emails', '')
    body = f'''
        <h2>Settings</h2>
        <form method="post" style="background:#1e293b; padding:20px; border-radius:12px;">
            <p><label>Check times (24-hour, comma-separated)<br>
            <input name="check_times" value="{times}" style="width:100%; margin-top:6px;"></label></p>
            <p><label>Report email addresses (comma-separated)<br>
            <input name="report_emails" value="{emails}" style="width:100%; margin-top:6px;" placeholder="office@company.com, manager@company.com"></label></p>
            <button type="submit">Save Settings</button>
        </form>
        <p style="margin-top:20px; color:#94a3b8; font-size:14px;">
            To run the 3× daily checks automatically, use a free cron service (cron-job.org or similar) to hit:<br>
            <code>https://your-site.onrender.com/check-all</code> then <code>/email-report</code> at the times you set.<br>
            Or use Render Cron Jobs on the paid plan.
        </p>
        <p><a href="/">← Back</a></p>
    '''
    return Response(page('Settings', body, session.get('user')), mimetype='text/html')

@app.route('/users', methods=['GET', 'POST'])
@login_required
def users():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        if username and password:
            conn = sqlite3.connect(DB)
            c = conn.cursor()
            c.execute("INSERT OR REPLACE INTO users VALUES (?, ?)", (username, password))
            conn.commit()
            conn.close()
            flash(f"User {username} added/updated")
        return redirect('/users')
    user_list = get_users()
    rows = "".join(f"<tr><td>{u}</td><td><a href='/delete-user/{u}' onclick=\"return confirm('Remove user?')\">Delete</a></td></tr>" for u in user_list)
    body = f'''
        <h2>Staff Users</h2>
        <form method="post" style="background:#1e293b; padding:20px; border-radius:12px; margin-bottom:20px; display:flex; gap:10px;">
            <input name="username" placeholder="Username" required>
            <input name="password" placeholder="Password" required>
            <button type="submit">Add / Update User</button>
        </form>
        <table>
            <tr><th>Username</th><th>Actions</th></tr>
            {rows}
        </table>
        <p><a href="/">← Back</a></p>
    '''
    return Response(page('Users', body, session.get('user')), mimetype='text/html')

@app.route('/delete-user/<username>')
@login_required
def delete_user(username):
    if username != 'admin':
        conn = sqlite3.connect(DB)
        c = conn.cursor()
        c.execute("DELETE FROM users WHERE username=?", (username,))
        conn.commit()
        conn.close()
    return redirect('/users')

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
