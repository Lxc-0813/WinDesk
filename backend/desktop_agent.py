"""Session 1 interactive desktop agent for WinDesk remote Computer Use.

Listens ONLY on an authorized local Named Pipe (Windows) or 0600 AF_UNIX socket (POSIX)
protected by HMAC-SHA256 + timestamp + nonce anti-replay. Never opens any TCP port.
"""
import argparse
import base64
import contextlib
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import automation
import desktop_browser
import desktop_ipc
import desktop_win32


class MockBackend:
    """Deterministic offline backend for CI and cross-platform tests."""

    def __init__(self):
        self.events = []
        self.url = 'about:blank'
        self.browser_open = False
        self.windows = [
            dict(hwnd=1001, title='WinDesk Demo Window', process='notepad.exe', x=100, y=80, width=800, height=600, minimized=False, active=True),
            dict(hwnd=1002, title='Microsoft Edge', process='msedge.exe', x=160, y=120, width=1024, height=720, minimized=False, active=False),
        ]

    def _png(self, width=64, height=48):
        rgb = bytes([24, 140, 128]) * (width * height)
        png = desktop_win32.encode_png(width, height, rgb)
        return dict(mime='image/png', width=width, height=height, sha256=hashlib.sha256(png).hexdigest(), image_b64=base64.b64encode(png).decode('ascii'))

    def health(self):
        return dict(ok=True, session_id=1, is_interactive=True, driver='mock', screen=dict(width=1920, height=1080), browser=self.browser_status())

    def list_windows(self):
        return dict(windows=list(self.windows))

    def focus_window(self, hwnd):
        for w in self.windows:
            w['active'] = (w['hwnd'] == int(hwnd))
        self.events.append(('focus_window', int(hwnd)))
        return dict(ok=True, hwnd=int(hwnd))

    def screenshot(self, hwnd=None, region=None, max_width=1440):
        return self._png(64, 48)

    def mouse_move(self, x, y):
        self.events.append(('mouse_move', int(x), int(y)))
        return dict(ok=True, x=int(x), y=int(y))

    def mouse_click(self, x, y, button='left', clicks=1):
        self.events.append(('mouse_click', int(x), int(y), button, int(clicks)))
        return dict(ok=True, x=int(x), y=int(y), button=button, clicks=int(clicks))

    def mouse_drag(self, x1, y1, x2, y2, button='left', steps=10):
        self.events.append(('mouse_drag', int(x1), int(y1), int(x2), int(y2)))
        return dict(ok=True)

    def mouse_scroll(self, x, y, dx=0, dy=0):
        self.events.append(('mouse_scroll', int(x), int(y), int(dx), int(dy)))
        return dict(ok=True)

    def key_type(self, text):
        self.events.append(('key_type', len(str(text))))
        return dict(ok=True, length=len(str(text)))

    def key_press(self, key):
        self.events.append(('key_press', str(key)))
        return dict(ok=True, key=str(key))

    def key_hotkey(self, keys):
        canonical = desktop_win32.normalize_hotkey(keys)
        self.events.append(('key_hotkey', canonical))
        return dict(ok=True, keys=canonical)

    def browser_status(self):
        return dict(available=True, executable='mock-browser', running=self.browser_open, port=0)

    def browser_open_url(self, url):
        self.browser_open = True
        self.url = url
        self.events.append(('browser_open', url))
        return dict(ok=True, url=url)

    def browser_tabs(self):
        return dict(tabs=[dict(id='tab-1', title='Mock Page', url=self.url)] if self.browser_open else [])

    def browser_snapshot(self):
        return dict(url=self.url, title='Mock Page', text='WinDesk Session 1 Mock Browser', elements=[dict(tag='button', text='Submit')])

    def browser_click(self, selector):
        self.events.append(('browser_click', str(selector)))
        return dict(ok=True, selector=str(selector))

    def browser_fill(self, selector, text):
        self.events.append(('browser_fill', str(selector), len(str(text))))
        return dict(ok=True, selector=str(selector), length=len(str(text)))

    def browser_press(self, key):
        self.events.append(('browser_press', str(key)))
        return dict(ok=True, key=str(key))

    def browser_screenshot(self):
        return self._png(64, 48)

    def browser_close(self):
        self.browser_open = False
        self.url = 'about:blank'
        return dict(ok=True)


