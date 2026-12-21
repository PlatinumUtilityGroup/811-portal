from flask import Flask, request, redirect, session, flash, Response
import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
import pytz

EASTERN = pytz.timezone('America/New_York')

def now_eastern():
    return datetime.now(EASTERN).strftime('%Y-%m-%d %H:%M')
from functools import wraps
from playwright.sync_api import sync_playwright
import psycopg2
from psycopg2.extras import RealDictCursor

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'platinum811-secret')
DATABASE_URL = os.environ.get('DATABASE_URL')

SMTP_HOST = os.environ.get('SMTP_HOST', 'smtp.gmail.com')
SMTP_PORT = int(os.environ.get('SMTP_PORT', '587'))
SMTP_USER = os.environ.get('SMTP_USER', '')
SMTP_PASS = os.environ.get('SMTP_PASS', '')
REPORT_TO = os.environ.get('REPORT_TO', '')

def get_db():
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)

def init_db():
    if not DATABASE_URL:
        return
    conn = get_db()
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS tickets
                 (id SERIAL PRIMARY KEY,
                  number TEXT UNIQUE,
                  note TEXT,
                  added_by TEXT,
                  last_checked TEXT,
                  status TEXT,
                  details TEXT,
                  created_at TEXT)''')
    try:
        c.execute("ALTER TABLE tickets ADD COLUMN IF NOT EXISTS created_at TEXT")
    except:
        pass
    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (username TEXT PRIMARY KEY,
                  password TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS settings
                 (key TEXT PRIMARY KEY,
                  value TEXT)''')
    c.execute("INSERT INTO users VALUES ('admin', 'admin123') ON CONFLICT DO NOTHING")
    c.execute("INSERT INTO users VALUES ('office', 'office123') ON CONFLICT DO NOTHING")
    c.execute("INSERT INTO users VALUES ('field', 'field123') ON CONFLICT DO NOTHING")
    c.execute("INSERT INTO settings VALUES ('check_times', '07:00,12:00,17:00') ON CONFLICT DO NOTHING")
    c.execute("INSERT INTO settings VALUES ('report_emails', '') ON CONFLICT DO NOTHING")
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
    if not DATABASE_URL:
        return default
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT value FROM settings WHERE key=%s", (key,))
    row = c.fetchone()
    conn.close()
    return row['value'] if row else default

def set_setting(key, value):
    if not DATABASE_URL:
        return
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO settings VALUES (%s, %s) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value", (key, value))
    conn.commit()
    conn.close()

def get_users():
    if not DATABASE_URL:
        return ['admin']
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT username FROM users")
    users = [r['username'] for r in c.fetchall()]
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

import requests

