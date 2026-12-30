"""Project-scoped I/O. Same code runs locally and over an authenticated SSH stream."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

LIMIT = 16 * 1024 * 1024
DENY = {'.ssh', '.aws', '.gnupg', '.git', '.codex', 'id_rsa', 'id_ed25519',
        'host.local.json', 'auth.json', '.npmrc', '.netrc', 'credentials', '.config'}


def permitted(part):
    name = part.casefold()
    return (name not in DENY and not name.startswith('.env')
            and not name.endswith(('.key', '.pem', '.p12', '.pfx', '.kdbx', '.jks'))
            and part not in ('', '.', '..') and not part.endswith(('.', ' '))
            and not re.search(r'[\\/:*?"<>|\x00-\x1f]', part)
            and not re.match(r'(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)', part))


def check_entry(p):
    st = p.lstat()
    if (stat.S_ISLNK(st.st_mode) or getattr(st, 'st_file_attributes', 0) & 1024
            or not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode))):
        raise ValueError('不支持链接或特殊文件')
    return st


def target(base, rel, new=False):
    p = base
    parts = rel.split('/') if rel else []
    for n, part in enumerate(parts):
        if not permitted(part):
            raise ValueError('路径不安全或文件受保护')
        p = p / part
        if not new or n < len(parts)-1:
            check_entry(p)
    if base not in p.resolve().parents and p.resolve() != base:
        raise ValueError('超出项目目录')
    return p


def pack(path):
    if not permitted(path.name) or not stat.S_ISREG(check_entry(path).st_mode):
        raise ValueError('请选择普通文件，密钥与配置文件不可传输')
    with path.open('rb') as f:
        data = f.read(LIMIT+1)
    if len(data) > LIMIT:
        raise ValueError('单个文件上限为 16 MiB')
    return dict(blob=base64.b64encode(data).decode(), digest=hashlib.sha256(data).hexdigest())


def store(path, packet):
    if not permitted(path.name):
        raise ValueError('文件名受保护')
    data = base64.b64decode(packet['blob'], validate=True)
    if len(data) > LIMIT or hashlib.sha256(data).hexdigest() != packet['digest']:
        raise ValueError('传输校验失败')
    try:
        out = path.open('xb')
    except FileExistsError:
        raise ValueError('目标已存在，未覆盖。请换一个文件名。')
    try:
        with out:
            out.write(data)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return dict(note='已保存 ' + path.name + ' · SHA-256 ' + packet['digest'][:12], digest=packet['digest'])


def git(base, *args):
    env = {k: os.environ[k] for k in ('PATH','SYSTEMROOT','SystemRoot','TEMP','TMP') if k in os.environ}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT='0',
               GIT_CEILING_DIRECTORIES=str(base.parent), GIT_LITERAL_PATHSPECS='1')
    cmd = ['git','--no-optional-locks','-c','core.fsmonitor=false','-c','core.quotepath=false',
           '-c','core.hooksPath='+os.devnull, *args]
    r = subprocess.run(cmd, cwd=base, env=env, capture_output=True, timeout=20)
    if r.returncode:
        raise ValueError('请打开 Git 仓库根目录，并确认该设备已安装 Git')
    return r.stdout.decode('utf8', 'replace')


def run(a):
    raw = Path(a['base'])
    if not raw.is_absolute() or not raw.is_dir() or raw.parent == raw:
        raise ValueError('请选择有效的项目子目录')
    for parent in [*reversed(raw.parents), raw]:
        check_entry(parent)
    base = raw.resolve(strict=True)
    rel, op = a.get('rel',''), a['action']
    p = target(base, rel, new=op in ('upload', 'diff'))
    if op == 'upload':
        return store(p,a)
    if op == 'download':
        return pack(p)
    if op == 'files':
        rows = []
        for child in p.iterdir():
            if not permitted(child.name):
                continue
            try:
                st = check_entry(child)
            except (OSError, ValueError):
                continue
            folder = stat.S_ISDIR(st.st_mode)
            rows.append(dict(id=child.relative_to(base).as_posix(), title=child.name,
                             kind='dir' if folder else 'file',
                             detail='文件夹' if folder else f'{st.st_size:,} B'))
        rows.sort(key=lambda r: (r['kind'], r['title'].casefold()))
        return dict(rows=rows[:1000], note='仅显示前 1000 项' if len(rows)>1000 else f'{len(rows)} 项')
    if op == 'preview':
        if p.suffix.lower() in ('.jpg','.jpeg','.png','.gif','.webp'):
            return dict(image=pack(p)['blob'])
        with p.open('rb') as f:
            raw = f.read(98305)
        if b'\0' in raw:
            raise ValueError('二进制文件，请下载后查看')
        return dict(text=raw[:98304].decode('utf-8','replace'), note='仅预览前 96 KiB' if len(raw)>98304 else '')
    if op == 'git':
        rows = []
        for entry in git(base, 'status','--porcelain=v1','--no-renames','-z','-uall').split('\0'):
            if not entry or not all(map(permitted, entry[3:].split('/'))):
                continue
            rows.append(dict(id=entry[3:], title=entry[3:], detail=entry[:2], kind='diff'))
        return dict(rows=rows[:500], note='前 500 项' if len(rows)>500 else f'{len(rows)} 个可见变更')
    if op == 'diff' and rel:
        def diff(*opts):
            return git(base,'diff','--no-ext-diff','--no-textconv','--no-color', *opts, '--',rel)
        staged, unstaged = diff('--cached'), diff()
        return dict(text=(('已暂存\n'+staged if staged else '') +
                          ('\n工作区\n'+unstaged if unstaged else ''))[:120000] or '没有已跟踪差异。新增文件可在「文件」预览。')
    raise ValueError('未知操作')


if __name__ == '__main__':
    try:
        result = run(json.loads(sys.stdin.buffer.read()))
    except Exception as exc:
        result = dict(error=str(exc)[:300])
    sys.stdout.buffer.write(json.dumps(result,ensure_ascii=False).encode())
