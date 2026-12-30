"""User-session Windows worker. Only 'relay' runs under SSH. No listening sockets."""
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import sys
import time

BASE = Path(__file__).resolve().parent
DATA = BASE / 'state'
spec = importlib.util.spec_from_file_location('desk', BASE / 'desk.py')
desk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(desk)
desk.ROOT = DATA
desk.RESIDENT = True


@contextlib.contextmanager
def database():
    DATA.mkdir(exist_ok=True)
    with contextlib.closing(sqlite3.connect(DATA / 'jobs.sqlite', timeout=10)) as db:
        db.row_factory = sqlite3.Row
        with db:
            db.execute('BEGIN IMMEDIATE')
            yield db


def setup():
    with database() as db:
        db.execute('CREATE TABLE IF NOT EXISTS service(instance TEXT PRIMARY KEY, beat REAL)')
        db.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, folder TEXT, project TEXT, '
                   'thread TEXT, mode TEXT, phase TEXT, digest TEXT, request TEXT, snapshot TEXT, rev INTEGER)')
        if not db.execute('SELECT 1 FROM service').fetchone():
            db.execute('INSERT INTO service VALUES (?,0)', (secrets.token_hex(16),))


def update(db, job, phase):
    db.execute('UPDATE jobs SET phase=?, thread=?, snapshot=?, rev=rev+1 WHERE id=?',
               (phase, job['thread_id'], desk.dump(job), job['job_id']))


def persist(job):
    job['updated'] = time.time()
    with database() as db:
        phase = {'pending':'running', 'unknown':'uncertain'}.get(job['status'], 'done')
        update(db, job, phase)


def relay(a):
    op = a['op']
    if op == 'desktop':
        spec_d = importlib.util.spec_from_file_location('desktop_service', BASE / 'desktop_service.py')
        desk_svc = importlib.util.module_from_spec(spec_d)
        spec_d.loader.exec_module(desk_svc)
        return desk_svc.relay(a.get('request') or {})
    desk.select(a)
    desk.check(not desk.LOCAL, '仅支持 Windows 项目')
    folder = desk.WIN.casefold()
    with database() as db:
        svc = db.execute('SELECT * FROM service').fetchone()
        if op == 'probe':
            desk.check(abs(time.time()-svc['beat']) < 10, 'Windows 常驻服务未启动')
            desk.check(a['codex'].casefold() == desk.HOST['codex'].casefold(), 'Windows CLI 路径不匹配')
            return dict(instance=svc['instance'])
        desk.check(a['instance'] == svc['instance'], '服务实例已变化，请核实原任务')
        jid = a['id']
        desk.check(re.fullmatch('[a-f0-9]{16}', jid), '任务编号错误')
        row = db.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
        if row:
            desk.check(row['folder'] == folder and row['project'] == a['project'], '项目不匹配')
        if op == 'submit':
            digest = hashlib.sha256(json.dumps(a, sort_keys=True).encode()).hexdigest()
            if row:
                desk.check(row['digest'] == digest, '任务编号已使用')
                return dict(ok=True)
            desk.check(abs(time.time()-svc['beat']) < 10, '服务已停止')
            mode, task, tid = a['mode'], a['task'], a.get('thread', '')
            desk.validate_start(mode, task, tid, a.get('effort',''))
            if db.execute("SELECT 1 FROM jobs WHERE folder=? AND phase IN ('queued','running','uncertain') "
                          "AND ((thread=? AND ?!='') OR (mode='write' AND ?='write'))",
                          (folder, tid, tid, mode)).fetchone():
                return dict(rejected='Windows 上已有冲突任务')
            job = desk.new_job(jid, tid, task, mode, a.get('effort',''))
            job['stage'] = 'Windows 已接收，等待执行'
            db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,1)',
                       (jid,folder,a['project'],tid,mode,'queued',digest,desk.dump(a),desk.dump(job)))
            return dict(ok=True)
        if op == 'sync':
            if not row:
                # Fence a late submit if the Mac lost power before the acknowledgement.
                db.execute("INSERT INTO jobs(id,folder,project,phase) VALUES (?,?,?,'absent')",
                           (jid,folder,a['project']))
                return dict(absent=True)
            if row['phase'] == 'absent':
                return dict(absent=True)
            job = json.loads(row['snapshot'])
            if row['phase'] in ('queued','running') and abs(time.time()-svc['beat']) >= 10:
                raise ValueError('Windows 服务心跳中断')
            if a.get('rev') == row['rev']:
                return dict(unchanged=True)
            return dict(job=job, rev=row['rev'])
        if op == 'release':
            desk.check(row and row['phase'] in ('uncertain','done'), '任务仍在执行')
            db.execute("UPDATE jobs SET phase='done' WHERE id=?", (jid,))
            return dict(ok=True)
        desk.check(row and row['phase'] in ('running','queued'), '任务已结束')
        job = json.loads(row['snapshot'])
        desk.init()
        if op == 'stop':
            (desk.DIR / (jid+'.stop')).touch()
            return dict(ok=True)
        desk.check(op in ('steer','answer') and row['phase']=='running', '无效操作')
        nonce = desk.enqueue_input(a, job)
    return desk.wait_ack(jid, nonce)


