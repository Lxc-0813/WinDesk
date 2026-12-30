"""Session 1 isolated browser controller via stdlib loopback CDP (Edge/Chrome)."""
import base64
import contextlib
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent))
import automation


def find_browser():
    if os.name == 'nt':
        candidates = [
            r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
            r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
            r'C:\Program Files\Google\Chrome\Application\chrome.exe',
            r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
        ]
        for c in candidates:
            if Path(c).is_file():
                return c
    for name in ('msedge', 'google-chrome', 'chromium', 'chromium-browser'):
        found = shutil.which(name)
        if found:
            return found
    mac_chrome = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
    if Path(mac_chrome).is_file():
        return mac_chrome
    return None


class _CDPClient:
    """Minimal RFC 6455 loopback-only WebSocket client for Chrome DevTools Protocol."""

    def __init__(self, ws_url, timeout=10.0):
        parsed = urllib.parse.urlparse(ws_url)
        if parsed.scheme != 'ws' or parsed.hostname != '127.0.0.1':
            raise ValueError('CDP 仅允许连接本机 127.0.0.1 回环地址')
        self.port = parsed.port
        self.path = parsed.path or '/'
        if parsed.query:
            self.path += '?' + parsed.query
        self.sock = socket.create_connection(('127.0.0.1', self.port), timeout=timeout)
        self.sock.settimeout(timeout)
        self._id = 0
        self._handshake(parsed.netloc)

    def _handshake(self, host):
        key = base64.b64encode(secrets.token_bytes(16)).decode('ascii')
        req = (
            f'GET {self.path} HTTP/1.1\r\n'
            f'Host: {host}\r\n'
            'Upgrade: websocket\r\n'
            'Connection: Upgrade\r\n'
            f'Sec-WebSocket-Key: {key}\r\n'
            'Sec-WebSocket-Version: 13\r\n\r\n'
        )
        self.sock.sendall(req.encode('ascii'))
        resp = b''
        while b'\r\n\r\n' not in resp:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError('CDP WebSocket 握手中断')
            resp += chunk
        if b' 101 ' not in resp.split(b'\r\n', 1)[0]:
            raise ConnectionError('CDP WebSocket 握手被拒绝')

    def _send_frame(self, opcode, payload):
        mask = secrets.token_bytes(4)
        length = len(payload)
        header = bytearray([0x80 | opcode])
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack('>H', length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack('>Q', length))
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + mask + masked)

    def _recv_exact(self, n):
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError('CDP 连接已关闭')
            buf.extend(chunk)
        return bytes(buf)

    def _recv_message(self):
        while True:
            b1, b2 = self._recv_exact(2)
            opcode = b1 & 0x0F
            length = b2 & 0x7F
            if length == 126:
                (length,) = struct.unpack('>H', self._recv_exact(2))
            elif length == 127:
                (length,) = struct.unpack('>Q', self._recv_exact(8))
            payload = self._recv_exact(length)
            if opcode == 0x8:
                raise ConnectionError('CDP 已关闭连接')
            if opcode == 0x9:
                self._send_frame(0xA, payload)
                continue
            if opcode == 0x1:
                return json.loads(payload.decode('utf-8'))

    def send(self, method, params=None):
        self._id += 1
        req_id = self._id
        msg = json.dumps({'id': req_id, 'method': method, 'params': params or {}}).encode('utf-8')
        self._send_frame(0x1, msg)
        while True:
            reply = self._recv_message()
            if reply.get('id') == req_id:
                if 'error' in reply:
                    raise RuntimeError(str(reply['error'].get('message') or 'CDP 请求失败'))
                return reply.get('result') or {}

    def close(self):
        with contextlib.suppress(OSError):
            self.sock.close()


