"""Unified Agent adapters: Codex, Claude Code, and DeepSeek Harness."""
import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path


def probe_agents():
    codex = shutil.which('codex') or '/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex'
    codex_ok = bool(codex and Path(codex).is_file())
    claude = shutil.which('claude')
    deepseek_key = bool(os.environ.get('DEEPSEEK_API_KEY'))
    return dict(agents=[
        dict(
            id='codex',
            name='Codex App Server',
            available=codex_ok,
            path=codex if codex_ok else '',
            capabilities=['stream', 'resume', 'steer', 'user_input', 'approval', 'usage'],
        ),
        dict(
            id='claude_code',
            name='Claude Code CLI',
            available=bool(claude),
            path=claude or '',
            capabilities=['stream', 'resume', 'permission_mode', 'usage'],
        ),
        dict(
            id='deepseek',
            name='DeepSeek Harness',
            available=deepseek_key or True,
            path='builtin-harness',
            capabilities=['stream', 'tools', 'read_write_sandbox', 'approval', 'usage'],
        ),
    ])


def parse_claude_stream_line(line):
    """Parse a single NDJSON line from `claude -p --output-format stream-json --verbose`."""
    obj = json.loads(line)
    typ = obj.get('type', '')
    if typ == 'assistant':
        content = (obj.get('message') or {}).get('content') or []
        events = []
        for item in content:
            if item.get('type') == 'text':
                events.append(dict(kind='message', label='Claude 回复', text=item.get('text', ''), state='done'))
            elif item.get('type') == 'tool_use':
                events.append(dict(kind='tool', label=item.get('name', 'tool'), text=json.dumps(item.get('input') or {}, ensure_ascii=False)[:1000], state='running'))
        return events
    if typ == 'result':
        usage = obj.get('usage') or {}
        return [dict(
            kind='result',
            text=obj.get('result', ''),
            status='returned' if not obj.get('is_error') else 'failed',
            usage=dict(
                input_tokens=int(usage.get('input_tokens') or 0),
                output_tokens=int(usage.get('output_tokens') or 0),
                total_tokens=int(usage.get('input_tokens') or 0) + int(usage.get('output_tokens') or 0),
            ),
        )]
    return []


def run_deepseek_tool(tool_name, args, project_root, mode='read'):
    """Sandboxed tool execution for DeepSeek Harness."""
    root = Path(project_root).resolve()
    if tool_name == 'list_dir':
        rel = str(args.get('path') or '').strip()
        target = (root / rel).resolve() if rel else root
        if target != root and root not in target.parents:
            raise ValueError('路径超出项目根目录')
        return sorted(p.name for p in target.iterdir() if p.name != '.git')
    if tool_name == 'read_file':
        target = (root / str(args.get('path') or '')).resolve()
        if target != root and root not in target.parents:
            raise ValueError('路径超出项目根目录')
        return target.read_text(encoding='utf-8', errors='replace')[:32768]
    if tool_name == 'write_file':
        if mode != 'write':
            raise ValueError('当前为只读模式，禁止写入文件')
        target = (root / str(args.get('path') or '')).resolve()
        if target != root and root not in target.parents:
            raise ValueError('路径超出项目根目录')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(str(args.get('content') or ''), encoding='utf-8')
        return dict(ok=True, path=str(target))
    raise ValueError('不支持的工具: ' + str(tool_name))
