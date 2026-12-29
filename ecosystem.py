"""WinDesk 2.1 Skills Center & 2.2 MCP Plugin Hub (secret-isolated)."""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

BUILTIN_SKILLS = [
    {
        'id': 'code-review',
        'name': '代码审查',
        'description': '按风险优先级审查变更、边界条件与回归隐患。',
        'content': '---\nname: code-review\ndescription: Structured code review\n---\n\nFocus on correctness, security, edge cases, and minimal clean fixes.\n',
    },
    {
        'id': 'git-commit',
        'name': 'Git 提交规范',
        'description': '生成清晰、按模块拆分的提交信息。',
        'content': '---\nname: git-commit\ndescription: Clean conventional commits\n---\n\nUse concise type(scope): summary commit messages without unnecessary noise.\n',
    },
    {
        'id': 'research-summary',
        'name': '调研总结',
        'description': '先给结论与推荐方案，再列证据、权衡与验证步骤。',
        'content': '---\nname: research-summary\ndescription: Structured research synthesis\n---\n\nLead with conclusion, compare trade-offs, and cite verifiable evidence.\n',
    },
    {
        'id': 'test-writer',
        'name': '测试补全',
        'description': '围绕关键路径与边界条件补充离线可复现测试。',
        'content': '---\nname: test-writer\ndescription: Focused unit and integration tests\n---\n\nWrite deterministic offline tests covering happy paths and edge cases.\n',
    },
]

MCP_CATALOG = [
    {'id': 'filesystem', 'name': 'Filesystem', 'transport': 'stdio', 'command': 'npx', 'args': ['-y', '@modelcontextprotocol/server-filesystem'], 'secret_keys': []},
    {'id': 'github', 'name': 'GitHub', 'transport': 'stdio', 'command': 'npx', 'args': ['-y', '@modelcontextprotocol/server-github'], 'secret_keys': ['GITHUB_PERSONAL_ACCESS_TOKEN']},
    {'id': 'fetch', 'name': 'Fetch', 'transport': 'stdio', 'command': 'uvx', 'args': ['mcp-server-fetch'], 'secret_keys': []},
    {'id': 'sqlite', 'name': 'SQLite', 'transport': 'stdio', 'command': 'uvx', 'args': ['mcp-server-sqlite'], 'secret_keys': []},
    {'id': 'playwright', 'name': 'Playwright', 'transport': 'stdio', 'command': 'npx', 'args': ['-y', '@playwright/mcp'], 'secret_keys': []},
    {'id': 'context7', 'name': 'Context7', 'transport': 'stdio', 'command': 'npx', 'args': ['-y', '@upstash/context7-mcp'], 'secret_keys': []},
]


def _read_json(path, default):
    p = Path(path)
    if not p.is_file():
        return dict(default) if isinstance(default, dict) else list(default)
    try:
        return json.loads(p.read_bytes())
    except (ValueError, OSError):
        return dict(default) if isinstance(default, dict) else list(default)


def _write_json(path, data, mode=0o600):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = p.with_suffix('.tmp')
    tmp.write_bytes(json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
    os.replace(tmp, p)
    try:
        os.chmod(p, mode)
    except OSError:
        pass


def _valid_id(val):
    s = str(val or '').strip()
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}', s):
        raise ValueError('无效的标识名称')
    return s


# ---------------- 2.1 Skills Center ----------------

def _skills_dir(root):
    d = Path(root) / 'windesk' / 'skills'
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def _skills_registry_path(root):
    return Path(root) / 'windesk' / 'skills_registry.json'


def _parse_frontmatter(text):
    meta = {}
    if text.startswith('---\n'):
        parts = text.split('---', 2)
        if len(parts) >= 3:
            for line in parts[1].splitlines():
                if ':' in line:
                    k, v = line.split(':', 1)
                    meta[k.strip().lower()] = v.strip()
    return meta


