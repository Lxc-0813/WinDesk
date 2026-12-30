"""Authorized local IPC between Session 0 WinDesk service and Session 1 desktop agent.

Windows uses a local-only Named Pipe (PIPE_REJECT_REMOTE_CLIENTS + SDDL DACL restricted to
current user, SYSTEM, and Administrators). POSIX uses a 0600 AF_UNIX stream socket so tests
and CI on macOS/Linux exercise the exact same HMAC-SHA256 + anti-replay protocol.
"""
import contextlib
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import socket
import struct
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))

MAX_FRAME_BYTES = 12 * 1024 * 1024
DEFAULT_MAX_SKEW = 30.0
PROTO_VERSION = 1


def default_pipe_name(tag='default'):
    safe = re.sub(r'[^A-Za-z0-9_.-]+', '_', str(tag or 'default'))[:48]
    if os.name == 'nt':
        return rf'\\.\pipe\WinDeskPreview.DesktopAgent.{safe}'
    return str(Path.home() / '.local' / 'share' / 'windesk-preview' / f'desktop-agent-{safe}.sock')


def ensure_ipc_key(state_dir):
    """Create or load the 32-byte HMAC secret shared strictly between Session 0 and Session 1."""
    d = Path(state_dir)
    d.mkdir(parents=True, exist_ok=True)
    key_path = d / 'ipc.key'
    if key_path.is_file():
        raw = key_path.read_bytes().strip()
        if len(raw) >= 32:
            return raw
    key = secrets.token_hex(32).encode('ascii')
    tmp = d / ('ipc.key.' + secrets.token_hex(4) + '.tmp')
    tmp.write_bytes(key)
    os.replace(tmp, key_path)
    with contextlib.suppress(OSError):
        os.chmod(key_path, 0o600)
    return key


def _canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def sign_envelope(key, op, params=None, src_session=0, req_id=None):
    body = dict(
        v=PROTO_VERSION,
        id=req_id or secrets.token_hex(8),
        ts=time.time(),
        nonce=secrets.token_hex(8),
        src_session=int(src_session),
        op=str(op),
        params=params if isinstance(params, dict) else {},
    )
    sig = hmac.new(key, _canonical(body), hashlib.sha256).hexdigest()
    body['sig'] = sig
    return body


