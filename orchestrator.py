"""WinDesk Multi-Task Monitor & 3.0 Dual-Machine Multi-Agent DAG Orchestrator."""
import contextlib
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path


@contextlib.contextmanager
def _db(root):
    p = Path(root) / 'windesk' / 'collab.sqlite'
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with contextlib.closing(sqlite3.connect(p, timeout=10)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute(
            'CREATE TABLE IF NOT EXISTS workflows ('
            'id TEXT PRIMARY KEY, goal TEXT, status TEXT, created REAL, updated REAL, summary TEXT)'
        )
        conn.execute(
            'CREATE TABLE IF NOT EXISTS nodes ('
            'id TEXT PRIMARY KEY, workflow_id TEXT, role TEXT, device TEXT, agent TEXT, '
            'mode TEXT, task TEXT, depends_on TEXT, status TEXT, output TEXT, created REAL, updated REAL)'
        )
        with conn:
            yield conn


def list_global_tasks(root, limit=60):
    """Aggregate tasks across Mac, default Windows, and multi-host storage."""
    root = Path(root)
    tasks = []
    locks = {}

    def scan(host_id, project_id, pdir):
        idx = pdir / 'index'
        if not idx.is_dir():
            return
        for f in idx.glob('*.json'):
            try:
                meta = json.loads(f.read_bytes())
            except (ValueError, OSError):
                continue
            status = meta.get('status', 'unknown')
            if status == 'pending' and meta.get('mode') == 'write':
                locks[f'{host_id}:{project_id}'] = meta.get('job_id', '')
            tasks.append(dict(
                job_id=meta.get('job_id', ''),
                host_id=host_id,
                project_id=project_id,
                thread_id=meta.get('thread_id', ''),
                task=str(meta.get('task', ''))[:100],
                mode=meta.get('mode', 'read'),
                status=status,
                stage=meta.get('stage', ''),
                updated=float(meta.get('updated') or meta.get('created') or 0),
                has_question=bool(meta.get('question')),
                has_approval=bool(meta.get('approval')),
            ))

    scan('default', 'main', root / 'activity')
    wd = root / 'windesk'
    if wd.is_dir():
        for child in wd.iterdir():
            if child.is_dir() and (child / 'index').is_dir():
                scan('mac' if child.name.startswith('mac-') else 'default', child.name, child)
    hs = root / 'hosts'
    if hs.is_dir():
        for h in hs.iterdir():
            if h.is_dir():
                for child in h.iterdir():
                    if child.is_dir() and (child / 'index').is_dir():
                        scan(h.name, child.name, child)

    tasks.sort(key=lambda x: -x['updated'])
    return dict(tasks=tasks[:limit], write_locks=locks)


def plan_workflow(goal, devices=None):
    """Create a structured dual-machine, multi-agent execution DAG."""
    g = str(goal or '').strip()
    if not g:
        raise ValueError('协作目标不能为空')
    devs = devices or ['mac', 'windows']
    primary = devs[0]
    secondary = devs[1] if len(devs) > 1 else primary
    return dict(
        goal=g,
        nodes=[
            dict(id='n1', role='architect', device=primary, agent='codex', mode='read', task=f'分析需求并拆分方案：{g}', depends_on=[]),
            dict(id='n2', role='implementer', device=secondary, agent='codex', mode='write', task=f'按方案实现核心改动：{g}', depends_on=['n1']),
            dict(id='n3', role='verifier', device=primary, agent='codex', mode='read', task=f'执行验证与差异审查：{g}', depends_on=['n2']),
        ],
    )


def create_workflow(root, goal, nodes=None):
    plan = plan_workflow(goal) if not nodes else dict(goal=goal, nodes=nodes)
    wid = secrets.token_hex(8)
    now = time.time()
    with _db(root) as conn:
        conn.execute('INSERT INTO workflows VALUES (?,?,?,?,?,?)', (wid, plan['goal'], 'pending', now, now, ''))
        for n in plan['nodes']:
            nid = n.get('id') or secrets.token_hex(4)
            conn.execute(
                'INSERT INTO nodes VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                (
                    f'{wid}:{nid}', wid, n['role'], n.get('device', 'windows'),
                    n.get('agent', 'codex'), n.get('mode', 'read'), n['task'],
                    json.dumps(n.get('depends_on') or []), 'pending', '', now, now,
                ),
            )
    return get_workflow(root, wid)


def get_workflow(root, workflow_id):
    with _db(root) as conn:
        wf = conn.execute('SELECT * FROM workflows WHERE id=?', (workflow_id,)).fetchone()
        if not wf:
            raise ValueError('未找到协作工作流')
        rows = conn.execute('SELECT * FROM nodes WHERE workflow_id=? ORDER BY rowid', (workflow_id,)).fetchall()
    return dict(
        id=wf['id'],
        goal=wf['goal'],
        status=wf['status'],
        created=wf['created'],
        updated=wf['updated'],
        summary=wf['summary'],
        nodes=[
            dict(
                id=r['id'].split(':', 1)[1],
                role=r['role'],
                device=r['device'],
                agent=r['agent'],
                mode=r['mode'],
                task=r['task'],
                depends_on=json.loads(r['depends_on'] or '[]'),
                status=r['status'],
                output=r['output'],
            )
            for r in rows
        ],
    )


def list_workflows(root, limit=20):
    with _db(root) as conn:
        rows = conn.execute('SELECT id FROM workflows ORDER BY updated DESC LIMIT ?', (int(limit),)).fetchall()
    return dict(workflows=[get_workflow(root, r['id']) for r in rows])


def run_workflow_sync(root, workflow_id, executor=None):
    """Run DAG nodes in topological order using the provided executor callback."""
    wf = get_workflow(root, workflow_id)
    done = set()
    outputs = {}
    exec_fn = executor or (lambda node, _ctx: f"[{node['device']}:{node['agent']}] 完成 {node['role']}")
    remaining = list(wf['nodes'])
    with _db(root) as conn:
        conn.execute("UPDATE workflows SET status='running', updated=? WHERE id=?", (time.time(), workflow_id))
    while remaining:
        progressed = False
        for node in list(remaining):
            if all(dep in done for dep in node['depends_on']):
                out = exec_fn(node, outputs)
                with _db(root) as conn:
                    conn.execute(
                        "UPDATE nodes SET status='completed', output=?, updated=? WHERE id=?",
                        (str(out)[:4000], time.time(), f"{workflow_id}:{node['id']}"),
                    )
                done.add(node['id'])
                outputs[node['id']] = out
                remaining.remove(node)
                progressed = True
        if not progressed:
            raise ValueError('工作流依赖存在环或未满足条件')
    summary = '\n'.join(f"- {k}: {str(v)[:200]}" for k, v in outputs.items())
    with _db(root) as conn:
        conn.execute(
            "UPDATE workflows SET status='completed', summary=?, updated=? WHERE id=?",
            (summary, time.time(), workflow_id),
        )
    return get_workflow(root, workflow_id)
