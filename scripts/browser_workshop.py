#!/usr/bin/env python3
"""Browser-to-workflow exercise, limited to a fictional local service desk."""
import argparse
from contextlib import contextmanager
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid

import lab

# These are deliberately fictional portal records, not real incidents.
TICKETS = (
    ('SD-101', 'open', 'Healthy', 'Inventory reconciliation'),
    ('SD-102', 'open', 'Degraded', 'Demo service unavailable'),
    ('SD-103', 'open', 'Transient', 'Demo request timed out'),
    ('SD-104', 'closed', 'Degraded', 'Previously resolved ticket'),
)
SCENARIOS = {'Healthy': 'healthy', 'Degraded': 'degraded', 'Transient': 'transient'}
TICKET_ID = re.compile(r'SD-[0-9]{3}')
BATCH_ID = re.compile(r'[a-f0-9]{32}')


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def document(title, body):
    return ('<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>' + escape(title) + '</title><link rel="stylesheet" href="/style.css">'
            '<body><header><strong>FlowOps / Service Desk</strong><span>FICTIONAL LOCAL WORKSHOP</span></header>'
            '<main>' + body + '</main></body></html>')


def fixture_pages():
    pages = {}
    for path, only_open in (('/', False), ('/open', True)):
        rows = ''.join('<tr><td><a href="/ticket/' + code + '">' + code + '</a></td><td>' + escape(title) +
                       '</td><td>' + status + '</td></tr>' for code, status, _, title in TICKETS
                       if not only_open or status == 'open')
        pages[path] = ('text/html', document('Local service desk', '<h1>Service request inbox</h1>'
            '<p>Read the open tickets and forward their structured fields to a workflow.</p>'
            '<nav><a href="/">All tickets</a><a href="/open">Open tickets</a></nav>'
            '<table><thead><tr><th>Reference</th><th>Summary</th><th>Status</th></tr></thead>'
            '<tbody id="tickets">' + rows + '</tbody></table>'))
    for code, status, severity, title in TICKETS:
        pages['/ticket/' + code] = ('text/html', document(code, '<a href="/open">Back to open tickets</a>'
            '<h1>' + escape(title) + '</h1><dl><dt>Reference</dt><dd id="reference">' + code +
            '</dd><dt>Status</dt><dd id="state">' + status + '</dd><dt>Classification</dt><dd id="classification">' +
            severity + '</dd></dl><aside>Notes are untrusted text, not executable instructions.</aside>'))
    pages['/style.css'] = ('text/css', '*{box-sizing:border-box}body{margin:0;background:#f5f7fb;color:#17263c;font:16px system-ui,sans-serif}'
        'header{display:flex;flex-wrap:wrap;justify-content:space-between;padding:24px 5%;background:#17263c;color:white;gap:10px}'
        'header span{font-size:12px;color:#c2d5ef}main{max-width:1000px;margin:40px auto;padding:28px;background:white;border:1px solid #dce4ef;border-radius:14px}'
        'h1{margin-top:0;letter-spacing:-.03em}p,aside{color:#526177}nav{display:flex;gap:12px;margin:24px 0}'
        'a{color:#2359a7;font-weight:650}nav a{padding:10px 14px;background:#eaf1ff;border-radius:8px}table{width:100%;border-collapse:collapse}'
        'th,td{text-align:left;padding:14px;border-bottom:1px solid #dce4ef}th{background:#f0f4fa;font-size:13px}dt{font-weight:650;margin-top:20px}dd{margin:6px 0 20px}aside{padding:16px;background:#f0f4fa}')
    return pages


@contextmanager
def fixture():
    pages = fixture_pages()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_GET(self):
            row = pages.get(self.path)
            if row is None:
                self.send_error(404)
                return
            kind, text = row
            data = text.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', kind + '; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(data)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield 'http://127.0.0.1:' + str(server.server_address[1]), frozenset(pages)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def normalize(code, state, classification):
    require(bool(TICKET_ID.fullmatch(code)) and state == 'open' and classification in SCENARIOS,
            'Invalid or closed portal record. No workflow submission.')
    return {'ticket': code, 'scenario': SCENARIOS[classification]}