class BrowserController:
    """Manages an isolated WinDesk browser instance in Session 1 over loopback CDP."""

    def __init__(self, profile_dir, policy_fn):
        self.profile_dir = Path(profile_dir)
        self.policy_fn = policy_fn
        self.proc = None
        self.port = 0
        self.executable = find_browser()

    def _http_json(self, path):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f'http://127.0.0.1:{self.port}{path}', timeout=5) as resp:
            return json.loads(resp.read().decode('utf-8'))

    def _ensure_running(self):
        if self.proc and self.proc.poll() is None and self.port:
            return
        if not self.executable:
            raise RuntimeError('未检测到可用的 Edge 或 Chrome 浏览器')
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            self.port = s.getsockname()[1]
        args = [
            self.executable,
            f'--user-data-dir={self.profile_dir}',
            '--remote-debugging-address=127.0.0.1',
            f'--remote-debugging-port={self.port}',
            '--no-first-run',
            '--no-default-browser-check',
            'about:blank',
        ]
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 12.0
        while time.monotonic() < deadline:
            try:
                self._http_json('/json/version')
                return
            except Exception:
                time.sleep(0.2)
        self.close()
        raise RuntimeError('浏览器调试端口启动超时')

    def _target_ws(self):
        self._ensure_running()
        targets = [t for t in self._http_json('/json/list') if t.get('type') == 'page' and t.get('webSocketDebuggerUrl')]
        if not targets:
            raise RuntimeError('未找到可操作的浏览器标签页')
        return targets[0]['webSocketDebuggerUrl']

    def _with_cdp(self, fn):
        cdp = _CDPClient(self._target_ws())
        try:
            return fn(cdp)
        finally:
            cdp.close()

    def _check_url(self, url):
        policy = self.policy_fn() or {}
        automation.check_url_policy(url, policy)

    def status(self):
        running = bool(self.proc and self.proc.poll() is None)
        return dict(available=bool(self.executable), executable=self.executable or '', running=running, port=self.port if running else 0)

    def open_url(self, url):
        self._check_url(url)
        return self.navigate(url)

    def navigate(self, url):
        self._check_url(url)
        return self._with_cdp(lambda cdp: cdp.send('Page.navigate', {'url': url}))

    def tabs(self):
        if not (self.proc and self.proc.poll() is None):
            return dict(tabs=[])
        items = self._http_json('/json/list')
        return dict(tabs=[dict(id=t.get('id', ''), title=t.get('title', ''), url=t.get('url', '')) for t in items if t.get('type') == 'page'])

    def snapshot(self):
        js = (
            'JSON.stringify({url: location.href, title: document.title, '
            'text: (document.body ? document.body.innerText : "").slice(0, 8000), '
            'elements: Array.from(document.querySelectorAll("a,button,input,textarea,select")).slice(0, 40)'
            '.map(e => ({tag: e.tagName.toLowerCase(), text: (e.innerText||e.placeholder||e.name||"").slice(0,60)}))})'
        )
        res = self._with_cdp(lambda cdp: cdp.send('Runtime.evaluate', {'expression': js, 'returnByValue': True}))
        raw = (res.get('result') or {}).get('value') or '{}'
        return json.loads(raw)

    def click(self, selector):
        sel = json.dumps(str(selector))
        js = f'(() => {{ const el = document.querySelector({sel}); if (!el) throw new Error("selector not found"); el.click(); return true; }})()'
        return self._with_cdp(lambda cdp: cdp.send('Runtime.evaluate', {'expression': js, 'returnByValue': True}))

    def fill(self, selector, text):
        sel = json.dumps(str(selector))
        val = json.dumps(str(text))
        js = (
            f'(() => {{ const el = document.querySelector({sel}); if (!el) throw new Error("selector not found"); '
            f'el.focus(); el.value = {val}; el.dispatchEvent(new Event("input", {{bubbles:true}})); '
            f'el.dispatchEvent(new Event("change", {{bubbles:true}})); return true; }})()'
        )
        return self._with_cdp(lambda cdp: cdp.send('Runtime.evaluate', {'expression': js, 'returnByValue': True}))

    def press(self, key):
        k = str(key or 'Enter')
        return self._with_cdp(lambda cdp: cdp.send('Input.dispatchKeyEvent', {'type': 'keyDown', 'key': k}))

    def screenshot(self):
        res = self._with_cdp(lambda cdp: cdp.send('Page.captureScreenshot', {'format': 'png'}))
        b64 = res.get('data') or ''
        raw = base64.b64decode(b64) if b64 else b''
        return dict(mime='image/png', sha256=hashlib.sha256(raw).hexdigest(), image_b64=b64)

    def close(self):
        if self.proc and self.proc.poll() is None:
            with contextlib.suppress(OSError):
                self.proc.terminate()
            with contextlib.suppress(Exception):
                self.proc.wait(timeout=3)
        self.proc = None
        self.port = 0
        return dict(ok=True)