def send_report():
    emails = get_setting('report_emails') or REPORT_TO
    api_key = os.environ.get('SMTP_PASS', '')
    if not api_key or not emails:
        return False, "Email not configured. Set SMTP_PASS (SendGrid API key) and report emails."
    if not DATABASE_URL:
        return False, "Database not connected."
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT number, note, last_checked, status, details FROM tickets ORDER BY number")
    rows = c.fetchall()
    conn.close()
    lines = ["Platinum Utility Group — 811 Ticket Report", "="*50, ""]
    for row in rows:
        lines.append(f"Ticket: {row['number']}")
        lines.append(f"  Note: {row['note'] or '—'}")
        lines.append(f"  Status: {row['status'] or 'Not checked'}")
        lines.append(f"  Last checked: {row['last_checked'] or 'Never'}")
        if row['details']:
            lines.append("  Details:")
            for line in row['details'].splitlines():
                if line.strip():
                    lines.append(f"    {line.strip()}")
        lines.append("")
    body = "\n".join(lines) if rows else "No tickets."
    recipients = [{"email": e.strip()} for e in emails.split(',') if e.strip()]
    data = {
        "personalizations": [{"to": recipients}],
        "from": {"email": os.environ.get('SMTP_USER', 'noreply@platinumutilitygroup.com')},
        "subject": f"811 Ticket Report — {now_eastern()}",
        "content": [{"type": "text/plain", "value": body}]
    }
    try:
        r = requests.post(
            "https://api.sendgrid.com/v3/mail/send",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=data,
            timeout=30
        )
        if r.status_code in (200, 202):
            return True, f"Report emailed to {emails}"
        else:
            return False, f"SendGrid error: {r.status_code} {r.text[:100]}"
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
        .error {{ color: #f87171; font-weight: 600; }}
        .row-clear {{ background: #166534; }}
        .row-pending {{ background: #a16207; }}
        .row-error {{ background: #991b1b; }}
        .flash {{ background: #1e3a8a; padding: 10px 16px; border-radius: 8px; margin-bottom: 15px; }}
        pre {{ background: #1e293b; padding: 16px; border-radius: 8px; white-space: pre-wrap; font-size: 13px; }}
        .copy-btn {{ background: #334155; color: #94a3b8; padding: 4px 8px; border-radius: 4px; font-size: 12px; cursor: pointer; margin-left: 6px; }}
        .copy-btn:hover {{ background: #475569; color: white; }}
        @media (max-width: 700px) {{
            body {{ padding: 10px; }}
            table, thead, tbody, th, td, tr {{ display: block; }}
            th {{ display: none; }}
            td {{ border: none; position: relative; padding-left: 40%; }}
            td:before {{ position: absolute; left: 10px; width: 35%; font-weight: 600; color: #94a3b8; }}
            td:nth-of-type(1):before {{ content: "Ticket"; }}
            td:nth-of-type(2):before {{ content: "Note"; }}
            td:nth-of-type(3):before {{ content: "Added By"; }}
            td:nth-of-type(4):before {{ content: "Last Checked"; }}
            td:nth-of-type(5):before {{ content: "Days Open"; }}
            td:nth-of-type(6):before {{ content: "Status"; }}
            td:nth-of-type(7):before {{ content: "Actions"; }}
        }}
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
        if DATABASE_URL:
            conn = get_db()
            c = conn.cursor()
            c.execute("SELECT password FROM users WHERE username=%s", (user,))
            row = c.fetchone()
            conn.close()
            if row and row['password'] == pw:
                session['user'] = user
                return redirect('/')
        elif user == 'admin' and pw == 'admin123':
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
    tickets = []
    if DATABASE_URL:
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT id, number, note, added_by, last_checked, status, details, created_at FROM tickets ORDER BY id DESC")
        tickets = c.fetchall()
        conn.close()
    search = request.args.get('q', '').lower()
    rows = ""
    for t in tickets:
        if search and search not in (t['number'] or '').lower() and search not in (t['note'] or '').lower() and search not in (t['status'] or '').lower():
            continue
        status = t['status'] or ''
        if 'Pending' in status:
            row_class = 'row-pending'
            status_class = 'pending'
        elif 'Clear' in status or 'Responded' in status:
            row_class = 'row-clear'
            status_class = 'clear'
        elif 'Error' in status or 'failed' in status.lower():
            row_class = 'row-error'
            status_class = 'error'
        else:
            row_class = ''
            status_class = ''
        days_open = '—'
        details = t.get('details') or ''
        created_date = None
        for line in details.splitlines():
            line_lower = line.lower()
            if 'created on' in line_lower or 'created:' in line_lower:
                # Try to extract a date like 12/08/2026 or 2026-12-08
                import re
                m = re.search(r'(\d{1,2}/\d{1,2}/\d{4})', line)
                if m:
                    try:
                        created_date = datetime.strptime(m.group(1), '%m/%d/%Y')
                        break
                    except:
                        pass
                m = re.search(r'(\d{4}-\d{2}-\d{2})', line)
                if m:
                    try:
                        created_date = datetime.strptime(m.group(1), '%Y-%m-%d')
                        break
                    except:
                        pass
        if created_date:
            days_open = (datetime.now() - created_date).days
        elif t.get('created_at'):
            try:
                created = datetime.strptime(t['created_at'][:10], '%Y-%m-%d')
                days_open = (datetime.now() - created).days
            except:
                pass
        rows += f'''<tr class="{row_class}">
            <td><strong>{t['number']}</strong> <button class="copy-btn" onclick="navigator.clipboard.writeText('{t['number']}')">Copy</button></td>
            <td>{t['note'] or "—"}</td>
            <td>{t['added_by'] or "—"}</td>
            <td>{t['last_checked'] or "Never"}</td>
            <td>{days_open}</td>
            <td class="{status_class}">{status or "—"}</td>
            <td><a href="/details/{t['id']}">Details</a> · <a href="/check/{t['id']}">Check</a> · <a href="/delete/{t['id']}" onclick="return confirm('Remove?')">Delete</a></td>
        </tr>'''
    if not rows:
        rows = '<tr><td colspan="7" style="text-align:center; color:#94a3b8; padding:30px;">No tickets match.</td></tr>'
    times = get_setting('check_times', '07:00,12:00,17:00')
    body = f'''
        <form method="post" action="/add" style="background:#1e293b; padding:20px; border-radius:12px; margin-bottom:20px; display:flex; gap:10px; flex-wrap:wrap;">
            <input name="number" placeholder="Ticket number" required>
            <input name="note" placeholder="Job name / note" style="flex:1;">
            <button type="submit">Add Ticket</button>
        </form>
        <form method="get" style="margin-bottom:15px;">
            <input name="q" value="{search}" placeholder="Search ticket, note, or status..." style="width:100%; max-width:400px;">
        </form>
        <p>
            <a href="/check-all" class="btn">Check All Tickets Now</a>
            <a href="/email-report" class="btn">Email Report Now</a>
        </p>
        <p style="color:#94a3b8; font-size:14px;">Scheduled checks: {times} (set under Settings). Tickets stay until an admin deletes them.</p>
        <table>
            <tr><th>Ticket</th><th>Note</th><th>Added By</th><th>Last Checked</th><th>Days Open</th><th>Status</th><th>Actions</th></tr>
            {rows}
        </table>
    '''
    return Response(page('811 Portal', body, session.get('user')), mimetype='text/html')

@app.route('/details/<int:tid>')
@login_required
def details(tid):
    if not DATABASE_URL:
        return redirect('/')
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT number, note, status, last_checked, details FROM tickets WHERE id=%s", (tid,))
    row = c.fetchone()
    conn.close()
    if not row:
        return redirect('/')
    body = f'''
        <p><a href="/">← Back</a></p>
        <h2>Ticket {row['number']}</h2>
        <p><strong>Note:</strong> {row['note'] or '—'}</p>
        <p><strong>Status:</strong> {row['status'] or '—'}</p>
        <p><strong>Last Checked:</strong> {row['last_checked'] or 'Never'}</p>
        <h3>Full Dig LOGiX Response</h3>
        <pre>{row['details'] or 'No details yet. Run a check first.'}</pre>
    '''
    return Response(page(f"Ticket {row['number']}", body, session.get('user')), mimetype='text/html')

@app.route('/add', methods=['POST'])
@login_required
def add():
    number = request.form.get('number', '').strip()
    note = request.form.get('note', '').strip()
    if number and DATABASE_URL:
        conn = get_db()
        c = conn.cursor()
        try:
            c.execute("INSERT INTO tickets (number, note, added_by, created_at) VALUES (%s, %s, %s, %s)",
                      (number, note, session.get('user'), now_eastern()))
            conn.commit()
        except:
            pass
        conn.close()
    return redirect('/')

@app.route('/check/<int:tid>')
@login_required
def check_one(tid):
    if not DATABASE_URL:
        return redirect('/')
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT number FROM tickets WHERE id=%s", (tid,))
    row = c.fetchone()
    if row:
        status, details = check_diglogix(row['number'])
        now = now_eastern()
        c.execute("UPDATE tickets SET last_checked=%s, status=%s, details=%s WHERE id=%s",
                  (now, status, details, tid))
        conn.commit()
    conn.close()
    return redirect('/')

@app.route('/check-all')
@login_required
def check_all():
    if not DATABASE_URL:
        return redirect('/')
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT id, number FROM tickets")
    for row in c.fetchall():
        status, details = check_diglogix(row['number'])
        now = now_eastern()
        c.execute("UPDATE tickets SET last_checked=%s, status=%s, details=%s WHERE id=%s",
                  (now, status, details, row['id']))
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
            Tickets stay in the queue until an admin deletes them.<br>
            For automatic 3× daily checks, use a free cron service to hit your site’s /check-all and /email-report URLs at the times you set.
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
        if username and password and DATABASE_URL:
            conn = get_db()
            c = conn.cursor()
            c.execute("INSERT INTO users VALUES (%s, %s) ON CONFLICT (username) DO UPDATE SET password=EXCLUDED.password", (username, password))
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
    if username != 'admin' and DATABASE_URL:
        conn = get_db()
        c = conn.cursor()
        c.execute("DELETE FROM users WHERE username=%s", (username,))
        conn.commit()
        conn.close()
    return redirect('/users')

@app.route('/delete/<int:tid>')
@login_required
def delete(tid):
    if DATABASE_URL:
        conn = get_db()
        c = conn.cursor()
        c.execute("DELETE FROM tickets WHERE id=%s", (tid,))
        conn.commit()
        conn.close()
    return redirect('/')

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))
