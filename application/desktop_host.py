"""Private loopback service owned by the native window; no browser launch."""
from contextlib import contextmanager
import copy
import secrets
import threading
import time
import urllib.request

from live_safety import publication_readiness
from _version import __version__ as _APP_VERSION  # single source: engine/_version.py
from auto_trader import Blocked


class PublicationSource:
    def __init__(self, server):
        self.server = server

    def capture(self):
        snapshot, gate = self.server._capture_publication()
        return snapshot

    def valid(self, snapshot):
        return self.server._finish_publication(snapshot, self.server._publication_gate(snapshot))['ready']

    @contextmanager
    def guard(self, snapshot):
        server = self.server
        with server.state_lock:
            current = server.state
            keys = ('last_success_monotonic', 'quote_time_utc', 'symbol',
                    'feed_generation', 'account', 'signals')
            expected = {k: copy.deepcopy(snapshot.get(k)) for k in keys}
            expected_vote = copy.deepcopy(snapshot.get('diag', {}).get('final_vote'))
            def still_ready():
                return (server.state is current and not server._server_stop.is_set()
                    and publication_readiness(current, max_age=max(server.SCAN_INTERVAL*3, 15))['ready']
                    and all(current.get(k) == expected[k] for k in keys)
                    and current.get('diag', {}).get('final_vote') == expected_vote)
            if not still_ready():
                raise Blocked('Analysis changed or became stale before submission')
            yield still_ready


def safe_token_equal(left, right):
    # compare_digest(str, str) rejects non-ASCII. Malformed request data is a
    # denied request, not an uncaught 500/error-log amplification path.
    if not isinstance(left, str) or not isinstance(right, str):
        return False
    try:
        return secrets.compare_digest(left.encode('ascii'), right.encode('ascii'))
    except UnicodeEncodeError:
        return False


