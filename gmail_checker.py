import smtplib
import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from concurrent.futures import ThreadPoolExecutor, as_completed

PORT = 8090

# سيرفرات جوجل بالترتيب - نجرب كل واحد لو السابق فشل
GOOGLE_MX_SERVERS = [
    'aspmx.l.google.com',
    'alt1.aspmx.l.google.com',
    'alt2.aspmx.l.google.com',
]

# كودات SMTP اللي بتعني "غير موجود مؤكد"
NOT_FOUND_CODES = {550, 551, 552, 553, 554, 450, 451}

HTML = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Google Account Check</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: 'Segoe UI', Arial, sans-serif; background: #0f0f0f; color: #e0e0e0; min-height: 100vh; padding: 24px 16px; }
  h1 { text-align: center; color: #4ade80; font-size: 1.6rem; margin-bottom: 8px; }
  p.sub { text-align: center; color: #888; margin-bottom: 24px; font-size: 0.9rem; }
  .card { background: #1a1a1a; border: 1px solid #2a2a2a; border-radius: 12px; padding: 20px; max-width: 640px; margin: 0 auto 20px; }
  textarea { width: 100%; height: 160px; background: #111; color: #e0e0e0; border: 1px solid #333; border-radius: 8px; padding: 12px; font-size: 0.95rem; resize: vertical; direction: ltr; }
  button { width: 100%; padding: 13px; background: #4ade80; color: #000; font-weight: bold; font-size: 1rem; border: none; border-radius: 8px; cursor: pointer; margin-top: 12px; transition: background 0.2s; }
  button:hover { background: #22c55e; }
  button:disabled { background: #555; color: #888; cursor: not-allowed; }
  .stats { display: flex; gap: 8px; margin-bottom: 16px; flex-wrap: wrap; }
  .stat { flex: 1; min-width: 70px; text-align: center; padding: 10px 6px; border-radius: 8px; font-weight: bold; font-size: 0.9rem; }
  .stat.found    { background: #14532d; color: #4ade80; }
  .stat.notfound { background: #450a0a; color: #f87171; }
  .stat.unknown  { background: #1c1917; color: #fbbf24; }
  .stat.total    { background: #1e293b; color: #94a3b8; }
  .result-list { display: flex; flex-direction: column; gap: 6px; max-height: 420px; overflow-y: auto; }
  .item { display: flex; align-items: center; gap: 10px; padding: 9px 12px; border-radius: 8px; font-family: monospace; font-size: 0.9rem; direction: ltr; }
  .item.found    { background: #14532d22; border: 1px solid #14532d; }
  .item.notfound { background: #450a0a22; border: 1px solid #450a0a; }
  .item.unknown  { background: #1c191722; border: 1px solid #78350f; }
  .icon { font-size: 1.1rem; flex-shrink: 0; }
  .email-text { flex: 1; word-break: break-all; }
  .copy-btn { background: #2a2a2a; border: none; color: #aaa; padding: 4px 10px; border-radius: 5px; cursor: pointer; font-size: 0.75rem; flex-shrink: 0; }
  .copy-btn:hover { background: #3a3a3a; color: #fff; }
  .btns-row { display: flex; gap: 8px; margin-bottom: 10px; flex-wrap: wrap; }
  .copy-all { background: #1e293b; border: 1px solid #334155; color: #94a3b8; padding: 8px 14px; border-radius: 8px; cursor: pointer; font-size: 0.85rem; }
  .copy-all:hover { background: #334155; color: #fff; }
  #spinner { text-align: center; color: #4ade80; margin: 20px 0; display: none; }
  .progress { width: 100%; height: 4px; background: #222; border-radius: 2px; margin-top: 8px; overflow: hidden; }
  .progress-bar { height: 100%; background: #4ade80; width: 0%; transition: width 0.4s; }
  #speed-info { text-align: center; color: #555; font-size: 0.8rem; margin-top: 6px; }
  .legend { font-size: 0.75rem; color: #666; margin-top: 10px; text-align: center; }
</style>
</head>
<body>
<h1>&#128269; Google Account Check</h1>
<p class="sub">الصق الإيميلات (كل واحد في سطر) وهيظهرلك أيهم موجود وأيهم لأ</p>

<div class="card">
  <textarea id="emails" placeholder="example1@gmail.com&#10;example2@gmail.com&#10;example3@gmail.com"></textarea>
  <div class="progress"><div class="progress-bar" id="progressBar"></div></div>
  <p id="speed-info">دقة عالية: فحص على 3 سيرفرات لجوجل مع إعادة المحاولة</p>
  <button id="checkBtn" onclick="checkEmails()">&#128640; فحص الإيميلات</button>
</div>

<div id="spinner">&#9203; جاري الفحص بدقة عالية... قد يستغرق بعض الوقت</div>

<div class="card" id="resultsCard" style="display:none">
  <div class="stats" id="stats"></div>
  <div class="btns-row">
    <button class="copy-all" onclick="copyAll('found')">&#128203; نسخ الموجودة</button>
    <button class="copy-all" onclick="copyAll('notfound')">&#128203; نسخ الغير موجودة</button>
    <button class="copy-all" onclick="copyAll('unknown')">&#128203; نسخ الغير محددة</button>
  </div>
  <div class="result-list" id="resultList"></div>
  <p class="legend">✅ موجود مؤكد &nbsp;|&nbsp; ❌ غير موجود مؤكد &nbsp;|&nbsp; ⚠️ غير محدد (جوجل مش بيوضح)</p>
</div>

<script>
let allResults = [];

async function checkEmails() {
  const raw = document.getElementById('emails').value;
  const emails = raw.split('\\n').map(e => e.trim().toLowerCase()).filter(e => /^[^@]+@[^@]+\\.[^@]+$/.test(e));
  if (!emails.length) { alert('الصق إيميلات صحيحة أولاً'); return; }
  const btn = document.getElementById('checkBtn');
  btn.disabled = true;
  btn.textContent = 'جاري الفحص...';
  document.getElementById('spinner').style.display = 'block';
  document.getElementById('resultsCard').style.display = 'none';
  document.getElementById('progressBar').style.width = '5%';

  const progInterval = setInterval(() => {
    const bar = document.getElementById('progressBar');
    const cur = parseFloat(bar.style.width) || 5;
    if (cur < 90) bar.style.width = (cur + (90 - cur) * 0.08) + '%';
  }, 600);

  const start = Date.now();
  try {
    const res = await fetch('/check', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ emails })
    });
    clearInterval(progInterval);
    document.getElementById('progressBar').style.width = '100%';
    const data = await res.json();
    allResults = data.results;
    const elapsed = ((Date.now() - start) / 1000).toFixed(1);
    document.getElementById('speed-info').textContent = 'تم الفحص في ' + elapsed + ' ثانية (' + emails.length + ' إيميل)';
    renderResults(allResults);
  } catch(e) {
    clearInterval(progInterval);
    alert('حدث خطأ، حاول مرة تانية');
  } finally {
    btn.disabled = false;
    btn.textContent = '&#128640; فحص الإيميلات';
    document.getElementById('spinner').style.display = 'none';
  }
}

function renderResults(results) {
  const found    = results.filter(r => r.status === 'found');
  const notFound = results.filter(r => r.status === 'notfound');
  const unknown  = results.filter(r => r.status === 'unknown');

  document.getElementById('stats').innerHTML =
    '<div class="stat total">الإجمالي<br>' + results.length + '</div>' +
    '<div class="stat found">موجود<br>' + found.length + '</div>' +
    '<div class="stat notfound">غير موجود<br>' + notFound.length + '</div>' +
    '<div class="stat unknown">غير محدد<br>' + unknown.length + '</div>';

  const icons = { found: '✅', notfound: '❌', unknown: '⚠️' };
  const list = document.getElementById('resultList');
  list.innerHTML = results.map(r =>
    '<div class="item ' + r.status + '">' +
    '<span class="icon">' + icons[r.status] + '</span>' +
    '<span class="email-text">' + r.email + '</span>' +
    '<button class="copy-btn" onclick="navigator.clipboard.writeText(\\'' + r.email + '\\')">نسخ</button>' +
    '</div>'
  ).join('');
  document.getElementById('resultsCard').style.display = 'block';
}

function copyAll(type) {
  const emails = allResults.filter(r => r.status === type).map(r => r.email).join('\\n');
  if (!emails) { alert('مفيش نتايج من النوع ده'); return; }
  navigator.clipboard.writeText(emails).then(() => alert('تم النسخ! (' + emails.split('\\n').length + ' إيميل)'));
}
</script>
</body>
</html>"""


def smtp_check_one_server(email: str, mx_host: str, timeout: int = 8) -> str:
    """
    فحص إيميل على سيرفر معين.
    يرجع: 'found' | 'notfound' | 'unknown'
    """
    try:
        server = smtplib.SMTP(timeout=timeout)
        server.connect(mx_host, 25)
        server.ehlo('check.example.com')
        server.mail('verify@example.com')
        code, msg = server.rcpt(email)
        server.quit()

        if code == 250:
            return 'found'
        elif code in NOT_FOUND_CODES:
            return 'notfound'
        else:
            return 'unknown'

    except smtplib.SMTPRecipientsRefused as e:
        # جوجل رفض المستقبل صراحةً = غير موجود
        for code in e.recipients.values():
            smtp_code = code[0]
            if smtp_code in NOT_FOUND_CODES:
                return 'notfound'
        return 'unknown'

    except smtplib.SMTPConnectError:
        return 'unknown'
    except smtplib.SMTPServerDisconnected:
        return 'unknown'
    except TimeoutError:
        return 'unknown'
    except OSError:
        return 'unknown'
    except Exception:
        return 'unknown'


def smtp_check(email: str) -> dict:
    """
    فحص دقيق: جرب كل سيرفرات جوجل بالترتيب.
    لو نتيجة محددة (found/notfound) → ارجع على طول.
    لو كلهم unknown → ارجع unknown.
    """
    for mx in GOOGLE_MX_SERVERS:
        result = smtp_check_one_server(email, mx)
        if result != 'unknown':
            return {"email": email, "status": result}
        # استنى شوية قبل ما تجرب السيرفر الجاي
        time.sleep(0.3)

    return {"email": email, "status": "unknown"}


def check_batch(emails: list) -> list:
    """
    20 إيميل في نفس الوقت — توازن بين الدقة والسرعة
    """
    MAX_WORKERS = 20
    order = {e: i for i, e in enumerate(emails)}
    results = []

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_to_email = {executor.submit(smtp_check, email): email for email in emails}
        for future in as_completed(future_to_email):
            try:
                results.append(future.result())
            except Exception:
                email = future_to_email[future]
                results.append({"email": email, "status": "unknown"})

    results.sort(key=lambda r: order.get(r["email"], 0))
    return results


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        if self.path in ('/', '/index.html'):
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(HTML.encode('utf-8'))
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        if self.path == '/check':
            length = int(self.headers.get('Content-Length', 0))
            body = self.rfile.read(length)
            try:
                data = json.loads(body)
                emails = [e.strip().lower() for e in data.get('emails', []) if '@' in e][:200]
                results = check_batch(emails)
                response = json.dumps({"results": results}).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
                self.wfile.write(response)
            except Exception:
                self.send_response(500)
                self.end_headers()
                self.wfile.write(b'{"error":"server error"}')
        else:
            self.send_response(404)
            self.end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()


if __name__ == '__main__':
    print(f'✅ فاحص الجيميلات شغال على: http://0.0.0.0:{PORT}')
    print(f'🎯 الدقة: 3 سيرفرات جوجل + تمييز دقيق للنتايج')
    server = HTTPServer(('0.0.0.0', PORT), Handler)
    server.serve_forever()