def skills_list(root):
    sdir = _skills_dir(root)
    reg = _read_json(_skills_registry_path(root), {'enabled': {}})
    enabled = reg.get('enabled', {})
    items = []
    for child in sorted(sdir.iterdir()):
        skill_md = child / 'SKILL.md'
        if child.is_dir() and skill_md.is_file():
            raw = skill_md.read_text(encoding='utf-8', errors='replace')
            meta = _parse_frontmatter(raw)
            items.append(dict(
                id=child.name,
                name=meta.get('name', child.name),
                description=meta.get('description', ''),
                enabled=bool(enabled.get(child.name, False)),
                path=str(skill_md),
                builtin=any(b['id'] == child.name for b in BUILTIN_SKILLS),
            ))
    return dict(skills=items, templates=BUILTIN_SKILLS)


def skill_save(root, skill_id, content, enabled=None):
    sid = _valid_id(skill_id)
    folder = _skills_dir(root) / sid
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'SKILL.md').write_text(str(content), encoding='utf-8')
    reg = _read_json(_skills_registry_path(root), {'enabled': {}})
    if enabled is not None:
        reg.setdefault('enabled', {})[sid] = bool(enabled)
    _write_json(_skills_registry_path(root), reg)
    return dict(ok=True, id=sid)


def skill_toggle(root, skill_id, enabled):
    sid = _valid_id(skill_id)
    reg = _read_json(_skills_registry_path(root), {'enabled': {}})
    reg.setdefault('enabled', {})[sid] = bool(enabled)
    _write_json(_skills_registry_path(root), reg)
    return dict(ok=True, id=sid, enabled=bool(enabled))


def skill_delete(root, skill_id):
    sid = _valid_id(skill_id)
    folder = _skills_dir(root) / sid
    if folder.is_dir():
        import shutil
        shutil.rmtree(folder)
    reg = _read_json(_skills_registry_path(root), {'enabled': {}})
    reg.get('enabled', {}).pop(sid, None)
    _write_json(_skills_registry_path(root), reg)
    return dict(ok=True, id=sid)


def build_skills_context(root):
    lines = []
    for s in skills_list(root)['skills']:
        if s['enabled']:
            lines.append(f"- {s['name']} ({s['id']}): {s['description']}")
    return '\n'.join(lines)


# ---------------- 2.2 MCP Plugin Hub ----------------

def _mcp_registry_path(root):
    return Path(root) / 'windesk' / 'mcp_registry.json'


def _mcp_secrets_path(root):
    return Path(root) / 'windesk' / 'mcp_secrets.json'


def mcp_list(root):
    reg = _read_json(_mcp_registry_path(root), {'servers': []})
    secrets_map = _read_json(_mcp_secrets_path(root), {})
    out = []
    for srv in reg.get('servers', []):
        sid = srv.get('id', '')
        s_keys = srv.get('secret_keys', [])
        stored = secrets_map.get(sid, {})
        out.append(dict(
            srv,
            secrets_status={k: bool(stored.get(k)) for k in s_keys},
        ))
    return dict(servers=out, catalog=MCP_CATALOG)


def mcp_save(root, server):
    sid = _valid_id(server.get('id'))
    transport = server.get('transport', 'stdio')
    if transport not in ('stdio', 'http'):
        raise ValueError('transport 仅支持 stdio 或 http')
    entry = dict(
        id=sid,
        name=str(server.get('name') or sid)[:80],
        transport=transport,
        command=str(server.get('command') or '')[:200],
        args=[str(a)[:200] for a in (server.get('args') or [])],
        url=str(server.get('url') or '')[:400],
        secret_keys=[str(k) for k in (server.get('secret_keys') or [])],
        enabled=bool(server.get('enabled', False)),
        authorized=bool(server.get('authorized', False)),
        allowed_tools=[str(t) for t in (server.get('allowed_tools') or [])],
        require_approval=bool(server.get('require_approval', True)),
        last_status=str(server.get('last_status') or 'untested'),
        discovered_tools=[str(t) for t in (server.get('discovered_tools') or [])],
    )
    reg = _read_json(_mcp_registry_path(root), {'servers': []})
    servers = [s for s in reg.get('servers', []) if s.get('id') != sid]
    servers.append(entry)
    reg['servers'] = servers
    _write_json(_mcp_registry_path(root), reg)
    return dict(ok=True, server=entry)


