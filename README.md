# 811 Ticket Portal — Staff Website

A simple shared portal where staff can add the 811/Dig LOGiX ticket numbers they own, check status, and email a report.

## Quick local run
```bash
pip install -r requirements.txt
playwright install chromium
python app.py
```
Open http://localhost:5000

## Deploy as a website (recommended options)

### 1. Railway / Render / Fly.io (easiest)
- Push the folder to a GitHub repo
- Connect the repo to Railway, Render, or Fly.io
- Set environment variables:
  - `SECRET_KEY` = any long random string
  - `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `REPORT_TO` (optional, for emails)
- They will give you a public URL like `https://your-portal.up.railway.app`

### 2. Docker (any VPS or cloud)
```bash
docker build -t 811-portal .
docker run -p 5000:5000 \
  -e SECRET_KEY=your-secret \
  -e SMTP_USER=you@email.com \
  -e SMTP_PASS=app-password \
  -e REPORT_TO=office@company.com \
  811-portal
```

### 3. PythonAnywhere / a small VPS
Upload the files, install requirements, run with gunicorn, and put it behind a domain or subdomain.

## Staff logins (change these in app.py)
- admin / admin123
- office / office123
- field / field123

## Automatic checks + email
Once hosted, use a cron job, Railway cron, or an external scheduler to hit:
- `https://your-site.com/check-all` (needs auth or make an internal token)
- `https://your-site.com/email-report`

Or run a small background worker that calls the check function 3× a day.

## Notes
- Checks use Playwright to open Dig LOGiX (no public API).
- Keep the site behind a login (already built-in).
- Change the default passwords before giving it to staff.
