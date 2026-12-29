"""Models & token usage/cost, per-action approvals, privacy & cache retention."""
import json
import os
import secrets
import time
from pathlib import Path

APPROVAL_METHODS = (
    'item/commandExecution/requestApproval',
    'item/fileChange/requestApproval',
    'execCommandApproval',
    'applyPatchApproval',
    'item/tool/requestApproval',
)

DEFAULT_PRIVACY = {
    'retention_days': 0,
    'auto_prune': False,
    'notifications_enabled': True,
}


def _read_json(path, default):
    p = Path(path)
    if not p.is_file():
        return dict(default) if isinstance(default, dict) else list(default)
    try:
        return json.loads(p.read_bytes())
    except (ValueError, OSError):
        return dict(default) if isinstance(default, dict) else list(default)


def _write_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = p.with_suffix('.tmp')
    tmp.write_bytes(json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
    os.replace(tmp, p)
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass


def pricing_get(root):
    return _read_json(Path(root) / 'windesk' / 'pricing.json', {})


def pricing_set(root, pricing):
    if not isinstance(pricing, dict):
        raise ValueError('pricing 必须是对象')
    cleaned = {}
    for model, rates in pricing.items():
        if not isinstance(rates, dict):
            continue
        cleaned[str(model)] = dict(
            input_per_1m=float(rates.get('input_per_1m', 0)),
            output_per_1m=float(rates.get('output_per_1m', 0)),
            cached_per_1m=float(rates.get('cached_per_1m', 0)),
        )
    _write_json(Path(root) / 'windesk' / 'pricing.json', cleaned)
    return cleaned


def normalize_usage(root, raw, model=''):
    if not isinstance(raw, dict):
        return None
    inp = int(raw.get('input_tokens') or raw.get('inputTokens') or raw.get('prompt_tokens') or 0)
    out = int(raw.get('output_tokens') or raw.get('outputTokens') or raw.get('completion_tokens') or 0)
    cached = int(raw.get('cached_input_tokens') or raw.get('cachedInputTokens') or 0)
    reasoning = int(raw.get('reasoning_tokens') or raw.get('reasoningTokens') or 0)
    total = int(raw.get('total_tokens') or raw.get('totalTokens') or (inp + out))
    rates = pricing_get(root).get(model) if model else None
    cost = None
    if rates:
        billable_in = max(0, inp - cached)
        cost = round(
            (billable_in / 1_000_000.0) * rates['input_per_1m']
            + (cached / 1_000_000.0) * rates['cached_per_1m']
            + (out / 1_000_000.0) * rates['output_per_1m'],
            6,
        )
    return dict(
        model=model,
        input_tokens=inp,
        output_tokens=out,
        cached_input_tokens=cached,
        reasoning_tokens=reasoning,
        total_tokens=total,
        estimated_cost_usd=cost,
    )


def parse_approval_request(method, params):
    params = params or {}
    kind = 'command' if 'command' in method.lower() or 'exec' in method.lower() else 'file' if 'file' in method.lower() or 'patch' in method.lower() else 'tool'
    command = params.get('command') or ''
    if isinstance(command, list):
        command = ' '.join(str(x) for x in command)
    paths = params.get('paths') or params.get('files') or []
    if not isinstance(paths, list):
        paths = [str(paths)]
    return dict(
        token=secrets.token_hex(16),
        kind=kind,
        title='请求执行命令' if kind == 'command' else '请求修改文件' if kind == 'file' else '请求调用工具',
        command=str(command)[:1000],
        paths=[str(p)[:400] for p in paths[:20]],
        diff=str(params.get('diff') or params.get('grantRoot') or '')[:4000],
        reason=str(params.get('reason') or '')[:500],
        options=['approve', 'approve_session', 'decline'],
    )


def map_approval_decision(decision):
    if decision == 'approve':
        return 'accept'
    if decision == 'approve_session':
        return 'acceptForSession'
    if decision == 'decline':
        return 'decline'
    raise ValueError('无效的审批决策')


def privacy_get(root):
    cfg = dict(DEFAULT_PRIVACY)
    cfg.update(_read_json(Path(root) / 'windesk' / 'privacy.json', {}))
    return cfg


def privacy_set(root, updates):
    cfg = privacy_get(root)
    if 'retention_days' in updates:
        days = int(updates['retention_days'])
        if days < 0 or days > 3650:
            raise ValueError('保留天数必须在 0-3650 之间')
        cfg['retention_days'] = days
    if 'auto_prune' in updates:
        cfg['auto_prune'] = bool(updates['auto_prune'])
    if 'notifications_enabled' in updates:
        cfg['notifications_enabled'] = bool(updates['notifications_enabled'])
    _write_json(Path(root) / 'windesk' / 'privacy.json', cfg)
    return cfg


def _iter_project_dirs(root):
    root = Path(root)
    dirs = []
    if (root / 'activity').is_dir():
        dirs.append(('main', root / 'activity'))
    wd = root / 'windesk'
    if wd.is_dir():
        for child in wd.iterdir():
            if child.is_dir() and ((child / 'runs').is_dir() or (child / 'index').is_dir()):
                dirs.append((child.name, child))
    hs = root / 'hosts'
    if hs.is_dir():
        for h in hs.iterdir():
            if h.is_dir():
                for child in h.iterdir():
                    if child.is_dir() and ((child / 'runs').is_dir() or (child / 'index').is_dir()):
                        dirs.append((f'{h.name}:{child.name}', child))
    return dirs


def cache_stats(root):
    stats = []
    total_files = 0
    total_bytes = 0
    for pid, pdir in _iter_project_dirs(root):
        files = 0
        size = 0
        for sub in ('runs', 'index'):
            d = pdir / sub
            if d.is_dir():
                for f in d.glob('*.json'):
                    try:
                        size += f.stat().st_size
                        files += 1
                    except OSError:
                        pass
        total_files += files
        total_bytes += size
        stats.append(dict(project=pid, files=files, bytes=size))
    return dict(total_files=total_files, total_bytes=total_bytes, projects=stats)


def prune_cache(root, retention_days, pinned_ids=None):
    pinned = set(pinned_ids or [])
    if retention_days <= 0:
        return dict(deleted_files=0, freed_bytes=0)
    cutoff = time.time() - (retention_days * 86400)
    deleted = 0
    freed = 0
    for _pid, pdir in _iter_project_dirs(root):
        index_dir = pdir / 'index'
        runs_dir = pdir / 'runs'
        if not index_dir.is_dir():
            continue
        for idx in list(index_dir.glob('*.json')):
            try:
                meta = json.loads(idx.read_bytes())
            except (ValueError, OSError):
                continue
            if meta.get('status') == 'pending':
                continue
            if meta.get('thread_id') in pinned or meta.get('job_id') in pinned:
                continue
            if float(meta.get('updated') or meta.get('created') or 0) >= cutoff:
                continue
            for target in (idx, runs_dir / idx.name):
                if target.is_file():
                    try:
                        freed += target.stat().st_size
                        target.unlink()
                        deleted += 1
                    except OSError:
                        pass
    return dict(deleted_files=deleted, freed_bytes=freed)


def delete_records(root, scope='all', project_id='', thread_id=''):
    deleted = 0
    freed = 0
    for pid, pdir in _iter_project_dirs(root):
        if scope == 'project' and pid != project_id:
            continue
        index_dir = pdir / 'index'
        runs_dir = pdir / 'runs'
        if not index_dir.is_dir():
            continue
        for idx in list(index_dir.glob('*.json')):
            try:
                meta = json.loads(idx.read_bytes())
            except (ValueError, OSError):
                continue
            if meta.get('status') == 'pending':
                continue
            if scope == 'thread' and meta.get('thread_id') != thread_id:
                continue
            for target in (idx, runs_dir / idx.name):
                if target.is_file():
                    try:
                        freed += target.stat().st_size
                        target.unlink()
                        deleted += 1
                    except OSError:
                        pass
    return dict(deleted_files=deleted, freed_bytes=freed)
