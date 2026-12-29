"""File round-trip (upload/download with SHA-256), read-only browser & Git Diff."""
import base64
import hashlib
import mimetypes
import ntpath
import os
import posixpath
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

_COMMON = sys.modules.get('common')
TEXT_EXTS = {
    '.py', '.swift', '.js', '.ts', '.tsx', '.jsx', '.json', '.toml', '.yaml', '.yml',
    '.md', '.txt', '.sh', '.zsh', '.ps1', '.html', '.css', '.rs', '.go', '.java',
    '.c', '.h', '.cpp', '.hpp', '.sql', '.xml', '.csv', '.ini', '.cfg', '.gitignore',
}
IMAGE_EXTS = {'.png', '.jpg', '.jpeg', '.gif', '.webp'}
CHUNK_SIZE = 262144


def _scrub(s):
    if _COMMON:
        return _COMMON.scrub(s)
    s = re.sub(r'\x1b\[[0-9;?]*[A-Za-z]', '', str(s))
    s = re.sub(r'(?i)(bearer\s+|(?:api[_-]?key|password|secret|access_token|authorization)\s*["\']?\s*[:=]\s*["\']?)([^\s",}]+)', r'\1[redacted]', s)
    s = re.sub(r'(?i)(sk-[\w-]{8,}|gh[pousr]_[\w-]{12,}|github_pat_[\w-]{12,}|https?://[^\s/]+:[^\s/@]+@)', '[redacted]', s)
    return re.sub(r'-----BEGIN [^\r\n]*PRIVATE KEY-----[\s\S]*?(?:-----END [^\r\n]*PRIVATE KEY-----|$)', '[redacted]', s)


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(CHUNK_SIZE), b''):
            h.update(chunk)
    return h.hexdigest()


def _check_inside(target, root, os_type='posix'):
    if os_type == 'windows':
        t = ntpath.normpath(str(target)).casefold().rstrip('\\')
        r = ntpath.normpath(str(root)).casefold().rstrip('\\')
        if t != r and not t.startswith(r + '\\'):
            raise ValueError('路径超出项目根目录范围')
        return ntpath.normpath(str(target))
    t = Path(target).resolve()
    r = Path(root).resolve()
    if t != r and r not in t.parents:
        raise ValueError('路径超出项目根目录范围')
    return str(t)


def _transfer_path(root, transfer_id):
    d = Path(root) / 'windesk' / 'transfers'
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d / (transfer_id + '.json')


def _save_transfer(root, obj):
    p = _transfer_path(root, obj['id'])
    tmp = p.with_suffix('.tmp')
    tmp.write_bytes(__import__('json').dumps(obj, ensure_ascii=False).encode('utf-8'))
    os.replace(tmp, p)


def _unique_name(directory, filename):
    stem = Path(filename).stem
    suffix = Path(filename).suffix
    i = 1
    while True:
        cand = f'{stem}-{i}{suffix}'
        if not (Path(directory) / cand).exists():
            return cand
        i += 1