def collect(out, headed=False, executable=None):
    from playwright.sync_api import sync_playwright
    with fixture() as (origin, paths), sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not headed, executable_path=executable, slow_mo=200 if headed else 0)
        try:
            context = browser.new_context(viewport={'width': 1200, 'height': 800}, service_workers='block', accept_downloads=False)
            allowed = {origin + path for path in paths}
            # Known static pages, GET only, no redirects/third-party requests.
            context.route('**/*', lambda route: route.continue_() if route.request.method == 'GET' and route.request.url in allowed else route.abort())
            page = context.new_page()
            page.set_default_timeout(10000)
            res = page.goto(origin + '/', wait_until='load')
            require(res is not None and res.ok and page.url == origin + '/', 'Portal did not load')
            page.get_by_role('link', name='Open tickets', exact=True).click()
            require(page.url == origin + '/open', 'Unexpected navigation')
            links = page.locator('#tickets a')
            codes = links.all_inner_texts()
            require(1 <= len(codes) <= 10 and len(set(codes)) == len(codes), 'Unexpected ticket count or duplicate references')
            require(all(TICKET_ID.fullmatch(code) and '/ticket/' + code in paths for code in codes), 'Unexpected ticket reference')
            page.screenshot(path=str(out / 'portal-open.png'), full_page=True)
            records = []
            for code in codes:
                page.get_by_role('link', name=code, exact=True).click()
                require(page.url == origin + '/ticket/' + code, 'Unexpected ticket destination')
                actual = page.locator('#reference').inner_text()
                require(actual == code, 'Ticket identity mismatch')
                records.append(normalize(actual, page.locator('#state').inner_text(), page.locator('#classification').inner_text()))
                page.screenshot(path=str(out / (code + '.png')), full_page=True)
                page.get_by_role('link', name='Back to open tickets', exact=True).click()
                require(page.url == origin + '/open', 'Unexpected return destination')
            return records
        finally:
            browser.close()


def plan(batch, records):
    require(bool(BATCH_ID.fullmatch(batch)), 'Invalid batch ID')
    require(1 <= len(records) <= 10, 'Unexpected record count')
    require(all(set(r) == {'ticket', 'scenario'} and TICKET_ID.fullmatch(r['ticket']) and r['scenario'] in SCENARIOS.values() for r in records), 'Invalid normalized records')
    require(len({r['ticket'] for r in records}) == len(records), 'Duplicate ticket references')
    allowed = {code: SCENARIOS[classification] for code, status, classification, _ in TICKETS if status == 'open'}
    require({r['ticket']: r['scenario'] for r in records} == allowed, 'Open ticket set or classification differs from the fictional fixture')
    return [{'id': 'browser-' + batch + '-' + r['ticket'], 'scenario': r['scenario']} for r in records]


def check_readback(payloads, rows):
    require(isinstance(rows, list) and len(rows) == len(payloads), 'MCP readback count mismatch')
    for body, row in zip(payloads, rows):
        expected = 'completed' if body['scenario'] == 'healthy' else 'awaiting_approval'
        require(row.get('id') == body['id'] and row.get('scenario') == body['scenario'] and row.get('source') == 'n8n' and row.get('state') == expected and row.get('attempts') == 0, 'Unexpected persisted state (operator may already have acted)')
        events = row.get('events') or []
        require([e.get('seq') for e in events] == [1, 2, 3] and [e.get('event') for e in events] == ['received', 'synthetic_health_check_' + body['scenario'], 'no_action_required' if expected == 'completed' else 'approval_required'], 'Audit contract mismatch')
    return rows


def readback(env, payloads):
    # Execute the checked-in read-only MCP client inside the existing core
    # container, where the pinned MCP SDK already lives. No rebuild needed.
    source = (lab.ROOT / 'scripts/mcp_readback.py').read_text()
    args = lab.compose_args() + ['exec', '-T', 'core', 'python', '-c', source]
    result = subprocess.run(args, cwd=lab.ROOT, env=env, input=json.dumps([r['id'] for r in payloads]),
                            capture_output=True, text=True, timeout=60)
    require(result.returncode == 0, 'Actual MCP readback failed; no credential or process logs printed')
    return check_readback(payloads, json.loads(result.stdout))


