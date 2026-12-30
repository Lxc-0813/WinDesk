"""Session 0 WinDesk background service broker for remote Computer Use.

Validates default-deny policy, URL allowlists, blocked hotkeys, and writes scrubbed audit logs
BEFORE forwarding authorized HMAC-SHA256 IPC calls to the Session 1 Desktop Agent.
"""
import argparse
import contextlib
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import automation
import common
import desktop_ipc
import desktop_win32

DEFAULT_POLICY = {
    'computer_use_enabled': False,
    'screenshot_enabled': False,
    'browser_enabled': False,
    'input_enabled': False,
    'allowed_domains': [],
    'blocked_domains': [],
    'max_steps': 15,
}

SCREENSHOT_OPS = {'list_windows', 'screenshot'}
INPUT_OPS = {'focus_window', 'mouse_move', 'mouse_click', 'mouse_drag', 'mouse_scroll', 'key_type', 'key_press', 'key_hotkey'}
BROWSER_OPS = {
    'browser_status', 'browser_open', 'browser_navigate', 'browser_tabs',
    'browser_snapshot', 'browser_click', 'browser_fill', 'browser_press',
    'browser_screenshot', 'browser_close',
}


def default_state_dir():
    if os.name == 'nt' and os.environ.get('LOCALAPPDATA'):
        return Path(os.environ['LOCALAPPDATA']) / 'WinDeskPreview' / 'DesktopAgent' / 'state'
    return Path(__file__).resolve().parent / 'state'


def _policy_path(state_dir):
    return Path(state_dir) / 'desktop_policy.json'


def get_policy(state_dir):
    cfg = dict(DEFAULT_POLICY)
    p = _policy_path(state_dir)
    if p.is_file():
        with contextlib.suppress(ValueError, OSError):
            saved = json.loads(p.read_bytes())
            if isinstance(saved, dict):
                cfg.update(saved)
    return cfg