class Win32Backend:
    """Real Windows Session 1 backend using native Win32 + loopback CDP browser."""

    def __init__(self, state_dir):
        self.state_dir = Path(state_dir)
        self.browser = desktop_browser.BrowserController(self.state_dir / 'browser-profile', self._load_policy)

    def _load_policy(self):
        p = self.state_dir / 'desktop_policy.json'
        if p.is_file():
            with contextlib.suppress(ValueError, OSError):
                return json.loads(p.read_bytes())
        return {}

    def health(self):
        sid = desktop_win32.get_current_session_id()
        return dict(
            ok=True,
            session_id=sid,
            is_interactive=(sid > 0),
            driver='win32',
            screen=desktop_win32.get_screen_metrics(),
            browser=self.browser.status(),
        )

    def list_windows(self):
        return dict(windows=desktop_win32.list_windows())

    def focus_window(self, hwnd):
        return desktop_win32.focus_window(hwnd)

    def screenshot(self, hwnd=None, region=None, max_width=1440):
        return desktop_win32.capture_screenshot(hwnd=hwnd, region=region, max_width=max_width)

    def mouse_move(self, x, y):
        return desktop_win32.mouse_move(x, y)

    def mouse_click(self, x, y, button='left', clicks=1):
        return desktop_win32.mouse_click(x, y, button=button, clicks=clicks)

    def mouse_drag(self, x1, y1, x2, y2, button='left', steps=10):
        return desktop_win32.mouse_drag(x1, y1, x2, y2, button=button, steps=steps)

    def mouse_scroll(self, x, y, dx=0, dy=0):
        return desktop_win32.mouse_scroll(x, y, dx=dx, dy=dy)

    def key_type(self, text):
        return desktop_win32.key_type(text)

    def key_press(self, key):
        return desktop_win32.key_press(key)

    def key_hotkey(self, keys):
        return desktop_win32.key_hotkey(keys)

    def browser_status(self):
        return self.browser.status()

    def browser_open_url(self, url):
        return self.browser.open_url(url)

    def browser_tabs(self):
        return self.browser.tabs()

    def browser_snapshot(self):
        return self.browser.snapshot()

    def browser_click(self, selector):
        return self.browser.click(selector)

    def browser_fill(self, selector, text):
        return self.browser.fill(selector, text)

    def browser_press(self, key):
        return self.browser.press(key)

    def browser_screenshot(self):
        return self.browser.screenshot()

    def browser_close(self):
        return self.browser.close()


