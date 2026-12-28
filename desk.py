"""WinDesk. A single stdio RPC channel per turn, no listening socket."""
import os, sys, json, secrets, time, signal, subprocess as sp, queue, threading, tempfile, fcntl, contextlib, re
from pathlib import Path
import ntpath
os.umask(0o077)
BUNDLE = Path(__file__).resolve().parent
ROOT = Path.home() / '.local/share/win-worker'
HOST = json.loads((BUNDLE / 'host.json').read_bytes())
WIN = HOST['project']
DEFAULT = WIN
DEFAULT_ID = 'main'

def select(a):
    global DIR, JOBS, INDEX, WIN, IP
    IP = a.get('ip', '').strip()
    if IP:
        check(re.fullmatch('10(?:\\.\\d{1,3}){3}', IP) and all((int(x) < 256 for x in IP.split('.'))), '请输入 10.x.x.x 内网地址')
    WIN = directory(a['path'])
    pid = a['project']
    check(pid == DEFAULT_ID or re.fullmatch('[a-fA-F0-9-]{36}', pid), '项目编号不合法')
    check((pid == DEFAULT_ID) == (WIN.casefold() == DEFAULT.casefold()), '项目目录不符')
    DIR = ROOT / 'activity' if pid == DEFAULT_ID else ROOT / 'windesk' / pid
    JOBS = DIR / 'runs'
    INDEX = DIR / 'index'

def directory(s):
    s = ntpath.normpath(s.strip())
    check(re.fullmatch('[a-zA-Z]:\\\\[^:*?"<>|\\x00-\\x1f]*', s) and (not any((x.endswith((' ', '.')) for x in s.split('\\')))), '请填写 Windows 本地绝对路径')
    return s

def check(ok, msg):
    if not ok:
        raise ValueError(msg)

def init():
    for d in [DIR, JOBS, INDEX]:
        d.mkdir(parents=True, exist_ok=True, mode=0o700)

def dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(',', ':'))