class DesktopHost:
    def __init__(self, server, status):
        from werkzeug.serving import make_server
        from flask import request, jsonify, make_response, redirect
        self.server, self.status = server, status
        self.secret = secrets.token_urlsafe(32)
        # Round 76: three separate values for three separate jobs. `secret`
        # is the process-internal health-check credential and never leaves
        # the process. `bootstrap_code` travels once in the launch URL and
        # is single-use. `session_secret` is what the browser actually
        # holds as its cookie after the exchange — previously the URL token
        # WAS the session cookie for the process's whole lifetime.
        self.bootstrap_code = secrets.token_urlsafe(32)
        self.session_secret = secrets.token_urlsafe(32)
        self._bootstrap_used = False
        # Round 77: the single-use check-and-set runs under a lock (the
        # server is threaded) and the code expires — Round 76 left it
        # valid for the whole process lifetime.
        self._bootstrap_lock = threading.Lock()
        self._bootstrap_created = time.monotonic()
        self.BOOTSTRAP_TTL_SECONDS = 900
        self.http = None
        self.thread = None
        self.started = False
        app = server.app
        @app.get('/desktop/health')
        def health():
            return jsonify(app='BTCUSD Desktop', version=_APP_VERSION)
        @app.get('/desktop/execution-status')
        def execution_status():
            return jsonify(self.status())
        @app.get('/desktop/bootstrap/<token>')
        def bootstrap(token):
            with self._bootstrap_lock:
                expired = (time.monotonic() - self._bootstrap_created
                           > self.BOOTSTRAP_TTL_SECONDS)
                if self._bootstrap_used or expired \
                        or not safe_token_equal(token, self.bootstrap_code):
                    return 'Forbidden', 403
                self._bootstrap_used = True
            response = make_response(redirect('/workspace'))
            response.set_cookie('btcusd_desktop', self.session_secret, httponly=True, samesite='Strict', path='/')
            response.headers['Cache-Control'] = 'no-store'
            return response
        def gate():
            if request.host != self.authority:
                return 'Invalid host', 403
            origin = request.headers.get('Origin')
            if origin and origin != self.origin:
                return 'Invalid origin', 403
            if request.path.startswith('/desktop/bootstrap/'):
                return None
            cookie = request.cookies.get('btcusd_desktop', '')
            private_health = (request.path == '/desktop/health'
                and safe_token_equal(request.headers.get('X-Desktop-Secret', ''), self.secret))
            if not private_health and not safe_token_equal(cookie, self.session_secret):
                return 'This service belongs to the desktop app', 403
            return None
        app.before_request_funcs.setdefault(None, []).insert(0, gate)
        @app.after_request
        def execution_banner(response):
            # Small read-only banner, no JS bridge on the dashboard. Configuration
            # and stop are native menu actions, not exposed HTTP mutations.
            if request.path == '/api/system/status' and response.status_code == 200:
                payload = response.get_json()
                execution = self.status()
                payload.update(mode='DEMO AUTO / RESEARCH', execution_enabled=execution['armed'],
                               desktop_execution=execution,
                               disclaimer='Research plus opt-in DEMO execution only; not financial advice. Real accounts blocked.')
                payload['protections'] = [x for x in payload.get('protections', [])
                    if x not in {'No automatic order execution', 'Daily and portfolio risk limits'}]
                payload['protections'] += ['Demo-only native opt-in execution',
                    'Persistent demo daily equity, reserved-risk and trade-count caps',
                    'Paper portfolio controls are separate from broker positions']
                response.set_data(__import__('json').dumps(payload, allow_nan=False))
            if request.path == '/' and response.status_code == 200:
                body = response.get_data(as_text=True).replace('Deterministic analysis. No automatic order execution.', 'Research dashboard. Optional DEMO execution is controlled by the native Auto Trader menu.')
                banner = '''<div style="position:relative;z-index:1;background:#122c3c;color:white;padding:9px 16px;font:14px Arial"><b>BTCUSD Desktop · DEMO execution only</b> — Auto Trader menu: Configure / Stop / Status. Closing this window stops new entries; positions remain in MT5. <span id="desktopExecutionState" role="status"></span></div><script>(()=>{let busy=false,receipt=null;const el=document.getElementById('desktopExecutionState');const unknown=()=>{el.textContent=' | Execution status unavailable — use native Status/Stop; existing positions remain in MT5'};async function poll(){if(busy)return;busy=true;const start=performance.now(),c=new AbortController(),timer=setTimeout(()=>c.abort(),7000);try{const r=await fetch('/desktop/execution-status',{cache:'no-store',signal:c.signal});if(!r.ok)throw Error('unavailable');const s=await r.json();if(!s||typeof s.armed!=='boolean'||(s.reason!=null&&typeof s.reason!=='string'))throw Error('invalid status');receipt=start;if(performance.now()-receipt>10000){unknown();return}el.textContent=' | '+(s.armed===true?'ARMED — DEMO':'DISARMED')+': '+(s.reason||'No reason supplied')}catch(e){receipt=null;unknown()}finally{clearTimeout(timer);busy=false}}unknown();poll();setInterval(poll,3000);setInterval(()=>{if(receipt!==null&&performance.now()-receipt>10000)unknown()},1000)})()</script>'''
                import re
                response.set_data(re.sub(r'(<body\b[^>]*>)', lambda m:m.group(1)+banner, body, count=1, flags=re.I))
            if request.path.startswith('/desktop/'):
                response.headers['Cache-Control'] = 'no-store'
                response.headers['Referrer-Policy'] = 'no-referrer'
            return response
        try:
            self.http = make_server('127.0.0.1', 0, app, threaded=True)
        except Exception:
            app.before_request_funcs[None].remove(gate)
            raise
        self.authority = f'127.0.0.1:{self.http.server_port}'
        self.origin = f'http://{self.authority}'
        self.url = self.origin + '/desktop/bootstrap/' + self.bootstrap_code

    def start(self):
        if self.started:
            raise RuntimeError('Desktop host already started')
        self.started = True
        # A failure to start scanner workers never opens a browser/error page.
        try:
            self.server._web_workers.start()
            self.thread = threading.Thread(target=self.http.serve_forever, name='desktop-http', daemon=True)
            self.thread.start()
            request = urllib.request.Request(self.origin+'/desktop/health', headers={'X-Desktop-Secret':self.secret})
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(request, timeout=5) as response:
                if response.status != 200:
                    raise RuntimeError('Desktop server health check failed')
        except BaseException as primary:
            try:self.close()
            except BaseException as cleanup:primary.add_note('Desktop cleanup: '+str(cleanup)[:250])
            raise

    def close(self):
        failures = []
        if self.thread and self.thread.is_alive():
            try:self.http.shutdown()
            except Exception as exc:failures.append('HTTP shutdown: '+str(exc))
            try:
                self.thread.join(10)
                if self.thread.is_alive():failures.append('Desktop HTTP worker did not exit')
            except Exception as exc:failures.append('HTTP join: '+str(exc))
        if self.http:
            try:self.http.server_close()
            except Exception as exc:failures.append('HTTP socket close: '+str(exc))
        if self.started:
            try:
                result = self.server._web_workers.stop()
                if result is False:failures.append('Scanner workers did not stop')
            except Exception as exc:failures.append('Scanner stop: '+str(exc))
        self.started = False
        if failures:
            raise RuntimeError('; '.join(failures))