class DesktopAgent:
    """Dispatches authenticated IPC commands to the active Session 1 backend."""

    def __init__(self, state_dir, endpoint, driver='auto'):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.endpoint = str(endpoint)
        self.key = desktop_ipc.ensure_ipc_key(self.state_dir)
        use_mock = driver == 'mock' or (driver == 'auto' and os.name != 'nt')
        self.driver = 'mock' if use_mock else 'win32'
        self.backend = MockBackend() if use_mock else Win32Backend(self.state_dir)
        self.stop_flag = threading.Event()
        self.server = desktop_ipc.LocalIPCServer(self.endpoint, self.key, self.dispatch)
        self._hb_stop = threading.Event()
        self._hb_thread = None

    def dispatch(self, op, p):
        p = p or {}
        if op == 'health':
            return self.backend.health()
        if op == 'stop':
            self.stop_flag.set()
            return dict(ok=True, stopped=True)
        if op == 'list_windows':
            return self.backend.list_windows()
        if op == 'focus_window':
            return self.backend.focus_window(p['hwnd'])
        if op == 'screenshot':
            return self.backend.screenshot(hwnd=p.get('hwnd'), region=p.get('region'), max_width=int(p.get('max_width') or 1440))
        if op == 'mouse_move':
            return self.backend.mouse_move(p['x'], p['y'])
        if op == 'mouse_click':
            return self.backend.mouse_click(p['x'], p['y'], p.get('button', 'left'), p.get('clicks', 1))
        if op == 'mouse_drag':
            return self.backend.mouse_drag(p['x1'], p['y1'], p['x2'], p['y2'], p.get('button', 'left'), p.get('steps', 10))
        if op == 'mouse_scroll':
            return self.backend.mouse_scroll(p['x'], p['y'], p.get('dx', 0), p.get('dy', 0))
        if op == 'key_type':
            return self.backend.key_type(p.get('text', ''))
        if op == 'key_press':
            return self.backend.key_press(p['key'])
        if op == 'key_hotkey':
            return self.backend.key_hotkey(p['keys'])
        if op == 'browser_status':
            return self.backend.browser_status()
        if op in ('browser_open', 'browser_navigate'):
            return self.backend.browser_open_url(p['url'])
        if op == 'browser_tabs':
            return self.backend.browser_tabs()
        if op == 'browser_snapshot':
            return self.backend.browser_snapshot()
        if op == 'browser_click':
            return self.backend.browser_click(p['selector'])
        if op == 'browser_fill':
            return self.backend.browser_fill(p['selector'], p.get('text', ''))
        if op == 'browser_press':
            return self.backend.browser_press(p.get('key', 'Enter'))
        if op == 'browser_screenshot':
            return self.backend.browser_screenshot()
        if op == 'browser_close':
            return self.backend.browser_close()
        if op == 'computer_use_run':
            self.stop_flag.clear()
            steps = p.get('steps') or []
            results = []
            for idx, step in enumerate(steps, 1):
                if self.stop_flag.is_set():
                    results.append(dict(index=idx, op=step.get('op', ''), status='stopped'))
                    break
                sub_op = str(step.get('op') or '')
                if sub_op in ('computer_use_run', 'health', 'stop'):
                    raise ValueError(f'不允许在编排中嵌套操作: {sub_op}')
                res = self.dispatch(sub_op, step)
                results.append(dict(index=idx, op=sub_op, status='ok', result=res if sub_op != 'screenshot' else {'width': res.get('width'), 'height': res.get('height')}))
            out = dict(ok=True, steps=results)
            if p.get('capture_after', True):
                out['screenshot'] = self.backend.screenshot(max_width=int(p.get('max_width') or 1440))
            return out
        raise ValueError(f'不支持的桌面代理操作: {op}')

    def _heartbeat_loop(self):
        hb_path = self.state_dir / 'agent.heartbeat.json'
        while not self._hb_stop.is_set():
            with contextlib.suppress(OSError):
                payload = dict(
                    pid=os.getpid(),
                    session_id=desktop_win32.get_current_session_id() if self.driver == 'win32' else 1,
                    driver=self.driver,
                    pipe=self.endpoint,
                    beat=time.time(),
                )
                tmp = hb_path.with_suffix('.tmp')
                tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
                os.replace(tmp, hb_path)
            self._hb_stop.wait(2.0)

    def start(self):
        self.server.start(daemon=True)
        self._hb_thread = threading.Thread(target=self._heartbeat_loop, daemon=True)
        self._hb_thread.start()
        return self

    def stop(self):
        self._hb_stop.set()
        self.server.stop()
        with contextlib.suppress(Exception):
            self.backend.browser_close()


def main():
    parser = argparse.ArgumentParser(description='WinDesk Session 1 Desktop Agent')
    parser.add_argument('action', choices=['serve'])
    parser.add_argument('--state', default=str(Path(__file__).resolve().parent / 'state'))
    parser.add_argument('--pipe', default=desktop_ipc.default_pipe_name())
    parser.add_argument('--driver', choices=['auto', 'win32', 'mock'], default='auto')
    args = parser.parse_args()
    agent = DesktopAgent(args.state, args.pipe, driver=args.driver).start()
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        agent.stop()


if __name__ == '__main__':
    main()