def upload_local(root, project_root, src_path, dest_subdir='', conflict='ask', transfer_id=''):
    """Upload (copy) a local Mac file into a project directory with conflict handling, progress & SHA-256."""
    src = Path(src_path).resolve(strict=True)
    if not src.is_file():
        raise ValueError('源文件不存在或不是普通文件')
    base = Path(project_root).resolve(strict=True)
    dest_dir = base / dest_subdir if dest_subdir else base
    dest_dir = Path(_check_inside(dest_dir, base))
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / src.name
    if target.exists():
        if conflict == 'ask':
            return dict(
                conflict=True,
                existing_path=str(target),
                suggested_name=_unique_name(dest_dir, src.name),
            )
        if conflict == 'skip':
            return dict(ok=True, skipped=True, path=str(target))
        if conflict == 'rename':
            target = dest_dir / _unique_name(dest_dir, src.name)
    tid = transfer_id or secrets.token_hex(8)
    cancel_flag = Path(root) / 'windesk' / 'transfers' / (tid + '.cancel')
    size = src.stat().st_size
    part = target.with_name(target.name + '.' + tid + '.part')
    rec = dict(id=tid, direction='upload', name=target.name, path=str(target), size=size, done=0, status='running', updated=time.time())
    _save_transfer(root, rec)
    h = hashlib.sha256()
    try:
        with open(src, 'rb') as fi, open(part, 'wb') as fo:
            while True:
                if cancel_flag.exists():
                    cancel_flag.unlink(missing_ok=True)
                    part.unlink(missing_ok=True)
                    rec.update(status='cancelled', updated=time.time())
                    _save_transfer(root, rec)
                    return dict(ok=False, cancelled=True, id=tid)
                chunk = fi.read(CHUNK_SIZE)
                if not chunk:
                    break
                fo.write(chunk)
                h.update(chunk)
                rec.update(done=rec['done'] + len(chunk), updated=time.time())
                _save_transfer(root, rec)
        src_sha = h.hexdigest()
        dst_sha = _sha256_file(part)
        if src_sha != dst_sha:
            part.unlink(missing_ok=True)
            raise ValueError('上传文件 SHA-256 校验失败')
        os.replace(part, target)
        rec.update(status='completed', sha256=dst_sha, updated=time.time())
        _save_transfer(root, rec)
        return dict(ok=True, id=tid, path=str(target), size=size, sha256=dst_sha)
    except Exception as exc:
        part.unlink(missing_ok=True)
        rec.update(status='failed', error=_scrub(exc), updated=time.time())
        _save_transfer(root, rec)
        raise


def cancel_transfer(root, transfer_id):
    p = Path(root) / 'windesk' / 'transfers' / (transfer_id + '.cancel')
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    p.touch()
    return dict(ok=True, id=transfer_id)


def download_local(root, project_root, remote_path, dest_path, expected_sha256=''):
    """Download a file from project_root to dest_path with SHA-256 verification."""
    src = Path(_check_inside(remote_path, project_root))
    if not src.is_file():
        raise ValueError('目标文件不存在')
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tid = secrets.token_hex(8)
    size = src.stat().st_size
    part = dest.with_name(dest.name + '.' + tid + '.part')
    rec = dict(id=tid, direction='download', name=src.name, path=str(dest), size=size, done=0, status='running', updated=time.time())
    _save_transfer(root, rec)
    try:
        shutil.copyfile(src, part)
        sha = _sha256_file(part)
        if expected_sha256 and sha.lower() != expected_sha256.lower():
            part.unlink(missing_ok=True)
            raise ValueError('下载文件 SHA-256 校验失败')
        os.replace(part, dest)
        rec.update(done=size, status='completed', sha256=sha, updated=time.time())
        _save_transfer(root, rec)
        return dict(ok=True, id=tid, path=str(dest), size=size, sha256=sha)
    except Exception as exc:
        part.unlink(missing_ok=True)
        rec.update(status='failed', error=_scrub(exc), updated=time.time())
        _save_transfer(root, rec)
        raise


def fs_list_local(project_root, path=''):
    target = Path(_check_inside(path or project_root, project_root))
    if not target.is_dir():
        raise ValueError('目录不存在')
    entries = []
    for entry in os.scandir(target):
        if entry.name == '.git':
            continue
        try:
            st = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        is_dir = entry.is_dir(follow_symlinks=False)
        entries.append(dict(
            name=entry.name,
            path=str(Path(entry.path)),
            is_dir=is_dir,
            size=0 if is_dir else st.st_size,
            mtime=st.st_mtime,
        ))
    entries.sort(key=lambda x: (not x['is_dir'], x['name'].casefold()))
    return dict(path=str(target), entries=entries)


