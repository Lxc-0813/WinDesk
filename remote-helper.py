"""Cross-platform remote helper for Linux/macOS/Windows via JSON-over-stdin."""
import base64
import hashlib
import json
import mimetypes
import os
import posixpath
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TEXT_EXTS = {
    '.py', '.swift', '.js', '.ts', '.tsx', '.jsx', '.json', '.toml', '.yaml', '.yml',
    '.md', '.txt', '.sh', '.zsh', '.ps1', '.html', '.css', '.rs', '.go', '.java',
    '.c', '.h', '.cpp', '.hpp', '.sql', '.xml', '.csv', '.ini', '.cfg', '.gitignore',
}
IMAGE_EXTS = {'.png', '.jpg', '.jpeg', '.gif', '.webp'}


def _inside(target, root):
    t = Path(target).resolve()
    r = Path(root).resolve()
    return t == r or r in t.parents


def _safe_path(root, target):
    r = Path(root).resolve()
    t = Path(target)
    if not t.is_absolute():
        t = r / t
    t = t.resolve()
    if not _inside(t, r):
        raise ValueError('路径超出项目根目录范围')
    return t


def _fs_list(a):
    root = a['root']
    target = _safe_path(root, a.get('path') or root)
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
        entries.append(dict(
            name=entry.name,
            path=str(Path(entry.path)),
            is_dir=entry.is_dir(follow_symlinks=False),
            size=st.st_size if not entry.is_dir(follow_symlinks=False) else 0,
            mtime=st.st_mtime,
        ))
    entries.sort(key=lambda x: (not x['is_dir'], x['name'].casefold()))
    return dict(path=str(target), entries=entries)


def _fs_preview(a):
    target = _safe_path(a['root'], a['path'])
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
    text = raw.decode('utf-8', errors='replace')
    return dict(
        path=str(target), name=target.name, kind='text', language=ext.lstrip('.'),
        size=size, content=text, truncated=size > 262144,
    )


def _git_status(a):
    root = Path(a['root']).resolve()
    try:
        chk = subprocess.run(['git', 'rev-parse', '--is-inside-work-tree'], cwd=root, capture_output=True, text=True, timeout=10)
        if chk.returncode != 0 or chk.stdout.strip() != 'true':
            return dict(is_repo=False, branch='', files=[])
    except (OSError, subprocess.TimeoutExpired):
        return dict(is_repo=False, branch='', files=[])
    branch = subprocess.run(['git', 'rev-parse', '--abbrev-ref', 'HEAD'], cwd=root, capture_output=True, text=True, timeout=10).stdout.strip()
    st = subprocess.run(['git', 'status', '--porcelain=v1', '-uall'], cwd=root, capture_output=True, text=True, timeout=15).stdout
    num_unstaged = _parse_numstat(subprocess.run(['git', 'diff', '--numstat'], cwd=root, capture_output=True, text=True, timeout=15).stdout)
    num_staged = _parse_numstat(subprocess.run(['git', 'diff', '--cached', '--numstat'], cwd=root, capture_output=True, text=True, timeout=15).stdout)
    files = []
    for line in st.splitlines():
        if len(line) < 4:
            continue
        code = line[:2]
        rel = line[3:].strip().strip('"')
        if ' -> ' in rel:
            rel = rel.split(' -> ', 1)[1]
        is_staged = code[0] not in (' ', '?')
        is_untracked = code == '??'
        adds, dels, is_bin = num_staged.get(rel, (0, 0, False)) if is_staged else num_unstaged.get(rel, (0, 0, False))
        files.append(dict(
            path=rel, status='untracked' if is_untracked else code.strip(),
            staged=is_staged, additions=adds, deletions=dels, is_binary=is_bin,
        ))
    return dict(is_repo=True, branch=branch, files=files)


def _parse_numstat(out):
    res = {}
    for line in out.splitlines():
        parts = line.split('\t', 2)
        if len(parts) == 3:
            a, d, p = parts
            if a == '-' or d == '-':
                res[p] = (0, 0, True)
            else:
                res[p] = (int(a), int(d), False)
    return res


