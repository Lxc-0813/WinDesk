"""WinDesk 2.4 Local Long-Term Memory with SQLite FTS5 & secret filtering."""
import contextlib
import json
import os
import re
import secrets
import sqlite3
import sys
import time
from pathlib import Path

_COMMON = sys.modules.get('common')


def _scrub(s):
    if _COMMON:
        return _COMMON.scrub(s)
    return str(s or '')


def _has_secret(s):
    text = str(s or '')
    return bool(re.search(
        r'(?i)(-----BEGIN [^\r\n]*PRIVATE KEY-----|(?<![a-z0-9])sk-[\w-]{8,}|gh[pousr]_[\w-]{12,}|github_pat_[\w-]{12,}|bearer\s+[^\s]{8,})',
        text,
    ))


@contextlib.contextmanager
def _db(root):
    p = Path(root) / 'windesk' / 'memory.sqlite'
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with contextlib.closing(sqlite3.connect(p, timeout=10)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute(
            'CREATE TABLE IF NOT EXISTS memories ('
            'id TEXT PRIMARY KEY, scope TEXT, project_id TEXT, host_id TEXT, '
            'category TEXT, title TEXT, content TEXT, tags TEXT, '
            'pinned INTEGER DEFAULT 0, source TEXT, created REAL, updated REAL)'
        )
        conn.execute(
            'CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts '
            'USING fts5(title, content, tags, content=memories, content_rowid=rowid)'
        )
        conn.execute(
            'CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN '
            'INSERT INTO memories_fts(rowid, title, content, tags) VALUES (new.rowid, new.title, new.content, new.tags); END'
        )
        conn.execute(
            'CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN '
            'INSERT INTO memories_fts(memories_fts, rowid, title, content, tags) VALUES(\'delete\', old.rowid, old.title, old.content, old.tags); END'
        )
        with conn:
            yield conn
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass


def _row_to_dict(r):
    return dict(
        id=r['id'],
        scope=r['scope'],
        project_id=r['project_id'],
        host_id=r['host_id'],
        category=r['category'],
        title=r['title'],
        content=r['content'],
        tags=[t for t in (r['tags'] or '').split(',') if t],
        pinned=bool(r['pinned']),
        source=r['source'],
        created=r['created'],
        updated=r['updated'],
    )


def save_memory(root, title, content, scope='global', project_id='', host_id='', category='fact', tags=None, pinned=False, source='manual'):
    raw = f'{title}\n{content}'
    if _has_secret(raw):
        raise ValueError('记忆内容包含疑似密钥/令牌，已拒绝保存')
    now = time.time()
    mid = secrets.token_hex(8)
    tag_str = ','.join(str(t).strip() for t in (tags or []) if str(t).strip())
    with _db(root) as conn:
        conn.execute(
            'INSERT INTO memories VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
            (
                mid, scope, project_id, host_id, category,
                _scrub(title)[:160], _scrub(content)[:8000], _scrub(tag_str)[:300],
                1 if pinned else 0, source, now, now,
            ),
        )
    return dict(ok=True, id=mid)


def list_memories(root, scope='', project_id='', limit=50):
    with _db(root) as conn:
        clauses, params = [], []
        if scope:
            clauses.append('scope=?')
            params.append(scope)
        if project_id:
            clauses.append('(project_id=? OR scope=\'global\')')
            params.append(project_id)
        where = ('WHERE ' + ' AND '.join(clauses)) if clauses else ''
        params.append(int(limit))
        rows = conn.execute(f'SELECT * FROM memories {where} ORDER BY pinned DESC, updated DESC LIMIT ?', params).fetchall()
    return dict(memories=[_row_to_dict(r) for r in rows])


def search_memories(root, query, project_id='', limit=20):
    q = str(query or '').strip()
    if not q:
        return list_memories(root, project_id=project_id, limit=limit)
    safe_q = ' '.join(re.findall(r'[\w\u4e00-\u9fff]+', q))
    if not safe_q:
        return dict(memories=[])
    with _db(root) as conn:
        try:
            rows = conn.execute(
                'SELECT m.* FROM memories m JOIN memories_fts f ON m.rowid = f.rowid '
                'WHERE memories_fts MATCH ? '
                'ORDER BY m.pinned DESC, bm25(memories_fts) LIMIT ?',
                (safe_q, int(limit)),
            ).fetchall()
        except sqlite3.OperationalError:
            like = f'%{q}%'
            rows = conn.execute(
                'SELECT * FROM memories WHERE title LIKE ? OR content LIKE ? OR tags LIKE ? '
                'ORDER BY pinned DESC, updated DESC LIMIT ?',
                (like, like, like, int(limit)),
            ).fetchall()
    out = [_row_to_dict(r) for r in rows]
    if project_id:
        out = [m for m in out if m['scope'] == 'global' or m['project_id'] == project_id]
    return dict(memories=out)


def pin_memory(root, memory_id, pinned=True):
    with _db(root) as conn:
        conn.execute('UPDATE memories SET pinned=?, updated=? WHERE id=?', (1 if pinned else 0, time.time(), memory_id))
    return dict(ok=True, id=memory_id, pinned=bool(pinned))


def delete_memory(root, memory_id):
    with _db(root) as conn:
        conn.execute('DELETE FROM memories WHERE id=?', (memory_id,))
    return dict(ok=True, deleted=memory_id)


def build_memory_context(root, project_id='', max_chars=2000):
    items = list_memories(root, project_id=project_id, limit=15)['memories']
    lines = []
    total = 0
    for m in items:
        line = f"- [{m['category']}] {m['title']}: {m['content'][:240]}"
        if total + len(line) > max_chars:
            break
        lines.append(line)
        total += len(line)
    return '\n'.join(lines)


def export_memories(root):
    return dict(exported_at=time.time(), memories=list_memories(root, limit=1000)['memories'])


def clear_memories(root):
    with _db(root) as conn:
        conn.execute('DELETE FROM memories')
    return dict(ok=True)
