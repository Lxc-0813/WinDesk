"""Multi-host configuration & storage isolation for WinDesk (Windows & Linux)."""
import ipaddress
import json
import os
import re
import secrets
import sys
from pathlib import Path

_COMMON = sys.modules.get('common')


def _check(ok, msg):
    if not ok:
        raise ValueError(msg)


def _dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(',', ':'))


def _put(path, value):
    if _COMMON:
        return _COMMON.put(path, value)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_bytes(_dump(value).encode('utf-8'))
    os.replace(tmp, path)


def _is_private_or_loopback(addr):
    try:
        ip = ipaddress.IPv4Address(addr)
    except ValueError:
        return False
    return (
        ip in ipaddress.IPv4Network('10.0.0.0/8')
        or ip in ipaddress.IPv4Network('172.16.0.0/12')
        or ip in ipaddress.IPv4Network('192.168.0.0/16')
        or ip in ipaddress.IPv4Network('127.0.0.0/8')
    )


def validate_host(data, require_fingerprints=True):
    _check(isinstance(data, dict), '主机配置必须是对象')
    os_type = str(data.get('os_type') or 'windows').strip().lower()
    _check(os_type in ('windows', 'linux'), 'os_type 仅支持 windows 或 linux')
    name = str(data.get('name') or '').strip()
    _check(bool(name) and len(name) <= 64, '主机名称不能为空')
    user = str(data.get('user') or '').strip()
    _check(bool(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', user)), '无效的登录账号')
    address = str(data.get('address') or '').strip()
    _check(_is_private_or_loopback(address), '地址必须是内网 IPv4（10/8, 172.16/12, 192.168/16）或 127.0.0.1')
    port = int(data.get('port', 22))
    _check(1 <= port <= 65535, '端口必须在 1-65535 之间')
    known_host = str(data.get('known_host') or address).strip()
    _check(bool(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', known_host)), '无效的 known_host')
    host_fp = str(data.get('host_fingerprint') or '').strip()
    mac_fp = str(data.get('mac_fingerprint') or '').strip()
    if require_fingerprints:
        for label, fp in (('host_fingerprint', host_fp), ('mac_fingerprint', mac_fp)):
            _check(bool(re.fullmatch(r'SHA256:[A-Za-z0-9+/]{43}', fp)), '请核对公钥指纹字段 ' + label)
    key_path = str(data.get('key_path') or '~/.ssh/id_ed25519').strip()
    _check('\x00' not in key_path and len(key_path) <= 260, '无效的 key_path')
    project = str(data.get('project') or '').strip()
    codex = str(data.get('codex') or '').strip()
    if os_type == 'windows':
        _check(bool(re.fullmatch(r'[A-Za-z]:\\[^:*?"<>|\x00-\x1f]+', project)), 'Windows 项目路径格式无效')
        _check(
            bool(re.fullmatch(r'[A-Za-z]:\\(?:[A-Za-z0-9_.-]+\\)*[A-Za-z0-9_.-]+\.(?:cmd|exe)', codex, re.I)),
            'Windows 启动路径必须是无空格的 .cmd 或 .exe 绝对路径',
        )
    else:
        _check(project.startswith('/') and project != '/' and '\x00' not in project, 'Linux 项目路径必须是绝对目录')
        _check(
            bool(re.fullmatch(r'/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+', codex)),
            'Linux 启动路径必须是无空格的 POSIX 绝对路径',
        )
    backend = str(data.get('agent_backend') or 'codex').strip().lower()
    _check(backend in ('codex', 'claude_code', 'deepseek'), '不支持的 agent_backend')
    hid = str(data.get('id') or '').strip()
    if not hid:
        hid = 'host-' + secrets.token_hex(6)
    _check(bool(re.fullmatch(r'[A-Za-z0-9_-]{3,40}', hid)), '无效的主机编号')
    return dict(
        id=hid,
        name=name,
        os_type=os_type,
        user=user,
        address=address,
        port=port,
        known_host=known_host,
        host_fingerprint=host_fp,
        mac_fingerprint=mac_fp,
        key_path=key_path,
        project=project,
        codex=codex,
        agent_backend=backend,
    )


def _store_path(root):
    return Path(root) / 'windesk' / 'hosts.json'


def _default_host(bundle_host):
    return dict(
        id='default',
        name=bundle_host.get('name', 'WIN-DEV'),
        os_type=bundle_host.get('os_type', 'windows'),
        user=bundle_host.get('user', ''),
        address=bundle_host.get('address', ''),
        port=int(bundle_host.get('port', 22)),
        known_host=bundle_host.get('known_host', bundle_host.get('address', '')),
        host_fingerprint=bundle_host.get('host_fingerprint', ''),
        mac_fingerprint=bundle_host.get('mac_fingerprint', ''),
        key_path=bundle_host.get('key_path', '~/.ssh/id_ed25519'),
        project=bundle_host.get('project', ''),
        codex=bundle_host.get('codex', ''),
        agent_backend=bundle_host.get('agent_backend', 'codex'),
        builtin=True,
    )


def list_hosts(root, bundle_host):
    out = [_default_host(bundle_host)]
    p = _store_path(root)
    if p.is_file():
        saved = json.loads(p.read_bytes())
        if isinstance(saved, list):
            for item in saved:
                if isinstance(item, dict) and item.get('id') != 'default':
                    item = dict(item, builtin=False)
                    out.append(item)
    return out


def get_host(root, bundle_host, host_id='default'):
    hid = (host_id or 'default').strip()
    for h in list_hosts(root, bundle_host):
        if h['id'] == hid:
            return h
    raise ValueError('未找到指定主机: ' + hid)


def save_host(root, bundle_host, data):
    hid = str(data.get('id') or '').strip()
    _check(hid != 'default', '默认主机请通过配对配置或连接设置修改')
    cleaned = validate_host(data, require_fingerprints=True)
    items = [h for h in list_hosts(root, bundle_host) if h['id'] != 'default' and h['id'] != cleaned['id']]
    items.append(cleaned)
    _put(_store_path(root), items)
    try:
        os.chmod(_store_path(root), 0o600)
    except OSError:
        pass
    return dict(cleaned, builtin=False)


def delete_host(root, bundle_host, host_id):
    hid = (host_id or '').strip()
    _check(hid and hid != 'default', '不能删除默认配对主机')
    items = [h for h in list_hosts(root, bundle_host) if h['id'] != 'default']
    remaining = [h for h in items if h['id'] != hid]
    _check(len(remaining) < len(items), '未找到要删除的主机')
    _put(_store_path(root), remaining)
    return dict(ok=True, deleted=hid)


def project_storage_dir(root, host_id, project_id):
    root = Path(root)
    hid = (host_id or 'default').strip()
    if hid == 'default':
        return root / 'activity' if project_id == 'main' else root / 'windesk' / project_id
    return root / 'hosts' / hid / project_id