def _git_diff(a):
    root = Path(a['root']).resolve()
    rel = a.get('file') or ''
    staged = bool(a.get('staged'))
    cmd = ['git', 'diff']
    if staged:
        cmd.append('--cached')
    if rel:
        cmd.extend(['--', rel])
    out = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=20).stdout
    if not out and rel and (root / rel).is_file():
        chk = subprocess.run(['git', 'ls-files', '--error-unmatch', rel], cwd=root, capture_output=True)
        if chk.returncode != 0:
            raw = (root / rel).read_bytes()[:65536]
            if b'\x00' not in raw:
                lines = raw.decode('utf-8', errors='replace').splitlines()
                out = f'--- /dev/null\n+++ b/{rel}\n@@ -0,0 +1,{len(lines)} @@\n' + '\n'.join('+' + l for l in lines)
    return dict(file=rel, staged=staged, diff=out[:262144])


def _upload_chunk(a):
    stage = Path(tempfile.gettempdir()) / 'windesk-uploads'
    stage.mkdir(parents=True, exist_ok=True)
    tid = a['transfer_id']
    part = stage / (tid + '.part')
    data = base64.b64decode(a['data'])
    mode = 'wb' if int(a.get('offset', 0)) == 0 else 'ab'
    with open(part, mode) as f:
        f.write(data)
    return dict(ok=True, received=part.stat().st_size)


def _upload_commit(a):
    stage = Path(tempfile.gettempdir()) / 'windesk-uploads'
    part = stage / (a['transfer_id'] + '.part')
    if not part.is_file():
        raise ValueError('未找到上传临时文件')
    dest = _safe_path(a['root'], a['dest'])
    dest.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256(part.read_bytes()).hexdigest()
    if a.get('sha256') and h != a['sha256']:
        part.unlink(missing_ok=True)
        raise ValueError('上传文件 SHA-256 校验失败')
    shutil.move(str(part), str(dest))
    return dict(ok=True, path=str(dest), sha256=h, size=dest.stat().st_size)


def _upload_cancel(a):
    stage = Path(tempfile.gettempdir()) / 'windesk-uploads'
    (stage / (a['transfer_id'] + '.part')).unlink(missing_ok=True)
    return dict(ok=True)


def _download_read(a):
    target = _safe_path(a['root'], a['path'])
    if not target.is_file():
        raise ValueError('远端文件不存在')
    size = target.stat().st_size
    if size > 50 * 1024 * 1024:
        raise ValueError('文件超过 50MB 单次下载限制')
    offset = int(a.get('offset', 0))
    length = min(int(a.get('length', 262144)), 1024 * 1024)
    with open(target, 'rb') as f:
        f.seek(offset)
        chunk = f.read(length)
    h = hashlib.sha256(target.read_bytes()).hexdigest() if offset == 0 else ''
    return dict(
        data=base64.b64encode(chunk).decode('ascii'),
        offset=offset,
        read=len(chunk),
        size=size,
        eof=(offset + len(chunk)) >= size,
        sha256=h,
    )


def _agents_probe(_a):
    found = {}
    for key, binary in (('codex', 'codex'), ('claude_code', 'claude')):
        p = shutil.which(binary)
        found[key] = dict(available=bool(p), path=p or '')
    return dict(agents=found)


def _dispatch(a):
    op = a['op']
    table = {
        'fs_list': _fs_list,
        'fs_preview': _fs_preview,
        'git_status': _git_status,
        'git_diff': _git_diff,
        'upload_chunk': _upload_chunk,
        'upload_commit': _upload_commit,
        'upload_cancel': _upload_cancel,
        'download_read': _download_read,
        'agents_probe': _agents_probe,
    }
    if op not in table:
        raise ValueError('不支持的远端操作: ' + str(op))
    return table[op](a)


if __name__ == '__main__':
    try:
        req = json.loads(sys.stdin.buffer.read().decode('utf-8'))
        out = _dispatch(req)
    except Exception as exc:
        out = dict(error=str(exc)[:400])
    sys.stdout.buffer.write((json.dumps(out, ensure_ascii=False) + '\n').encode('utf-8'))
