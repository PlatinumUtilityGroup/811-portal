from flask import Flask, render_template, request, redirect, url_for, session, flash
import sqlite3
import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from playwright.sync_api import sync_playwright
from functools import wraps

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'change-this-in-production-811-portal')
DB = 'tickets.db'

# Simple staff login (change these)
STAFF_USERS = {
    'admin': 'admin123',
    'office': 'office123',
    'field': 'field123',
}

# Email settings — set these via environment variables or edit here
SMTP_HOST = os.environ.get('SMTP_HOST', 'smtp.gmail.com')
SMTP_PORT = int(os.environ.get('SMTP_PORT', '587'))
SMTP_USER = os.environ.get('SMTP_USER', '')          # your email
SMTP_PASS = os.environ.get('SMTP_PASS', '')          # app password
REPORT_TO = os.environ.get('REPORT_TO', '')          # comma-separated recipients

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
                  details TEXT,
                  pending_count INTEGER DEFAULT 0,
                  clear_count INTEGER DEFAULT 0)''')
    conn.commit()
    conn.close()

init_db()

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def build_report():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT number, note, last_checked, status, pending_count FROM tickets ORDER BY number")
    rows = c.fetchall()
    conn.close()

    if not rows:
        return "No tickets in the portal."

    lines = ["811 Ticket Status Report", "=" * 40, ""]
    pending_total = 0
    for number, note, checked, status, pending in rows:
        note = note or "—"
        checked = checked or "Never"
        status = status or "Not checked"
        pending_total += pending or 0
        lines.append(f"Ticket: {number}")
        lines.append(f"  Note: {note}")
        lines.append(f"  Status: {status}")
        lines.append(f"  Last checked: {checked}")
        lines.append("")

    lines.append(f"Summary: {len(rows)} tickets | {pending_total} utilities still pending")
    return "\n".join(lines)

def send_report_email():
    if not SMTP_USER or not SMTP_PASS or not REPORT_TO:
        return False, "Email not configured. Set SMTP_USER, SMTP_PASS, and REPORT_TO."

    body = build_report()
    recipients = [e.strip() for e in REPORT_TO.split(',') if e.strip()]

    msg = MIMEMultipart()
    msg['From'] = SMTP_USER
    msg['To'] = ', '.join(recipients)
    msg['Subject'] = f"811 Ticket Status Report — {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    msg.attach(MIMEText(body, 'plain'))

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            server.sendmail(SMTP_USER, recipients, msg.as_string())
        return True, f"Report emailed to {', '.join(recipients)}"
    except Exception as e:
        return False, f"Email failed: {str(e)}"

def check_ticket(ticket_number):
    """Check Dig LOGiX via Playwright"""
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
            clearish = text.count('No conflict') + text.count('Marked') + text.count('10') + text.count('20')

            if 'Error' in text or 'not found' in text.lower() or len(text) < 100:
                status = 'Not Found / Error'
            elif pending > 0:
                status = f'Pending ({pending} still open)'
            else:
                status = 'All Clear / Responded'

            return status, text, pending, clearish
    except Exception as e:
        return f'Error: {str(e)[:80]}', '', 0, 0

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = request.form.get('username', '').strip()
        pw = request.form.get('password', '')
        if STAFF_USERS.get(user) == pw:
            session['user'] = user
            return redirect(url_for('index'))
        flash('Invalid login')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/')
@login_required
def index():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT id, number, note, added_by, last_checked, status, pending_count FROM tickets ORDER BY id DESC")
    tickets = c.fetchall()
    conn.close()
    return render_template('index.html', tickets=tickets, user=session.get('user'))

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
            flash(f'Ticket {number} added')
        except sqlite3.IntegrityError:
            flash('Ticket already exists')
        conn.close()
    return redirect(url_for('index'))

@app.route('/check/<int:tid>')
@login_required
def check_one(tid):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT number FROM tickets WHERE id=?", (tid,))
    row = c.fetchone()
    if row:
        number = row[0]
        status, details, pending, clearish = check_ticket(number)
        now = datetime.now().strftime('%Y-%m-%d %H:%M')
        c.execute("""UPDATE tickets SET last_checked=?, status=?, details=?,
                     pending_count=?, clear_count=? WHERE id=?""",
                  (now, status, details, pending, clearish, tid))
        conn.commit()
        flash(f'Checked {number}: {status}')
    conn.close()
    return redirect(url_for('index'))

@app.route('/check-all')
@login_required
def check_all():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT id, number FROM tickets")
    rows = c.fetchall()
    for tid, number in rows:
        status, details, pending, clearish = check_ticket(number)
        now = datetime.now().strftime('%Y-%m-%d %H:%M')
        c.execute("""UPDATE tickets SET last_checked=?, status=?, details=?,
                     pending_count=?, clear_count=? WHERE id=?""",
                  (now, status, details, pending, clearish, tid))
    conn.commit()
    conn.close()
    flash(f'Checked {len(rows)} tickets')
    return redirect(url_for('index'))

@app.route('/email-report')
@login_required
def email_report():
    ok, msg = send_report_email()
    flash(msg)
    return redirect(url_for('index'))

@app.route('/details/<int:tid>')
@login_required
def details(tid):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT number, note, details, last_checked, status FROM tickets WHERE id=?", (tid,))
    row = c.fetchone()
    conn.close()
    if not row:
        return redirect(url_for('index'))
    return render_template('details.html', ticket=row)

@app.route('/delete/<int:tid>')
@login_required
def delete(tid):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("DELETE FROM tickets WHERE id=?", (tid,))
    conn.commit()
    conn.close()
    flash('Ticket removed')
    return redirect(url_for('index'))

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)
