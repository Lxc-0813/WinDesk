"""WinDesk Mobile Companion HTTP + SSE server with pairing codes & SHA-256 Bearer tokens."""
import hashlib
import json
import os
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

_COMMON = sys.modules.get('common')


def _store_path(root):
    return Path(root) / 'windesk' / 'companion.json'


def _read_store(root):
    p = _store_path(root)
    if not p.is_file():
        return {'pair_code': None, 'devices': []}
    try:
        return json.loads(p.read_bytes())
    except (ValueError, OSError):
        return {'pair_code': None, 'devices': []}


def _write_store(root, data):
    p = _store_path(root)
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = p.with_suffix('.tmp')
    tmp.write_bytes(json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
    os.replace(tmp, p)
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass


def create_pair_code(root, ttl_seconds=300):
    code = f'{secrets.randbelow(1000000):06d}'
    store = _read_store(root)
    store['pair_code'] = dict(code_hash=hashlib.sha256(code.encode()).hexdigest(), expires=time.time() + ttl_seconds)
    _write_store(root, store)
    return dict(code=code, expires_in=ttl_seconds)


def exchange_pair_code(root, code, device_name='iPhone'):
    store = _read_store(root)
    pc = store.get('pair_code')
    if not pc or time.time() > pc.get('expires', 0):
        raise ValueError('配对码已过期，请在 Mac 上重新生成')
    if hashlib.sha256(str(code).strip().encode()).hexdigest() != pc.get('code_hash'):
        pc['attempts'] = pc.get('attempts',0)+1
        if pc['attempts']>=5:
            store['pair_code']=None
        _write_store(root,store)
        raise ValueError('配对码无效，连续错误五次后请重新启动预览')
    token = secrets.token_urlsafe(32)
    device_id = secrets.token_hex(6)
    store['pair_code'] = None
    store.setdefault('devices', []).append(dict(
        id=device_id,
        name=str(device_name or 'Mobile')[:64],
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        created_at=time.time(),
        last_seen=time.time(),
    ))
    _write_store(root, store)
    return dict(token=token, device_id=device_id)


def verify_token(root, auth_header):
    if not auth_header or not auth_header.startswith('Bearer '):
        return None
    raw = auth_header[7:].strip()
    if not raw:
        return None
    digest = hashlib.sha256(raw.encode()).hexdigest()
    store = _read_store(root)
    for dev in store.get('devices', []):
        if secrets.compare_digest(dev.get('token_hash', ''), digest):
            return dev['id']
    return None


def list_devices(root):
    store = _read_store(root)
    return dict(devices=[
        dict(id=d['id'], name=d['name'], created_at=d['created_at'], last_seen=d['last_seen'])
        for d in store.get('devices', [])
    ])


def revoke_device(root, device_id):
    store = _read_store(root)
    before = len(store.get('devices', []))
    store['devices'] = [d for d in store.get('devices', []) if d.get('id') != device_id]
    if len(store['devices']) == before:
        raise ValueError('未找到该设备')
    _write_store(root, store)
    return dict(ok=True, revoked=device_id)


def make_server(root, bind='127.0.0.1', port=0, tasks_fn=None, stop_fn=None):
    here = Path(__file__).resolve().parent
    web_html = here / 'mobile' / 'web' / 'index.html'
    if not web_html.is_file():
        web_html = here.parent / 'mobile' / 'web' / 'index.html'

    pair_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(10)

        def end_headers(self):
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Frame-Options','DENY')
            self.send_header('X-Content-Type-Options','nosniff')
            super().end_headers()

        def log_message(self, *_args):
            pass

        def _json(self, code, payload):
            body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_body(self):
            length = int(self.headers.get('Content-Length') or '0')
            if length <= 0:
                return {}
            if length > 4096:
                raise ValueError('Request too large')
            return json.loads(self.rfile.read(length).decode('utf-8'))

        def do_GET(self):
            if self.path == '/' and web_html.is_file():
                body = web_html.read_bytes()
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == '/api/v1/health':
                self._json(200, dict(ok=True, version='3.0.0'))
                return
            if not verify_token(root, self.headers.get('Authorization', '')):
                self._json(401, dict(error='Unauthorized'))
                return
            if self.path == '/api/v1/tasks':
                data = tasks_fn() if tasks_fn else dict(tasks=[], write_locks={})
                self._json(200, data)
                return
            self._json(404, dict(error='Not found'))

        def do_POST(self):
            if self.path == '/api/v1/pair':
                try:
                    req = self._read_body()
                    if not isinstance(req, dict):
                        raise ValueError("Invalid request")
                    with pair_lock:
                        res = exchange_pair_code(root, req.get('code', ''), req.get('device_name', 'Mobile'))
                    self._json(200, res)
                except ValueError as exc:
                    self._json(400, dict(error=str(exc)))
                return
            if not verify_token(root, self.headers.get('Authorization', '')):
                self._json(401, dict(error='Unauthorized'))
                return
            if self.path.startswith('/api/v1/tasks/') and self.path.endswith('/stop'):
                jid = self.path.split('/')[4]
                if not stop_fn:
                    self._json(403, dict(error='Read only'))
                    return
                res = stop_fn(jid)
                self._json(200, res)
                return
            self._json(404, dict(error='Not found'))

    return ThreadingHTTPServer((bind, port), Handler)
