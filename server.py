#!/usr/bin/env python3
"""Кинопульт: раздаёт страницу и кэширует ответы API на диске.

Запуск: python3 server.py  (порт 8765)
Один кэш на все устройства в доме: что раз загрузилось на телевизоре или ноутбуке,
второй раз дневной лимит API не тратит.
"""
import hashlib, json, os, ssl, threading, time, urllib.error, urllib.parse, urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(ROOT, '.cache')
PORT = 8765
os.makedirs(CACHE, exist_ok=True)

# сколько хранить ответ, секунд
TTL = {
    'api.poiskkino.dev': 24 * 3600,
    'kinopoiskapiunofficial.tech': 24 * 3600,
    'www.omdbapi.com': 14 * 86400,
    'api.themoviedb.org': 6 * 3600,
}
# пауза между запросами к одному сайту (лимит poiskkino — 5 в секунду)
GAP = {'api.poiskkino.dev': 0.22, 'kinopoiskapiunofficial.tech': 0.06}
KEYS = {}
try:
    with open(os.path.join(ROOT, 'keys.json')) as f:
        KEYS = json.load(f)
except Exception:
    print('Нет keys.json — запросы к API не будут работать')

def ssl_ctx():
    for f in ('/etc/ssl/cert.pem',):
        if os.path.exists(f):
            return ssl.create_default_context(cafile=f)
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()
CTX = ssl_ctx()

locks, last = {}, {}
glock = threading.Lock()
def wait_turn(host):
    gap = GAP.get(host)
    if not gap:
        return
    with glock:
        lk = locks.setdefault(host, threading.Lock())
    with lk:
        d = last.get(host, 0) + gap - time.time()
        if d > 0:
            time.sleep(d)
        last[host] = time.time()

def fetch(url, hdrs, host):
    wait_turn(host)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=hdrs), timeout=20, context=CTX) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, (e.read() or b'{}')

def with_param(url, name, value):
    sep = '&' if '?' in url else '?'
    return f'{url}{sep}{name}={urllib.parse.quote(value)}'

def upstream(url, host):
    """Подставляет ключ сервиса; для poiskkino перебирает запасные ключи."""
    hdrs = {'User-Agent': 'kinopult/1.0', 'Accept': 'application/json'}
    if host == 'api.themoviedb.org':
        return fetch(with_param(url, 'api_key', KEYS.get('TMDB_KEY', '')), hdrs, host)
    if host == 'www.omdbapi.com':
        return fetch(with_param(url, 'apikey', KEYS.get('OMDB_KEY', '')), hdrs, host)
    if host == 'kinopoiskapiunofficial.tech':
        return fetch(url, dict(hdrs, **{'X-API-KEY': KEYS.get('KPU_KEY', '')}), host)
    code, body = 500, b'{"error":"no keys"}'
    for k in [x.strip() for x in KEYS.get('KP_KEYS', '').split(',') if x.strip()]:
        for attempt in range(3):
            code, body = fetch(url, dict(hdrs, **{'X-API-KEY': k}), host)
            if code == 429 and attempt < 2:
                time.sleep(0.4)
                continue
            break
        if code not in (401, 403, 429):
            break
    return code, body

class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def log_message(self, fmt, *args):
        pass

    def end_headers(self):
        if not self.path.startswith('/proxy'):
            self.send_header('Cache-Control', 'no-cache')
        super().end_headers()

    def do_GET(self):
        if self.path.startswith('/proxy'):
            return self.proxy()
        if self.path.startswith('/.') or self.path.endswith('.py') or 'keys.json' in self.path:
            return self.send_error(404)
        return super().do_GET()

    def reply(self, code, body, hit):
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Cache', 'HIT' if hit else 'MISS')
        self.end_headers()
        self.wfile.write(body)

    def proxy(self):
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        url = (q.get('u') or [''])[0]
        host = urllib.parse.urlsplit(url).hostname or ''
        if not url.startswith('https://') or host not in TTL:
            return self.reply(400, b'{"error":"host not allowed"}', False)
        fresh = (q.get('fresh') or [''])[0] == '1'
        key = hashlib.sha1(url.encode()).hexdigest()
        path = os.path.join(CACHE, key + '.json')
        if not fresh and os.path.exists(path) and time.time() - os.path.getmtime(path) < TTL[host]:
            with open(path, 'rb') as f:
                return self.reply(200, f.read(), True)
        try:
            code, body = upstream(url, host)
        except Exception as e:
            # нет сети — лучше отдать устаревший кэш, чем ничего
            if os.path.exists(path):
                with open(path, 'rb') as f:
                    return self.reply(200, f.read(), True)
            return self.reply(502, json.dumps({'error': str(e)}).encode(), False)
        if code == 200:
            tmp = path + '.tmp'
            with open(tmp, 'wb') as f:
                f.write(body)
            os.replace(tmp, path)
        self.reply(code, body, False)

if __name__ == '__main__':
    print(f'Кинопульт: http://0.0.0.0:{PORT}')
    ThreadingHTTPServer(('0.0.0.0', PORT), H).serve_forever()
