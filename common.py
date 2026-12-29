"""Shared utilities for WinDesk (Python -I safe)."""
import contextlib
import hashlib
import importlib.util
import json
import ntpath
import os
import posixpath
import re
import sys
import tempfile
from pathlib import Path

VERSION = '3.0.0'


def load_module(bundle_dir, name):
    """Load a sibling module safely even when Python runs with -I."""
    if name in sys.modules:
        return sys.modules[name]
    path = Path(bundle_dir) / (name + '.py')
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(',', ':'))


def put(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(dump(value).encode('utf-8'))
        f.flush()
    os.replace(f.name, path)


def load(path):
    return json.loads(Path(path).read_bytes())


def scrub(s):
    s = re.sub(r'\x1b\[[0-9;?]*[A-Za-z]', '', str(s))
    s = re.sub(
        r'(?i)(bearer\s+|(?:api[_-]?key|password|secret|access_token|authorization)\s*["\']?\s*[:=]\s*["\']?)([^\s",}]+)',
        r'\1[redacted]',
        s,
    )
    s = re.sub(
        r'(?i)((?<![a-z0-9])sk-[\w-]{8,}|gh[pousr]_[\w-]{12,}|github_pat_[\w-]{12,}|https?://[^\s/]+:[^\s/@]+@)',
        '[redacted]',
        s,
    )
    s = re.sub(
        r'-----BEGIN [^\r\n]*PRIVATE KEY-----[\s\S]*?(?:-----END [^\r\n]*PRIVATE KEY-----|$)',
        '[redacted]',
        s,
    )
    return s


def has_secret(s):
    text = str(s or '')
    return scrub(text) != re.sub(r'\x1b\[[0-9;?]*[A-Za-z]', '', text)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(262144), b''):
            h.update(chunk)
    return h.hexdigest()


@contextlib.contextmanager
def file_lock(path):
    """Cross-platform exclusive file lock (POSIX fcntl / Windows msvcrt)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open('a+b') as f:
        if os.name == 'nt':
            import msvcrt
            f.seek(0)
            if not f.read(1):
                f.write(b'0')
                f.flush()
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                with contextlib.suppress(OSError):
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                yield
            finally:
                with contextlib.suppress(OSError):
                    fcntl.flock(f, fcntl.LOCK_UN)


def validate_windows_path(s, allow_root=False):
    s = ntpath.normpath(str(s or '').strip())
    check(
        bool(re.fullmatch(r'[a-zA-Z]:\\[^:*?"<>|\x00-\x1f]*', s))
        and not any(x.endswith((' ', '.')) for x in s.split('\\')),
        '请填写 Windows 本地绝对路径',
    )
    if not allow_root:
        check(len(s) > 3, '不能使用盘符根目录')
    return s


def validate_posix_path(s, allow_root=False):
    raw = str(s or '').strip()
    check(bool(raw) and '\x00' not in raw and not re.search(r'[\x01-\x1f]', raw), '路径格式无效')
    check(raw.startswith('/'), '请填写 Linux/macOS 绝对路径')
    norm = posixpath.normpath(raw)
    if not allow_root:
        check(norm != '/', '不能使用根目录 /')
    return norm


def validate_relative_subpath(rel, os_type='posix'):
    raw = str(rel or '').strip()
    check(bool(raw) and '\x00' not in raw, '相对路径为空或非法')
    if os_type == 'windows':
        check(not raw.startswith(('\\', '/')) and ':' not in raw, '不允许绝对路径')
        parts = [p for p in re.split(r'[\\/]+', raw) if p]
    else:
        check(not raw.startswith('/'), '不允许绝对路径')
        parts = [p for p in raw.split('/') if p]
    check(bool(parts) and all(p not in ('.', '..') for p in parts), '不允许路径越界')
    return ('\\' if os_type == 'windows' else '/').join(parts)


def is_within_root(target, root, os_type='posix'):
    if os_type == 'windows':
        t = ntpath.normpath(target).casefold().rstrip('\\')
        r = ntpath.normpath(root).casefold().rstrip('\\')
        return t == r or t.startswith(r + '\\')
    t = posixpath.normpath(target).rstrip('/') or '/'
    r = posixpath.normpath(root).rstrip('/') or '/'
    return t == r or t.startswith(r + '/')