def set_policy(state_dir, updates):
    cfg = get_policy(state_dir)
    for k in ('computer_use_enabled', 'screenshot_enabled', 'browser_enabled', 'input_enabled'):
        if k in updates:
            cfg[k] = bool(updates[k])
    for k in ('allowed_domains', 'blocked_domains'):
        if k in updates and isinstance(updates[k], list):
            cfg[k] = [str(d).strip().lower() for d in updates[k] if str(d).strip()]
    if 'max_steps' in updates:
        cfg['max_steps'] = max(1, min(50, int(updates['max_steps'])))
    p = _policy_path(state_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    os.replace(tmp, p)
    return cfg


def _redact_params(op, params):
    out = {}
    for k, v in (params or {}).items():
        if op in ('key_type', 'browser_fill') and k == 'text':
            out[k] = f'[len={len(str(v))}]'
        elif k == 'steps' and isinstance(v, list):
            out[k] = [dict(op=s.get('op', '')) for s in v[:50]]
        else:
            out[k] = common.scrub(str(v))[:160]
    return out


def _append_audit(state_dir, op, params, ok, detail=''):
    p = Path(state_dir) / 'audit.jsonl'
    p.parent.mkdir(parents=True, exist_ok=True)
    rec = dict(at=time.time(), op=str(op), ok=bool(ok), params=_redact_params(op, params), detail=common.scrub(str(detail))[:240])
    with open(p, 'a', encoding='utf-8') as f:
        f.write(json.dumps(rec, ensure_ascii=False) + '\n')


def list_audit(state_dir, limit=30):
    p = Path(state_dir) / 'audit.jsonl'
    if not p.is_file():
        return []
    lines = p.read_text(encoding='utf-8', errors='replace').splitlines()[-int(limit):]
    out = []
    for line in reversed(lines):
        with contextlib.suppress(ValueError):
            out.append(json.loads(line))
    return out


def _enforce_op_policy(op, params, policy):
    if op in SCREENSHOT_OPS:
        if not (policy.get('screenshot_enabled') or policy.get('computer_use_enabled')):
            raise PermissionError('远程窗口截图未启用，请在策略中开启')
    elif op in INPUT_OPS:
        if not policy.get('input_enabled'):
            raise PermissionError('远程鼠标键盘操作未启用，请在策略中开启')
        if op == 'key_hotkey':
            desktop_win32.normalize_hotkey(params.get('keys'))
    elif op in BROWSER_OPS:
        if op != 'browser_status' and not policy.get('browser_enabled'):
            raise PermissionError('远程浏览器操作未启用，请在策略中开启')
        if op in ('browser_open', 'browser_navigate'):
            automation.check_url_policy(params.get('url', ''), policy)
    elif op == 'computer_use_run':
        if not policy.get('computer_use_enabled'):
            raise PermissionError('远程 Computer Use 未启用，请在策略中开启')
        steps = params.get('steps') or []
        if not isinstance(steps, list) or not steps:
            raise ValueError('Computer Use 步骤不能为空')
        if len(steps) > int(policy.get('max_steps') or 15):
            raise ValueError(f'步骤数超出上限 ({policy.get("max_steps")})')
        for step in steps:
            sub = str(step.get('op') or '')
            if sub not in SCREENSHOT_OPS | INPUT_OPS | BROWSER_OPS:
                raise ValueError(f'不支持的编排步骤: {sub}')
            _enforce_op_policy(sub, step, policy)
    else:
        raise ValueError(f'不支持的操作: {op}')


def relay(request, state_dir=None, endpoint=None):
    """Process one remote request in Session 0 and forward authorized actions to Session 1."""
    sdir = Path(state_dir) if state_dir else default_state_dir()
    pipe = str(endpoint) if endpoint else desktop_ipc.default_pipe_name()
    op = str((request or {}).get('op') or 'health')
    params = (request or {}).get('params') or {}

    if op == 'policy_get':
        return dict(ok=True, policy=get_policy(sdir))
    if op == 'policy_set':
        policy = set_policy(sdir, params)
        _append_audit(sdir, op, params, True, 'policy updated')
        return dict(ok=True, policy=policy)
    if op == 'audit':
        return dict(ok=True, audit=list_audit(sdir, limit=int(params.get('limit') or 30)))

    key = desktop_ipc.ensure_ipc_key(sdir)
    policy = get_policy(sdir)

    if op == 'health':
        agent_info = {}
        try:
            agent_info = desktop_ipc.ipc_call(pipe, key, 'health', {}, timeout=5.0)
            connected = True
            err = ''
        except Exception as exc:
            connected = False
            err = common.scrub(str(exc))[:200]
        return dict(
            ok=connected,
            service=dict(session_id=desktop_win32.get_current_session_id() if os.name == 'nt' else 0, pipe=pipe),
            agent=agent_info,
            policy=policy,
            audit=list_audit(sdir, limit=20),
            error='' if connected else err,
        )

    if op == 'stop':
        try:
            res = desktop_ipc.ipc_call(pipe, key, 'stop', {}, timeout=5.0)
            _append_audit(sdir, op, {}, True, 'emergency stop')
            return res
        except Exception as exc:
            _append_audit(sdir, op, {}, False, str(exc))
            raise

    try:
        _enforce_op_policy(op, params, policy)
        res = desktop_ipc.ipc_call(pipe, key, op, params, timeout=40.0)
        _append_audit(sdir, op, params, True, 'ok')
        return res
    except Exception as exc:
        _append_audit(sdir, op, params, False, str(exc))
        raise


def main():
    parser = argparse.ArgumentParser(description='WinDesk Session 0 Desktop Service Broker')
    parser.add_argument('action', choices=['relay', 'health', 'serve'])
    parser.add_argument('--state', default=str(default_state_dir()))
    parser.add_argument('--pipe', default=desktop_ipc.default_pipe_name())
    args = parser.parse_args()
    if args.action == 'relay':
        try:
            req = json.loads(sys.stdin.buffer.read().decode('utf-8'))
            result = relay(req, state_dir=args.state, endpoint=args.pipe)
        except Exception as exc:
            result = dict(error=common.scrub(str(exc))[:400])
        sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + '\n').encode('utf-8'))
    elif args.action == 'health':
        print(json.dumps(relay({'op': 'health'}, state_dir=args.state, endpoint=args.pipe), ensure_ascii=False))
    elif args.action == 'serve':
        hb = Path(args.state) / 'service.heartbeat.json'
        hb.parent.mkdir(parents=True, exist_ok=True)
        while True:
            hb.write_text(json.dumps({'pid': os.getpid(), 'beat': time.time()}), encoding='utf-8')
            time.sleep(5.0)


if __name__ == '__main__':
    main()
