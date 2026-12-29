"""WinDesk 2.3 Browser Automation & Computer Use (policy-gated, audited)."""
import json
import os
import re
import secrets
import shutil
import sys
import time
import urllib.parse
from pathlib import Path

DEFAULT_POLICY = {
    'browser_enabled': False,
    'computer_use_enabled': False,
    'require_approval': True,
    'allowed_domains': [],
    'blocked_domains': [],
    'max_steps': 20,
}


def _policy_path(root):
    return Path(root) / 'windesk' / 'automation_policy.json'


def _runs_dir(root):
    d = Path(root) / 'windesk' / 'automation_runs'
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def _read_json(path, default):
    p = Path(path)
    if not p.is_file():
        return dict(default)
    try:
        return json.loads(p.read_bytes())
    except (ValueError, OSError):
        return dict(default)


def _write_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = p.with_suffix('.tmp')
    tmp.write_bytes(json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
    os.replace(tmp, p)


def get_policy(root):
    cfg = dict(DEFAULT_POLICY)
    cfg.update(_read_json(_policy_path(root), {}))
    return cfg


def set_policy(root, updates):
    cfg = get_policy(root)
    for k in ('browser_enabled', 'computer_use_enabled', 'require_approval'):
        if k in updates:
            cfg[k] = bool(updates[k])
    for k in ('allowed_domains', 'blocked_domains'):
        if k in updates and isinstance(updates[k], list):
            cfg[k] = [str(d).strip().lower() for d in updates[k] if str(d).strip()]
    if 'max_steps' in updates:
        cfg['max_steps'] = max(1, min(100, int(updates['max_steps'])))
    _write_json(_policy_path(root), cfg)
    return cfg


def check_url_policy(url, policy):
    parsed = urllib.parse.urlparse(str(url or '').strip())
    if parsed.scheme not in ('https', 'http'):
        raise ValueError('仅允许 http/https URL')
    host = (parsed.hostname or '').lower()
    if not host:
        raise ValueError('URL 缺少主机名')
    if parsed.scheme == 'http' and host not in ('127.0.0.1', 'localhost'):
        raise ValueError('明文 HTTP 仅允许本机回环地址，请使用 HTTPS')
    for blocked in policy.get('blocked_domains', []):
        if host == blocked or host.endswith('.' + blocked):
            raise ValueError(f'域名已被策略禁止: {host}')
    allowed = policy.get('allowed_domains', [])
    if allowed and not any(host == a or host.endswith('.' + a) for a in allowed):
        raise ValueError(f'域名不在允许列表中: {host}')
    return host


def status(root):
    return dict(
        policy=get_policy(root),
        drivers=dict(
            playwright=bool(shutil.which('playwright')),
            chrome=bool(shutil.which('google-chrome') or shutil.which('chromium') or Path('/Applications/Google Chrome.app').exists()),
            desktop=sys.platform,
        ),
    )


def run_actions(root, kind, actions, approved=False, driver=None):
    """Execute a bounded list of browser or desktop actions with policy & audit logging."""
    policy = get_policy(root)
    if kind == 'browser' and not policy['browser_enabled']:
        raise ValueError('浏览器自动化未开启，请先在自动化设置中启用')
    if kind == 'desktop' and not policy['computer_use_enabled']:
        raise ValueError('电脑操作未开启，请先在自动化设置中启用')
    if policy.get('require_approval', True) and not approved:
        raise ValueError('当前策略要求人工批准后才能执行自动化操作')
    if not isinstance(actions, list) or len(actions) > policy['max_steps']:
        raise ValueError(f'步骤数超出上限 ({policy["max_steps"]})')

    if driver != 'mock':
        raise ValueError('此接口只供离线模拟。请使用工作台中已连接的浏览器入口。')
    run_id = secrets.token_hex(8)
    log = dict(id=run_id, kind=kind, driver=driver, started=time.time(), status='running', steps=[])
    for idx, act in enumerate(actions, 1):
        op = str(act.get('op') or '').strip()
        if kind == 'browser' and op == 'open_url':
            check_url_policy(act.get('url', ''), policy)
        step = dict(
            index=idx,
            op=op,
            target=str(act.get('url') or act.get('selector') or act.get('x', ''))[:200],
            status='simulated',
            detail=f'[{driver}] simulated {op}',
            at=time.time(),
        )
        log['steps'].append(step)
    log['status'] = 'simulated'
    log['finished'] = time.time()
    _write_json(_runs_dir(root) / (run_id + '.json'), log)
    return log


def list_runs(root, limit=20):
    runs = []
    for p in sorted(_runs_dir(root).glob('*.json'), key=lambda x: x.stat().st_mtime, reverse=True)[:limit]:
        try:
            runs.append(json.loads(p.read_bytes()))
        except (ValueError, OSError):
            continue
    return dict(runs=runs)