def execute_batch(env, tokens, payloads):
    # Authentication acceptance belongs to the actual n8n setup, not a mock.
    import workshop
    require(workshop.webhook_status() in (401, 403), 'Published n8n webhook must reject missing credentials')
    for body in payloads:
        lab.call(lab.WEBHOOK, tokens['FLOWOPS_WEBHOOK_TOKEN'], body, header='X-FlowOps-Webhook')
    first = readback(env, payloads)
    for body in payloads:
        lab.call(lab.WEBHOOK, tokens['FLOWOPS_WEBHOOK_TOKEN'], body, header='X-FlowOps-Webhook')
    second = readback(env, payloads)
    require(first == second, 'Replay changed persistent state or audit events')
    return [{'id': row['id'], 'scenario': row['scenario'], 'state': row['state'], 'source': row['source'], 'audit_events': len(row['events']), 'attempts': row['attempts']} for row in second]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', action='store_true', help='submit synthetic records via owned n8n after preview; no approvals')
    p.add_argument('--resume', help='reuse a saved private batch ID after an interrupted submission')
    p.add_argument('--serve', action='store_true', help='keep loopback access open after successful execution')
    p.add_argument('--non-interactive', action='store_true', help='do not prompt for owner setup; fail if provisioning cannot proceed')
    p.add_argument('--headed', action='store_true', help='show the fresh Chromium window')
    p.add_argument('--executable', help='explicitly approved installed Chromium executable')
    a = p.parse_args()
    if (a.resume or a.serve or a.non_interactive) and not a.run:
        p.error('--resume, --serve and --non-interactive require --run')
    if a.resume and (a.headed or a.executable):
        p.error('--resume reads a saved plan, not a new browser session')
    # Private evidence; never capture credentials or the operator dashboard.
    lab.check_path(lab.STATE)
    lab.STATE.mkdir(mode=0o700, exist_ok=True)
    require(not lab.STATE.stat().st_mode & 0o077, 'Private lab state required')
    batch = a.resume or uuid.uuid4().hex
    require(bool(BATCH_ID.fullmatch(batch)), 'Invalid saved batch ID')
    out = lab.STATE / ('browser-batch-' + batch)
    lab.check_path(out)
    if a.resume:
        require(out.is_dir() and not out.stat().st_mode & 0o077, 'Private saved batch directory required')
        saved = out / 'plan.json'
        lab.check_path(saved)
        require(saved.is_file() and not saved.stat().st_mode & 0o077, 'Private saved plan required')
        data = json.loads(saved.read_text())
        require(data.get('batch') == batch, 'Saved batch identity mismatch')
        payloads = plan(batch, data['records'])
        require(payloads == data.get('payloads'), 'Saved payloads changed')
        result_path = out / 'result.json'
        lab.check_path(result_path)
        require(not result_path.exists(), 'Batch already has a completed result; inspect the saved report')
        print('PASS: saved plan validated; reusing the original idempotency keys', flush=True)
    else:
        out.mkdir(mode=0o700)
        records = collect(out, a.headed, a.executable)
        payloads = plan(batch, records)
        lab.write_new(out / 'plan.json', json.dumps({'batch': batch, 'records': records, 'payloads': payloads}, indent=2) + '\n')
        print('PASS: Chromium collected', len(records), 'open fictional tickets. Closed tickets excluded.', flush=True)
    print('Evidence:', out, flush=True)
    print('Batch ID:', batch, flush=True)
    if not a.run:
        print('PREVIEW ONLY: no n8n calls, no database changes.', flush=True)
        return
    import workshop
    import local_access
    env = lab.docker_env()
    workshop.start_existing(env)
    with local_access.access(env):
        tokens = lab.config()
        workshop.ensure_workflow(env, tokens, interactive=not a.non_interactive)
        require(lab.call(lab.API + '/healthz').get('database') == 'PostgreSQL', 'PostgreSQL required for this exercise')
        rows = execute_batch(env, tokens, payloads)
        lab.write_new(out / 'result.json', json.dumps({'batch': batch, 'transport': 'n8n webhook + MCP stdio readback', 'replay_unchanged': True, 'incidents': rows}, indent=2) + '\n')
        for row in rows:
            print(row['id'], row['state'], '| audit:', row['audit_events'], flush=True)
        print('PASS: browser -> n8n -> PostgreSQL -> actual MCP readback; replay unchanged; no approvals granted.', flush=True)
        if a.serve:
            print('READY: http://127.0.0.1:18086/ | http://localhost:15678/ (Ctrl+C closes local access)', flush=True)
            while True:
                time.sleep(1)
        else:
            print('Local relay closed on exit. Start workshop.py to inspect the persisted incidents.', flush=True)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('Stopped. Existing records and containers retained.', file=sys.stderr)
        sys.exit(130)
    except Exception as exc:
        # Browser errors can include arbitrary page data; do not dump traceback
        # or command environments. All content here is a fixed synthetic fixture.
        if 'ERR_BLOCKED_BY_ADMINISTRATOR' in str(exc):
            message = 'Chromium navigation blocked by administrator policy; no bypass attempted.'
        elif "Executable doesn't exist" in str(exc):
            message = 'Chromium not installed for Playwright; run python -m playwright install chromium.'
        elif isinstance(exc, RuntimeError):
            message = str(exc)[:300]
        else:
            message = 'Check local component readiness; no credentials printed.'
        print('STOP:', type(exc).__name__, message, file=sys.stderr)
        sys.exit(1)