def put(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(dump(value).encode())
        f.flush()
        os.replace(f.name, path)

def load(p):
    return json.loads(p.read_bytes())

def scrub(s):
    s = re.sub('\\x1b\\[[0-9;?]*[A-Za-z]', '', str(s))
    s = re.sub('(?i)(bearer\\s+|(?:api[_-]?key|password|secret|access_token|authorization)\\s*["\\x27]?\\s*[:=]\\s*["\\x27]?)([^\\s",}]+)', '\\1[redacted]', s)
    s = re.sub('(?i)(sk-[\\w-]{8,}|gh[pousr]_[\\w-]{12,}|github_pat_[\\w-]{12,}|https?://[^\\s/]+:[^\\s/@]+@)', '[redacted]', s)
    s = re.sub('-----BEGIN [^\\r\\n]*PRIVATE KEY-----[\\s\\S]*?(?:-----END [^\\r\\n]*PRIVATE KEY-----|$)', '[redacted]', s)
    return s

def meta(j):
    return {k: v for (k, v) in j.items() if k not in ('events', 'reply')}

def save(j):
    j['updated'] = time.time()
    put(JOBS / (j['job_id'] + '.json'), j)
    put(INDEX / (j['job_id'] + '.json'), meta(j))

def running(j):
    if j['status'] != 'pending':
        return False
    if time.time() - j['updated'] < 45:
        return True
    try:
        os.kill(j.get('pid') or 99999999, 0)
    except ProcessLookupError:
        return False
    return time.time() - j['updated'] < 180

def adjust(j):
    if j['status'] == 'pending' and (not running(j)):
        j.update(status='unknown', stage='本机观察已中断，请核对远端，勿重复提交')
    return j

def recent():
    return sorted((adjust(load(f)) for f in INDEX.glob('*.json')), key=lambda j: -j['created'])

def getjob(jid):
    check(isinstance(jid, str) and re.fullmatch('[a-f0-9]{16}', jid), 'job_id 格式错误')
    f = JOBS / (jid + '.json')
    check(f.is_file(), '此编号没有本地记录，请同步 Windows 历史。')
    return adjust(load(f))

def validtid(t):
    check(isinstance(t, str) and re.fullmatch('[A-Za-z0-9_-]{8,100}', t), 'thread_id 格式错误')
    return t

def allowed(t):
    return (t.get('cwd') or '').replace('/', '\\').removeprefix('\\\\?\\').rstrip('\\').casefold() == WIN.casefold()

def env():
    e = {k: os.environ[k] for k in ('HOME', 'USER', 'SSH_AUTH_SOCK', 'TMPDIR', 'LOGNAME') if k in os.environ}
    e.update(LC_ALL='en_US.UTF-8', PATH='/usr/bin:/bin:/usr/sbin:/sbin')
    e['WIN_WORKER_IP'] = IP or HOST['address']
    return e

def transport():
    settings = env()
    for field in ['user', 'known_host', 'host_fingerprint', 'mac_fingerprint', 'codex']:
        settings['WINDESK_' + field.upper()] = HOST[field]
    return sp.Popen(['/bin/zsh', '-f', str(BUNDLE / 'ssh.zsh')], cwd=DIR, env=settings, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE, start_new_session=True)

def readlines(pipe, q):
    try:
        for line in pipe:
            try:
                obj = json.loads(line)
            except (ValueError, UnicodeError):
                continue
            if isinstance(obj, dict):
                q.put(obj)
    finally:
        q.put(None)

class RPC:

    def __init__(self, tick=lambda : None):
        self.p = transport()
        self.q = queue.Queue()
        self.n = 0
        self.tick = tick
        self.errors = []
        self.early = []
        threading.Thread(target=readlines, args=(self.p.stdout, self.q), daemon=True).start()

        def stderr():
            for s in self.p.stderr:
                if any((k in s.lower() for k in [b'permission denied', b'not permitted', b'timed out', b'connection', b'no route', b'host key', b'error:', b'not recognized', '已停止'.encode(), '指纹'.encode()])):
                    self.errors[:] = [scrub(s.decode('utf8', 'replace').strip())[:220]]
        threading.Thread(target=stderr, daemon=True).start()

    def __enter__(self):
        try:
            self.req('initialize', dict(clientInfo=dict(name='windesk', version='1.0.0', title='WinDesk'), capabilities=dict(experimentalApi=False)))
            self.send(dict(method='initialized'))
            return self
        except BaseException:
            self.close()
            raise

    def close(self):
        with contextlib.suppress(Exception):
            self.p.stdin.close()
        try:
            self.p.wait(timeout=2)
        except sp.TimeoutExpired:
            with contextlib.suppress(Exception):
                os.killpg(self.p.pid, signal.SIGTERM)
            with contextlib.suppress(Exception):
                self.p.wait(timeout=2)

    def __exit__(self, *a):
        self.close()

    def send(self, d):
        self.p.stdin.write((dump(d) + '\n').encode())
        self.p.stdin.flush()

    def next(self, until):
        while time.monotonic() < until:
            self.tick()
            try:
                m = self.q.get(timeout=0.2)
            except queue.Empty:
                continue
            if m is None:
                raise RuntimeError('SSH / Codex 连接关闭。' + ' '.join(self.errors))
            if 'method' in m and 'id' in m:
                self.send(dict(id=m['id'], error=dict(code=-32601, message='No interactive approvals available')))
                continue
            return m
        raise TimeoutError('等待 Windows 超时')

    def req(self, method, params, timeout=22):
        self.n += 1
        n = self.n
        self.send(dict(method=method, id=n, params=params))
        deadline = time.monotonic() + timeout
        while True:
            m = self.next(deadline)
            if m.get('id') == n:
                if 'error' in m:
                    raise RuntimeError(method + ' ' + scrub(m['error'].get('message', '请求失败'))[:450])
                return m['result']
            if 'method' in m and method == 'turn/start':
                self.early.append(m)

def thread_info(r, t):
    th = r.req('thread/read', dict(threadId=validtid(t)))['thread']
    check(allowed(th), '该对话属于其他 Windows 目录，请切回原项目。')
    return th

class Session:

    def __init__(self, j):
        self.j = j
        self.last = 0
        self.dirty = False
        self.items = {}
        self.answers = {}
        self.turn = None
        self.stop = False

    def flush(self, force=False):
        now = time.monotonic()
        if force or now - self.last > (0.12 if self.dirty else 8):
            save(self.j)
            self.last = now
            self.dirty = False

    def add(self, kind, label, text='', state='', key=None, append=False):
        j = self.j
        j['cursor'] += 1
        self.dirty = True
        obj = self.items.get(key) if key else None
        if not obj:
            obj = dict(id=j['cursor'], at=time.time(), kind=kind, label=label, text='', state='')
            j['events'].append(obj)
            if key:
                self.items[key] = obj
        val = (obj['text'] if append else '') + text
        cap = 16000 if kind == 'command' else 60000
        if len(val) > cap:
            val = '… 前文已截断 …\n' + val[-cap:]
        obj.update(seq=j['cursor'], label=scrub(label)[:500], text=scrub(val), state=state)
        if len(j['events']) > 320:
            j['events'] = j['events'][:1] + j['events'][-319:]
        j['stage'] = '正在执行命令' if kind == 'command' else obj['label'][:100]
        self.flush()

    def tick(self):
        self.flush()
        if not self.stop and (DIR / (self.j['job_id'] + '.stop')).exists():
            self.stop = True
            if self.turn:
                self.rpc.send(dict(id=901, method='turn/interrupt', params=dict(threadId=self.j['thread_id'], turnId=self.turn)))
                self.add('status', '已请求中止，等待 Windows 确认')
            elif not self.j.get('sent'):
                raise ValueError('任务已取消，未发送')
            else:
                self.stop = False

    def process(self, m):
        p = m.get('params') or {}
        method = m.get('method', '')
        if p.get('threadId', self.j['thread_id']) != self.j['thread_id'] or p.get('turnId', self.turn) != self.turn:
            return
        if method == 'turn/completed':
            t = p['turn']
            if t.get('id') != self.turn:
                return
            status = t.get('status')
            msg = scrub((t.get('error') or {}).get('message', ''))[:850]
            if status == 'completed':
                text = '\n\n'.join((x[0] for x in self.answers.values() if x[1] in ('final_answer', 'partial_answer')))
                if not text:
                    text = '\n\n'.join((x[0] for x in self.answers.values()))
                self.j.update(status='returned', reply=text or 'Windows 轮次已结束，无文字回复，请查活动记录。')
                self.add('status', 'Windows 已返回')
            else:
                self.j.update(status='interrupted' if status == 'interrupted' else 'failed', reply=msg or str(status))
                self.add('error', '已中止' if status == 'interrupted' else 'Windows 执行失败', msg)
            return True
        if method in ['item/agentMessage/delta', 'item/commandExecution/outputDelta', 'item/plan/delta']:
            k = p['itemId']
            prev = self.items.get(k, {})
            if method == 'item/commandExecution/outputDelta':
                kind = 'command'
                label = prev.get('label', '执行命令')
            elif method == 'item/plan/delta':
                kind = 'plan'
                label = '执行计划'
            else:
                kind = 'message'
                label = 'Windows 正在回复'
            self.add(kind, label, p.get('delta', ''), 'running', k, True)
        elif method in ('item/started', 'item/completed'):
            i = p['item']
            k = i.get('id')
            tp = i.get('type')
            done = method == 'item/completed'
            st = 'done' if done else 'running'
            if tp == 'agentMessage':
                s = i.get('text', '') or self.items.get(k, {}).get('text', '')
                if done:
                    self.answers[k] = (scrub(s), i.get('phase'))
                self.add('message', 'Windows 回复' if done else 'Windows 正在回复', s, st, k)
            elif tp == 'commandExecution':
                c = i.get('command', '')
                exitcode = i.get('exitCode')
                if done:
                    st = 'exit ' + str(exitcode) if exitcode is not None else i.get('status', 'done')
                self.add('command', c or '执行命令', i.get('aggregatedOutput') or self.items.get(k, {}).get('text', ''), st, k)
            elif tp == 'fileChange':
                self.add('file', '文件变动', '\n'.join((c.get('path', '') for c in i.get('changes', []))), i.get('status') or st, k)
            elif tp == 'plan':
                self.add('plan', '执行计划', i.get('text', ''), st, k)
            elif tp in ('mcpToolCall', 'webSearch', 'dynamicToolCall', 'collabAgentToolCall'):
                self.add('tool', str(i.get('tool') or i.get('query') or tp), '', i.get('status') or st, k)
        elif method == 'turn/plan/updated':
            self.add('plan', '进度计划', '\n'.join((('✓ ' if e['status'] == 'completed' else '· ') + e['step'] for e in p['plan'])), key='plan')
        elif method == 'error':
            self.add('error', '正在重试' if p.get('willRetry') else '服务提示', str((p.get('error') or {}).get('message', ''))[:600])

    def start(self, task):
        j = self.j
        j['pid'] = os.getpid()
        self.add('status', '连接 Windows')
        try:
            with RPC(self.tick) as r:
                self.rpc = r
                mode = 'read-only' if j['mode'] == 'read' else 'workspace-write'
                params = dict(cwd=WIN, approvalPolicy='never', sandbox=mode)
                t = j['thread_id']
                if j.get('effort'):
                    params['config'] = {'model_reasoning_effort': j['effort']}
                if t:
                    thread_info(r, t)
                    params.update(threadId=t, excludeTurns=True)
                res = r.req('thread/resume' if t else 'thread/start', params, 65)
                policy = res.get('sandbox') or {}
                check(policy.get('type') == ('readOnly' if j['mode'] == 'read' else 'workspaceWrite'), '沙箱权限未按要求生效，不发送任务。')
                th = res['thread']
                check(allowed(th) and (not t or th['id'] == t), '会话或目录不匹配，未发送')
                j.update(thread_id=validtid(th['id']), model=res.get('model') or '')
                self.add('status', '已接续原会话' if t else '已建立 Windows 会话')
                self.flush(True)
                self.tick()
                j['sent'] = True
                prompt = task
                turnparams = dict(threadId=j['thread_id'], input=[dict(type='text', text=prompt)])
                if j.get('effort'):
                    turnparams['effort'] = j['effort']
                turn = r.req('turn/start', turnparams, 65)
                self.turn = turn['turn']['id']
                j['turn_id'] = self.turn
                self.add('status', 'Windows 正在处理')
                self.flush(True)
                deadline = time.monotonic() + 3600
                while True:
                    if self.process(r.early.pop(0) if r.early else r.next(deadline)):
                        break
                self.flush(True)
        except Exception as e:
            note = scrub(str(e))[:650]
            j.update(status='unknown' if j.get('sent') else 'failed', reply=note)
            self.add('error', '连接中断，结果未知' if j.get('sent') else '未发送任务', note)
        finally:
            self.flush(True)

def perform(a):
    select(a)
    init()
    operation = a['op']
    if operation == 'start':
        mode = a['mode']
        t = a['task']
        tid = a.get('thread', '')
        check(mode in ['read', 'write'] and (mode != 'write' or len(WIN) > 3), '请使用项目子目录，不能写入盘符根目录')
        check(0 < len(t.strip()) <= 100000 and '\x00' not in t, '消息为空或超过 10 万字')
        if tid:
            validtid(tid)
        check(a.get('effort', '') in ['', 'low', 'medium', 'high', 'xhigh'], '推理强度不正确')
        init()
        with (DIR / 'lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for other in recent():
                if running(other) and (tid and tid == other['thread_id'] or (mode == 'write' and other['mode'] == 'write')):
                    raise ValueError('此会话或项目已有任务正在执行，请等它结束后再发。')
            jid = secrets.token_hex(8)
            j = dict(job_id=jid, thread_id=tid, created=time.time(), mode=mode, client='WinDesk', task=scrub(t)[:100], model='', cursor=0, stage='准备连接', status='pending', events=[], reply='', effort=a.get('effort', ''))
            save(j)
            try:
                p = sp.Popen(['/usr/bin/python3', '-I', str(Path(__file__).resolve()), '--run', jid], cwd=DIR, env=env(), stdin=sp.PIPE, stdout=sp.DEVNULL, stderr=sp.DEVNULL, start_new_session=True)
                p.stdin.write(dump(a).encode())
                p.stdin.close()
            except Exception:
                j.update(status='failed', stage='任务未发出')
                save(j)
                raise
        return dict(id=jid)
    if operation == 'stop':
        j = getjob(a['id'])
        if running(j):
            (DIR / (j['job_id'] + '.stop')).touch()
        return dict(ok=True)
    with RPC() as r:
        if operation == 'ping':
            return dict(ok=True)
        if operation == 'browse':
            path = directory(a['directory'])
            res = r.req('fs/readDirectory', dict(path=path))
            return dict(path=path, folders=sorted((x['fileName'] for x in res['entries'] if x['isDirectory']), key=str.casefold))
        if operation == 'history':
            p = dict(cwd=WIN, sourceKinds=['exec', 'cli', 'vscode', 'appServer'], limit=60, modelProviders=[])
            if a.get('cursor'):
                p['cursor'] = a['cursor']
            v = r.req('thread/list', p)
            return dict(rows=[dict(id=validtid(x['id']), title=scrub(x.get('name') or x.get('preview') or 'Windows 对话')[:110], time=x.get('updatedAt') or x.get('createdAt') or 0) for x in v['data'] if allowed(x)], cursor=v.get('nextCursor') or '')
        if operation == 'turns':
            t = validtid(a['thread'])
            info = thread_info(r, t)
            p = dict(threadId=t, itemsView='full', limit=15, sortDirection='desc')
            if a.get('cursor'):
                p['cursor'] = a['cursor']
            result = r.req('thread/turns/list', p)
            out = []
            for (n, turn) in enumerate(result['data']):
                ev = []

                def add(k, l, text, state=''):
                    ev.append(dict(id=len(ev) + 1, kind=k, label=scrub(l)[:600], text=scrub(text or '')[:60000], state=state))
                for item in turn.get('items', []):
                    typ = item.get('type')
                    if typ == 'userMessage':
                        add('prompt', '我', ''.join((z.get('text', '') for z in item.get('content', []) if z.get('type') == 'text')))
                    elif typ == 'agentMessage':
                        add('message', 'Windows', item.get('text', ''))
                    elif typ == 'commandExecution':
                        add('command', item.get('command', ''), item.get('aggregatedOutput'), 'exit ' + str(item.get('exitCode')))
                    elif typ == 'fileChange':
                        add('file', '文件变动', '\n'.join((x.get('path', '') for x in item.get('changes', []))))
                if turn.get('error'):
                    add('error', '执行出错', turn['error'].get('message'))
                stamp = turn.get('startedAt') or turn.get('completedAt') or info.get('createdAt') or 0
                out.append(dict(id=turn['id'], created=stamp, events=ev))
            return dict(turns=out[::-1], cursor=result.get('nextCursor') or '')
        raise ValueError('未识别的请求')
if __name__ == '__main__':
    try:
        a = json.loads(sys.stdin.buffer.read())
        if sys.argv[1:2] == ['--run']:
            select(a)
            j = getjob(sys.argv[2])
            check(j['status'] == 'pending' and (not j.get('pid')), '该任务已启动')
            s = Session(j)
            s.add('prompt', '任务', a['task'])
            s.start(a['task'])
        else:
            print(dump(perform(a)))
    except Exception as e:
        print(dump(dict(error=scrub(e)[:640])))