def fs_preview_local(project_root, path):
    target = Path(_check_inside(path, project_root))
    if not target.is_file():
        raise ValueError('文件不存在')
    size = target.stat().st_size
    ext = target.suffix.lower()
    if ext in IMAGE_EXTS and size <= 8 * 1024 * 1024:
        mime = mimetypes.guess_type(target.name)[0] or 'image/png'
        return dict(
            path=str(target), name=target.name, kind='image', mime=mime,
            size=size, content=base64.b64encode(target.read_bytes()).decode('ascii'),
            truncated=False,
        )
    raw = target.read_bytes()[:262144]
    if b'\x00' in raw and ext not in TEXT_EXTS:
        return dict(path=str(target), name=target.name, kind='binary', size=size, content='', truncated=False)
    text = _scrub(raw.decode('utf-8', errors='replace'))
    return dict(
        path=str(target), name=target.name, kind='text', language=ext.lstrip('.'),
        size=size, content=text, truncated=size > 262144,
    )


def _parse_numstat(output):
    stats = {}
    for line in output.splitlines():
        parts = line.split('\t', 2)
        if len(parts) == 3:
            adds, dels, name = parts
            if adds == '-' or dels == '-':
                stats[name] = (0, 0, True)
            else:
                stats[name] = (int(adds), int(dels), False)
    return stats


def git_status_local(project_root):
    root = Path(project_root).resolve()
    try:
        chk = subprocess.run(['git', 'rev-parse', '--is-inside-work-tree'], cwd=root, capture_output=True, text=True, timeout=10)
        if chk.returncode != 0 or chk.stdout.strip() != 'true':
            return dict(is_repo=False, branch='', files=[])
    except (OSError, subprocess.TimeoutExpired):
        return dict(is_repo=False, branch='', files=[])
    branch = subprocess.run(['git', 'rev-parse', '--abbrev-ref', 'HEAD'], cwd=root, capture_output=True, text=True, timeout=10).stdout.strip()
    porcelain = subprocess.run(['git', 'status', '--porcelain=v1', '-uall'], cwd=root, capture_output=True, text=True, timeout=15).stdout
    unstaged = _parse_numstat(subprocess.run(['git', 'diff', '--numstat'], cwd=root, capture_output=True, text=True, timeout=15).stdout)
    staged_stats = _parse_numstat(subprocess.run(['git', 'diff', '--cached', '--numstat'], cwd=root, capture_output=True, text=True, timeout=15).stdout)
    files = []
    for line in porcelain.splitlines():
        if len(line) < 4:
            continue
        code = line[:2]
        rel = line[3:].strip().strip('"')
        if ' -> ' in rel:
            rel = rel.split(' -> ', 1)[1]
        is_staged = code[0] not in (' ', '?')
        is_untracked = code == '??'
        adds, dels, is_bin = staged_stats.get(rel, (0, 0, False)) if is_staged else unstaged.get(rel, (0, 0, False))
        files.append(dict(
            path=rel,
            status='untracked' if is_untracked else code.strip(),
            staged=is_staged,
            additions=adds,
            deletions=dels,
            is_binary=is_bin,
        ))
    return dict(is_repo=True, branch=branch, files=files)


def git_diff_local(project_root, file_path='', staged=False):
    root = Path(project_root).resolve()
    cmd = ['git', 'diff']
    if staged:
        cmd.append('--cached')
    if file_path:
        cmd.extend(['--', file_path])
    out = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=20).stdout
    if not out and file_path and (root / file_path).is_file():
        chk = subprocess.run(['git', 'ls-files', '--error-unmatch', file_path], cwd=root, capture_output=True)
        if chk.returncode != 0:
            raw = (root / file_path).read_bytes()[:65536]
            if b'\x00' not in raw:
                lines = raw.decode('utf-8', errors='replace').splitlines()
                out = f'--- /dev/null\n+++ b/{file_path}\n@@ -0,0 +1,{len(lines)} @@\n' + '\n'.join('+' + l for l in lines)
    return dict(file=file_path, staged=bool(staged), diff=_scrub(out[:262144]))


def extract_artifact_paths(events, project_root, os_type='posix'):
    """Surface file paths produced by fileChange events or assistant messages."""
    found = []
    seen = set()
    for ev in events or []:
        if ev.get('kind') == 'file':
            for line in (ev.get('text') or '').splitlines():
                p = line.strip()
                if p and p not in seen:
                    seen.add(p)
                    found.append(p)
    return found