def mcp_authorize(root, server_id, authorized=True, secrets_update=None, allowed_tools=None):
    sid = _valid_id(server_id)
    reg = _read_json(_mcp_registry_path(root), {'servers': []})
    found = None
    for s in reg.get('servers', []):
        if s.get('id') == sid:
            found = s
            break
    if not found:
        raise ValueError('未找到 MCP 服务: ' + sid)
    found['authorized'] = bool(authorized)
    if allowed_tools is not None:
        found['allowed_tools'] = [str(t) for t in allowed_tools]
    _write_json(_mcp_registry_path(root), reg)
    if isinstance(secrets_update, dict):
        sec = _read_json(_mcp_secrets_path(root), {})
        bucket = sec.setdefault(sid, {})
        for k, v in secrets_update.items():
            if v is None or v == '':
                bucket.pop(k, None)
            else:
                bucket[str(k)] = str(v)
        _write_json(_mcp_secrets_path(root), sec, mode=0o600)
    return dict(ok=True, id=sid, authorized=bool(authorized))


def mcp_delete(root, server_id):
    sid = _valid_id(server_id)
    reg = _read_json(_mcp_registry_path(root), {'servers': []})
    reg['servers'] = [s for s in reg.get('servers', []) if s.get('id') != sid]
    _write_json(_mcp_registry_path(root), reg)
    sec = _read_json(_mcp_secrets_path(root), {})
    sec.pop(sid, None)
    _write_json(_mcp_secrets_path(root), sec, mode=0o600)
    return dict(ok=True, deleted=sid)


def mcp_test_stdio(command, args, env_extra=None, timeout=8):
    """Test a stdio MCP server with JSON-RPC initialize + tools/list."""
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    init_req = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2024-11-05', 'capabilities': {}, 'clientInfo': {'name': 'windesk', 'version': '3.0.0'}}}) + '\n'
    list_req = json.dumps({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}}) + '\n'
    proc = subprocess.Popen(
        [command] + list(args or []),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        text=True,
    )
    try:
        out, err = proc.communicate(init_req + list_req, timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        raise ValueError('MCP 服务测试超时')
    tools = []
    ok = False
    for line in out.splitlines():
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if msg.get('id') == 1 and 'result' in msg:
            ok = True
        if msg.get('id') == 2 and 'result' in msg:
            for t in (msg['result'].get('tools') or []):
                if isinstance(t, dict) and t.get('name'):
                    tools.append(str(t['name']))
    return dict(ok=ok, tools=tools, stderr=(err or '')[:200])


def codex_mcp_args(root):
    """Return -c mcp_servers.<id>... CLI overrides for enabled & authorized servers (never touches config.toml)."""
    args = []
    reg = _read_json(_mcp_registry_path(root), {'servers': []})
    for s in reg.get('servers', []):
        if not (s.get('enabled') and s.get('authorized')):
            continue
        args.extend(server_args(s))
    return args


def server_args(s):
    args = []
    sid = s.get('id')
    if s.get('transport') == 'stdio' and s.get('command'):
        args.extend(['-c', f'mcp_servers.{sid}.command={json.dumps(s["command"])}'])
        if s.get('args'):
            args.extend(['-c', f'mcp_servers.{sid}.args={json.dumps(s["args"])}'])
    elif s.get('transport') == 'http' and s.get('url'):
        args.extend(['-c', f'mcp_servers.{sid}.url={json.dumps(s["url"])}'])
    return args