def verify_envelope(key, env, seen_nonces=None, max_skew=DEFAULT_MAX_SKEW):
    if not isinstance(env, dict):
        raise PermissionError('IPC 消息格式无效')
    if env.get('v') != PROTO_VERSION:
        raise PermissionError('IPC 协议版本不匹配')
    sig = env.get('sig')
    if not isinstance(sig, str) or not sig:
        raise PermissionError('IPC 缺少签名')
    ts = env.get('ts')
    if not isinstance(ts, (int, float)) or abs(time.time() - float(ts)) > max_skew:
        raise PermissionError('IPC 请求已过期或时钟偏差过大')
    nonce = env.get('nonce')
    if not isinstance(nonce, str) or len(nonce) < 8:
        raise PermissionError('IPC 缺少有效 nonce')
    body = {k: v for k, v in env.items() if k != 'sig'}
    expected = hmac.new(key, _canonical(body), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        raise PermissionError('IPC 签名校验失败')
    if seen_nonces is not None:
        now = time.time()
        cutoff = now - (max_skew * 2)
        stale = [k for k, v in seen_nonces.items() if v < cutoff]
        for k in stale:
            seen_nonces.pop(k, None)
        if nonce in seen_nonces:
            raise PermissionError('IPC 检测到重放请求')
        seen_nonces[nonce] = now
    return body


def sign_response(key, req_id, payload):
    body = dict(v=PROTO_VERSION, id=str(req_id or ''), ts=time.time(), payload=payload)
    body['sig'] = hmac.new(key, _canonical(body), hashlib.sha256).hexdigest()
    return body


def verify_response(key, env, expected_id=None, max_skew=DEFAULT_MAX_SKEW):
    if not isinstance(env, dict) or env.get('v') != PROTO_VERSION:
        raise PermissionError('IPC 响应格式无效')
    sig = env.get('sig')
    if not isinstance(sig, str) or not sig:
        raise PermissionError('IPC 响应缺少签名')
    ts = env.get('ts')
    if not isinstance(ts, (int, float)) or abs(time.time() - float(ts)) > max_skew:
        raise PermissionError('IPC 响应已过期')
    body = {k: v for k, v in env.items() if k != 'sig'}
    expected = hmac.new(key, _canonical(body), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        raise PermissionError('IPC 响应签名校验失败')
    if expected_id is not None and env.get('id') != expected_id:
        raise PermissionError('IPC 响应编号不匹配')
    return env.get('payload')


def _pack_frame(obj):
    raw = json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    if len(raw) > MAX_FRAME_BYTES:
        raise ValueError('IPC 数据帧超过 12 MiB 上限')
    return struct.pack('>I', len(raw)) + raw


def _recv_exact(read_fn, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = read_fn(n - len(buf))
        if not chunk:
            raise ConnectionError('IPC 连接已关闭')
        buf.extend(chunk)
    return bytes(buf)


def _read_frame(read_fn):
    header = _recv_exact(read_fn, 4)
    (length,) = struct.unpack('>I', header)
    if length == 0 or length > MAX_FRAME_BYTES:
        raise ValueError('IPC 数据帧长度非法')
    raw = _recv_exact(read_fn, length)
    return json.loads(raw.decode('utf-8'))


def _is_pipe(endpoint):
    return os.name == 'nt' and str(endpoint).startswith('\\\\.\\pipe\\')


if os.name == 'nt':
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    _advapi32 = ctypes.WinDLL('advapi32', use_last_error=True)

    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    PIPE_ACCESS_DUPLEX = 0x00000003
    PIPE_TYPE_BYTE = 0x00000000
    PIPE_READMODE_BYTE = 0x00000000
    PIPE_WAIT = 0x00000000
    PIPE_REJECT_REMOTE_CLIENTS = 0x00000008
    PIPE_UNLIMITED_INSTANCES = 255
    ERROR_PIPE_CONNECTED = 535
    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    OPEN_EXISTING = 3
    TOKEN_QUERY = 0x0008
    TokenUser = 1
    SDDL_REVISION_1 = 1

    class SECURITY_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ('nLength', wintypes.DWORD),
            ('lpSecurityDescriptor', ctypes.c_void_p),
            ('bInheritHandle', wintypes.BOOL),
        ]

    class _SID_AND_ATTRIBUTES(ctypes.Structure):
        _fields_ = [('Sid', ctypes.c_void_p), ('Attributes', wintypes.DWORD)]

    class _TOKEN_USER(ctypes.Structure):
        _fields_ = [('User', _SID_AND_ATTRIBUTES)]

    _kernel32.CreateNamedPipeW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
        wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(SECURITY_ATTRIBUTES),
    ]
    _kernel32.CreateNamedPipeW.restype = wintypes.HANDLE
    _kernel32.ConnectNamedPipe.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    _kernel32.ConnectNamedPipe.restype = wintypes.BOOL
    _kernel32.DisconnectNamedPipe.argtypes = [wintypes.HANDLE]
    _kernel32.DisconnectNamedPipe.restype = wintypes.BOOL
    _kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    _kernel32.CreateFileW.restype = wintypes.HANDLE
    _kernel32.WaitNamedPipeW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]
    _kernel32.WaitNamedPipeW.restype = wintypes.BOOL
    _kernel32.ReadFile.argtypes = [
        wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
    ]
    _kernel32.ReadFile.restype = wintypes.BOOL
    _kernel32.WriteFile.argtypes = [
        wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
    ]
    _kernel32.WriteFile.restype = wintypes.BOOL
    _kernel32.FlushFileBuffers.argtypes = [wintypes.HANDLE]
    _kernel32.FlushFileBuffers.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.GetCurrentProcess.argtypes = []
    _kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p
    _advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    _advapi32.OpenProcessToken.restype = wintypes.BOOL
    _advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
    ]
    _advapi32.GetTokenInformation.restype = wintypes.BOOL
    _advapi32.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    _advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
    _advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.ULONG),
    ]
    _advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = wintypes.BOOL

    def _current_user_sid_string():
        tok = wintypes.HANDLE()
        if not _advapi32.OpenProcessToken(_kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(tok)):
            return None
        try:
            needed = wintypes.DWORD(0)
            _advapi32.GetTokenInformation(tok, TokenUser, None, 0, ctypes.byref(needed))
            if needed.value == 0:
                return None
            buf = ctypes.create_string_buffer(needed.value)
            if not _advapi32.GetTokenInformation(tok, TokenUser, buf, needed.value, ctypes.byref(needed)):
                return None
            tu = ctypes.cast(buf, ctypes.POINTER(_TOKEN_USER)).contents
            sptr = wintypes.LPWSTR()
            if not _advapi32.ConvertSidToStringSidW(tu.User.Sid, ctypes.byref(sptr)):
                return None
            try:
                return sptr.value
            finally:
                _kernel32.LocalFree(sptr)
        finally:
            _kernel32.CloseHandle(tok)

    def _current_appcontainer_sid_string():
        tok = wintypes.HANDLE()
        if not _advapi32.OpenProcessToken(_kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(tok)):
            return None
        try:
            is_ac = wintypes.DWORD(0)
            needed = wintypes.DWORD(0)
            if not _advapi32.GetTokenInformation(tok, 29, ctypes.byref(is_ac), 4, ctypes.byref(needed)) or not is_ac.value:
                return None
            _advapi32.GetTokenInformation(tok, 31, None, 0, ctypes.byref(needed))
            if needed.value == 0:
                return None
            buf = ctypes.create_string_buffer(needed.value)
            if not _advapi32.GetTokenInformation(tok, 31, buf, needed.value, ctypes.byref(needed)):
                return None
            sid_ptr = ctypes.c_void_p.from_buffer(buf)
            if not sid_ptr.value:
                return None
            sptr = wintypes.LPWSTR()
            if not _advapi32.ConvertSidToStringSidW(sid_ptr, ctypes.byref(sptr)):
                return None
            try:
                return sptr.value
            finally:
                _kernel32.LocalFree(sptr)
        finally:
            _kernel32.CloseHandle(tok)

    def _build_pipe_security():
        sid = _current_user_sid_string()
        owner_ace = f'(A;;GA;;;{sid})' if sid else '(A;;GA;;;OW)'
        ac_sid = _current_appcontainer_sid_string()
        ac_ace = f'(A;;GA;;;{ac_sid})' if ac_sid else ''
        sddl = f'D:P{owner_ace}{ac_ace}(A;;GA;;;SY)(A;;GA;;;BA)'
        sd = ctypes.c_void_p()
        if not _advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, SDDL_REVISION_1, ctypes.byref(sd), None):
            return None, None
        sa = SECURITY_ATTRIBUTES()
        sa.nLength = ctypes.sizeof(SECURITY_ATTRIBUTES)
        sa.lpSecurityDescriptor = sd.value
        sa.bInheritHandle = False
        return sa, sd

    def _pipe_read(handle, n):
        buf = ctypes.create_string_buffer(n)
        read = wintypes.DWORD(0)
        ok = _kernel32.ReadFile(handle, buf, n, ctypes.byref(read), None)
        if not ok or read.value == 0:
            return b''
        return buf.raw[:read.value]

    def _pipe_write_all(handle, data):
        view = memoryview(data)
        sent = 0
        while sent < len(data):
            chunk = bytes(view[sent:])
            written = wintypes.DWORD(0)
            if not _kernel32.WriteFile(handle, chunk, len(chunk), ctypes.byref(written), None):
                raise ConnectionError(f'Named Pipe 写入失败 ({ctypes.get_last_error()})')
            sent += written.value
        _kernel32.FlushFileBuffers(handle)