def execute_job(jid):
    with database() as db:
        row = db.execute("SELECT * FROM jobs WHERE id=? AND phase='running'", (jid,)).fetchone()
        if not row:
            return
        a, job = json.loads(row['request']), json.loads(row['snapshot'])
        db.execute('UPDATE jobs SET request=NULL WHERE id=?', (jid,))
    desk.select(a)
    desk.init()
    desk.save = persist
    if os.name == 'nt':
        def launch():
            return subprocess.Popen([desk.HOST['codex'], 'app-server', '--listen', 'stdio://'],
                                    cwd=desk.WIN, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
        desk.transport = launch
    session = desk.Session(job)
    session.add('prompt', '任务', a['task'])
    session.start(a['task'], a.get('context', ''))


def supervise():
    setup()
    children = {}
    while True:
        with database() as db:
            db.execute('UPDATE service SET beat=?', (time.time(),))
            for row in db.execute("SELECT * FROM jobs WHERE phase='running'").fetchall():
                jid = row['id']
                child = children.get(jid)
                if child is not None and child.poll() is None:
                    continue
                # A worker can outlive a supervisor restart. Its OS lock is authoritative.
                with lease('job-'+jid) as acquired:
                    if acquired:
                        orphan(db, row)
                children.pop(jid, None)
            todo = db.execute("SELECT id FROM jobs WHERE phase='queued' ORDER BY rowid LIMIT 4").fetchall()
            for row in todo:
                db.execute("UPDATE jobs SET phase='running' WHERE id=?", (row['id'],))
        for row in todo:
            jid = row['id']
            try:
                children[jid] = subprocess.Popen([sys.executable,'-I',str(BASE/'resident.py'),'run',jid])
            except OSError:
                children[jid] = None
        time.sleep(.4)


@contextlib.contextmanager
def lease(name):
    DATA.mkdir(exist_ok=True)
    with (DATA/(name+'.lock')).open('a+b') as f:
        acquired = False
        try:
            if os.name == 'nt':
                import msvcrt
                f.seek(0)
                if not f.read(1):
                    f.write(b'0')
                    f.flush()
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except (OSError, BlockingIOError):
            pass
        try:
            yield acquired
        finally:
            if acquired and os.name == 'nt':
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def serve():
    with lease('supervisor') as acquired:
        if not acquired:
            raise RuntimeError('服务已经运行')
        supervise()


def run_job(jid):
    with lease('job-'+jid) as acquired:
        if acquired:
            execute_job(jid)


def orphan(db, row):
    job = json.loads(row['snapshot'])
    if job.get('sent'):
        job.update(status='unknown', stage='Windows 执行进程中断，请核对历史，未重发')
        update(db, job, 'uncertain')
    else:
        job.update(status='failed', stage='Windows 执行进程中断，未发送任务')
        update(db, job, 'done')


if __name__ == '__main__':
    action = sys.argv[1]
    if action == 'idle':
        with database() as db:
            if db.execute("SELECT 1 FROM jobs WHERE phase IN ('running','queued')").fetchone():
                sys.exit(1)
    elif action == 'serve':
        serve()
    elif action == 'run':
        run_job(sys.argv[2])
    elif action == 'relay':
        try:
            result = relay(json.loads(sys.stdin.buffer.readline()))
        except Exception as exc:
            result = dict(error=desk.scrub(exc)[:300])
        sys.stdout.buffer.write(json.dumps(result).encode()+b'\n')