class LocalIPCServer:
    """Single-protocol authorized IPC server over Win32 Named Pipe or POSIX AF_UNIX socket."""

    def __init__(self, endpoint, key, handler, max_skew=DEFAULT_MAX_SKEW):
        self.endpoint = str(endpoint)
        self.key = bytes(key)
        self.handler = handler
        self.max_skew = max_skew
        self._stop = threading.Event()
        self._seen = {}
        self._lock = threading.Lock()
        self._sock = None
        self._thread = None
        self._ready = threading.Event()

    def _handle_message(self, req_env):
        req_id = req_env.get('id', '') if isinstance(req_env, dict) else ''
        try:
            with self._lock:
                body = verify_envelope(self.key, req_env, self._seen, self.max_skew)
            result = self.handler(body['op'], body.get('params') or {})
            return sign_response(self.key, body['id'], result)
        except Exception as exc:
            return sign_response(self.key, req_id, dict(error=str(exc)[:500], auth_error=isinstance(exc, PermissionError)))

    def start(self, daemon=True):
        self._thread = threading.Thread(target=self.serve_forever, daemon=daemon)
        self._thread.start()
        self._ready.wait(timeout=5.0)
        return self

    def serve_forever(self):
        if _is_pipe(self.endpoint):
            self._serve_pipe()
        else:
            self._serve_unix()

    def _serve_pipe(self):
        sa, sd = _build_pipe_security()
        try:
            while not self._stop.is_set():
                sa_ptr = ctypes.byref(sa) if sa is not None else None
                h = _kernel32.CreateNamedPipeW(
                    self.endpoint,
                    PIPE_ACCESS_DUPLEX,
                    PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS,
                    PIPE_UNLIMITED_INSTANCES,
                    65536,
                    65536,
                    5000,
                    sa_ptr,
                )
                if h == INVALID_HANDLE_VALUE or not h:
                    self._ready.set()
                    time.sleep(0.05)
                    continue
                self._ready.set()
                connected = _kernel32.ConnectNamedPipe(h, None)
                if not connected and ctypes.get_last_error() != ERROR_PIPE_CONNECTED:
                    _kernel32.CloseHandle(h)
                    continue
                if self._stop.is_set():
                    _kernel32.DisconnectNamedPipe(h)
                    _kernel32.CloseHandle(h)
                    break
                threading.Thread(target=self._serve_pipe_client, args=(h,), daemon=True).start()
        finally:
            if sd is not None and sd.value:
                _kernel32.LocalFree(sd)

    def _serve_pipe_client(self, handle):
        try:
            req = _read_frame(lambda n: _pipe_read(handle, n))
            resp = self._handle_message(req)
            _pipe_write_all(handle, _pack_frame(resp))
        except (OSError, ValueError, ConnectionError):
            pass
        finally:
            with contextlib.suppress(Exception):
                _kernel32.DisconnectNamedPipe(handle)
                _kernel32.CloseHandle(handle)

    def _serve_unix(self):
        p = Path(self.endpoint)
        p.parent.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError):
            p.unlink()
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(self.endpoint)
        with contextlib.suppress(OSError):
            os.chmod(self.endpoint, 0o600)
        srv.listen(16)
        srv.settimeout(0.25)
        self._sock = srv
        self._ready.set()
        try:
            while not self._stop.is_set():
                try:
                    conn, _ = srv.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                threading.Thread(target=self._serve_unix_client, args=(conn,), daemon=True).start()
        finally:
            with contextlib.suppress(OSError):
                srv.close()
            with contextlib.suppress(OSError):
                p.unlink()

    def _serve_unix_client(self, conn):
        try:
            conn.settimeout(15.0)
            req = _read_frame(conn.recv)
            resp = self._handle_message(req)
            conn.sendall(_pack_frame(resp))
        except (OSError, ValueError, ConnectionError):
            pass
        finally:
            with contextlib.suppress(OSError):
                conn.close()

    def stop(self):
        self._stop.set()
        if _is_pipe(self.endpoint):
            with contextlib.suppress(Exception):
                h = _kernel32.CreateFileW(self.endpoint, GENERIC_READ | GENERIC_WRITE, 0, None, OPEN_EXISTING, 0, None)
                if h and h != INVALID_HANDLE_VALUE:
                    _kernel32.CloseHandle(h)
        elif self._sock:
            with contextlib.suppress(OSError):
                self._sock.close()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)


def ipc_call(endpoint, key, op, params=None, timeout=20.0, src_session=0):
    """Send a signed request over the local IPC channel and verify the signed response."""
    env = sign_envelope(key, op, params, src_session=src_session)
    return ipc_send_raw(endpoint, key, env, timeout=timeout)


def ipc_send_raw(endpoint, key, env, timeout=20.0):
    frame = _pack_frame(env)
    expected_id = env.get('id') if isinstance(env, dict) else None
    if _is_pipe(endpoint):
        deadline = time.monotonic() + timeout
        handle = None
        while time.monotonic() < deadline:
            h = _kernel32.CreateFileW(endpoint, GENERIC_READ | GENERIC_WRITE, 0, None, OPEN_EXISTING, 0, None)
            if h is not None and h != INVALID_HANDLE_VALUE:
                handle = h
                break
            _kernel32.WaitNamedPipeW(endpoint, 250)
            time.sleep(0.05)
        if not handle:
            raise ConnectionError('无法连接 Session 1 桌面代理（Named Pipe 未就绪）')
        try:
            _pipe_write_all(handle, frame)
            resp = _read_frame(lambda n: _pipe_read(handle, n))
        finally:
            _kernel32.CloseHandle(handle)
    else:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(timeout)
            conn.connect(endpoint)
            conn.sendall(frame)
            resp = _read_frame(conn.recv)
    payload = verify_response(key, resp, expected_id=expected_id)
    if isinstance(payload, dict) and payload.get('error'):
        if payload.get('auth_error'):
            raise PermissionError(payload['error'])
        raise RuntimeError(payload['error'])
    return payload
