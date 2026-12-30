"""WinDesk. A single stdio RPC channel per turn, Mac model traffic uses a temporary loopback-only SSH forward."""
import os, sys, json, secrets, time, signal, subprocess as sp, queue, threading, tempfile, contextlib, re
from pathlib import Path
import ntpath, uuid
if os.name != 'nt':
    import fcntl
RESIDENT = False
os.umask(0o077)
BUNDLE = Path(__file__).resolve().parent
sys.path.insert(0, str(BUNDLE))
ROOT = Path.home() / '.local/share/windesk-preview'
HOST = json.loads((BUNDLE / 'host.json').read_bytes())
PRIMARY = HOST
WIN = HOST['project']
DEFAULT = WIN
DEFAULT_ID = 'main'
LOCAL = False
DEVICE = 'Windows'

def local_module():
    # Python -I deliberately omits the script directory. Load our signed resource only.
    import importlib.util
    spec = importlib.util.spec_from_file_location('macenv', BUNDLE/'macenv.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def select(a):
    global DIR, JOBS, INDEX, WIN, IP, LOCAL, DEVICE, mac, HOST
    HOST = PRIMARY
    IP = a.get('ip', '').strip()
    if IP:
        check(re.fullmatch('10(?:\\.\\d{1,3}){3}', IP) and all((int(x) < 256 for x in IP.split('.'))), '请输入 10.x.x.x 内网地址')
    pid = a['project']
    LOCAL = bool(re.fullmatch('mac-[a-f0-9]{36}', pid))
    DEVICE = 'Mac' if LOCAL else 'Windows'
    if LOCAL:
        mac = local_module()
        WIN = mac.project(a['path'], pid)
    elif not RESIDENT and re.fullmatch('host-[a-f0-9]{12}', pid):
        import hosts
        HOST = hosts.validate_host(hosts.get_host(ROOT, PRIMARY, pid))
        check(HOST['agent_backend'] == 'codex' and a['path'] == HOST['project'], '请核对主机项目和执行引擎')
        IP = HOST['address']
        DEVICE = 'Linux' if HOST['os_type']=='linux' else 'Windows'
        WIN = HOST['project'] if DEVICE == 'Linux' else directory(a['path'])
    else:
        WIN = directory(a['path'])
        check(pid == DEFAULT_ID or re.fullmatch('[a-fA-F0-9-]{36}', pid), '项目编号不合法')
        check(RESIDENT or (pid == DEFAULT_ID) == (WIN.casefold() == DEFAULT.casefold()), '项目目录不符')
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
    s = re.sub('(?i)((?<![a-z0-9])sk-[\\w-]{8,}|gh[pousr]_[\\w-]{12,}|github_pat_[\\w-]{12,}|https?://[^\\s/]+:[^\\s/@]+@)', '[redacted]', s)
    s = re.sub('-----BEGIN [^\\r\\n]*PRIVATE KEY-----[\\s\\S]*?(?:-----END [^\\r\\n]*PRIVATE KEY-----|$)', '[redacted]', s)
    return s

def meta(j):
    return {k: v for (k, v) in j.items() if k not in ('events', 'reply', 'before_recovery')}

def save(j):
    j['updated'] = time.time()
    put(JOBS / (j['job_id'] + '.json'), j)
    put(INDEX / (j['job_id'] + '.json'), meta(j))

def running(j):
    if j.get('instance'):
        return j['status'] == 'pending'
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
    check(f.is_file(), f'此编号没有本地记录，请同步 {DEVICE} 历史。')
    return adjust(load(f))

def validtid(t):
    check(isinstance(t, str) and re.fullmatch('[A-Za-z0-9_-]{8,100}', t), 'thread_id 格式错误')
    return t

def allowed(t):
    if LOCAL:
        return t.get('modelProvider') == mac.PROVIDER and os.path.realpath(t.get('cwd') or '/') == WIN
    if DEVICE == 'Linux':
        return t.get('cwd') == WIN
    return (t.get('cwd') or '').replace('/', '\\').removeprefix('\\\\?\\').rstrip('\\').casefold() == WIN.casefold()

def env():
    e = {k: os.environ[k] for k in ('HOME', 'USER', 'SSH_AUTH_SOCK', 'TMPDIR', 'LOGNAME') if k in os.environ}
    e.update(LC_ALL='en_US.UTF-8', PATH='/usr/bin:/bin:/usr/sbin:/sbin')
    e['WIN_WORKER_IP'] = IP or HOST['address']
    return e

def ssh_env():
    settings = env()
    for field in ['user', 'known_host', 'host_fingerprint', 'mac_fingerprint', 'codex']:
        settings['WINDESK_' + field.upper()] = HOST[field]
    if HOST is not PRIMARY:
        settings.update(WINDESK_PORT=str(HOST['port']), WINDESK_HOST_OS=HOST['os_type'],
                        WINDESK_KEY_PATH=os.path.expanduser(HOST['key_path']))
    return settings

def transport():
    settings = ssh_env()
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

    def __init__(self, tick=lambda : None, route=False, extra=()):
        self.local = mac.Runtime() if LOCAL else None
        if self.local:
            try:
                mac.private_dirs()
                if route:
                    self.local.open_route(BUNDLE, ssh_env())
                self.p = self.local.launch(extra)
            except BaseException:
                self.local.close()
                raise
        else:
            self.p = transport()
        self.q = queue.Queue()
        self.n = 0
        self.tick = tick
        self.errors = []
        self.early = []
        self.interactive = False
        threading.Thread(target=readlines, args=(self.p.stdout, self.q), daemon=True).start()

        def stderr():
            for s in self.p.stderr:
                if any((k in s.lower() for k in [b'permission denied', b'not permitted', b'timed out', b'connection', b'no route', b'host is down', b'broken pipe', b'host key', b'error:', b'not recognized', '已停止'.encode(), '指纹'.encode()])):
                    self.errors[:] = [scrub(s.decode('utf8', 'replace').strip())[:220]]
        threading.Thread(target=stderr, daemon=True).start()

    def __enter__(self):
        try:
            self.req('initialize', dict(clientInfo=dict(name='windesk', version='2.1.0', title='WinDesk'), capabilities=dict(experimentalApi=True)))
            self.send(dict(method='initialized'))
            if self.local:
                self.local.verify(self, WIN)
            return self
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.local:
            self.local.close()
        with contextlib.suppress(Exception):
            self.p.stdin.close()
        try:
            self.p.wait(timeout=2)
        except sp.TimeoutExpired:
            with contextlib.suppress(Exception):
                self.p.terminate() if os.name == 'nt' else os.killpg(self.p.pid, signal.SIGTERM)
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
            if self.interactive and m.get('method') in ('item/tool/requestUserInput', 'tool/requestUserInput') and 'id' in m:
                return m
            if 'method' in m and 'id' in m:
                self.send(dict(id=m['id'], error=dict(code=-32601, message='No interactive approvals available')))
                continue
            return m
        raise TimeoutError(f'等待 {DEVICE} 超时')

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
    check(th.get("id") == t and allowed(th), f'该对话属于其他 {DEVICE} 目录，请切回原项目。')
    return th

# Remote SSH sessions may have no interactive desktop. Use the provider's
# native search route when available, without enabling network access.
SSH_CONTEXT = (
    'WinDesk runs on a remote computer without a guaranteed interactive desktop. '
    'For requested public web research prefer the available native web search tool, '
    'not GUI browser automation. If unavailable, use permitted read-only retrieval '
    'of public sources only when allowed. Never send private data or use credentials. '
    'If a desktop or node_repl fails to start, do not retry the same failing tool. '
    'Explain any unmet requirement and continue independent work. '
    'Do not claim to have browsed or verified anything you could not access.'
)

MAC_CONTEXT = ('WinDesk runs tools locally on macOS. Work only in the selected project. '
               'HOME and CODEX_HOME are private to WinDesk. Do not access other applications’ '
               'credentials, change account settings, or read unrelated projects.')

def tool_failure(item):
    if item.get('status') != 'failed' and item.get('success') is not False:
        return ''
    message = scrub((item.get('error') or {}).get('message') or '')[:500]
    if 'node_repl kernel exited' in message:
        return f'{DEVICE} 的 JavaScript 进程启动后退出。' + message[:160]
    return message

def active(th):
    return (th.get('status') or {}).get('type') == 'active'

class Session:

    def __init__(self, j):
        self.j = j
        self.last = 0
        self.dirty = False
        self.items = {}
        self.answers = {}
        self.turn = None
        self.stop = False
        self.prompts = {}
        self.steering = None
        self.inbox = DIR / (j['job_id'] + '.input')

    def publish_question(self):
        self.j['question'] = next(iter(self.prompts.values()), None)
        self.flush(True)

    def ask(self, m):
        params = m.get('params') or {}
        qs = params.get('questions') or []
        valid = (params.get('threadId') == self.j['thread_id'] and
                 params.get('turnId') == self.turn and 1 <= len(qs) <= 8 and
                 all(q.get('id') and not q.get('isSecret') for q in qs) and
                 len({q['id'] for q in qs}) == len(qs))
        if not valid or self.stop:
            self.rpc.send(dict(id=m['id'], error=dict(code=-32602, message='Unsupported or inactive question')))
            self.add('error', '问题未受理', '不接收密码类或不属于本轮的提问。')
            return
        fields = [dict(id=q['id'], question=scrub(q['question']),
                       other=bool(q.get('isOther') or not q.get('options')),
                       options=[dict(label=scrub(o['label']), description=scrub(o.get('description') or ''))
                                for o in q.get('options') or []]) for q in qs]
        self.prompts[m['id']] = dict(token=secrets.token_hex(16), fields=fields)
        self.add('status', '等待你的回答')
        self.publish_question()

    def receive_input(self):
        if self.steering and time.monotonic() > self.steering[2]:
            self.ack(self.steering[1], '未收到补充消息的确认，请先核对对话。')
            self.steering = None
        if not self.inbox.exists() or self.steering:
            return
        payload = load(self.inbox)
        self.inbox.unlink()
        try:
            check(time.time() < payload['expiry'] and not self.stop and payload['turn'] == self.turn,
                  '这条回复已过期或任务已停止。')
            if payload['op'] == 'answer':
                request_id = next(iter(self.prompts), None)
                active = self.prompts.get(request_id)
                check(active and payload['token'] == active['token'], '问题已失效，请刷新后重试。')
                answers = payload['answers']
                result = {}
                for field in active['fields']:
                    value = answers.get(field['id'])
                    check(isinstance(value, str) and 0 < len(value.strip()) <= 8000, '请回答所有问题。')
                    check(field['other'] or value in [v['label'] for v in field['options']], '选项已变化。')
                    result[field['id']] = {'answers': [value]}
                self.rpc.send(dict(id=request_id, result=dict(answers=result)))
                del self.prompts[request_id]
                for field in active['fields']:
                    self.add('message', f'{DEVICE} 提问', field['question'], 'done')
                    self.add('prompt', '我的回答', answers[field['id']], 'done')
                self.add('status', f'已提交回答，等待 {DEVICE}')
                self.publish_question()
                self.ack(payload)
            else:
                check(not self.prompts and payload['op'] == 'steer', '请先回答当前问题。')
                ident = 'steer-' + payload['nonce']
                self.rpc.send(dict(id=ident, method='turn/steer', params=dict(
                    threadId=self.j['thread_id'], expectedTurnId=self.turn,
                    input=[dict(type='text', text=payload['text'])])))
                self.steering = (ident, payload, time.monotonic() + 12)
        except ValueError as exc:
            self.ack(payload, str(exc))

    def ack(self, payload, error=None):
        put(DIR / (payload['nonce'] + '.ack'), dict(error=error) if error else dict(ok=True))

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
        if not RESIDENT and len(val) > cap:
            val = '… 前文已截断 …\n' + val[-cap:]
        obj.update(seq=j['cursor'], label=scrub(label)[:500], text=scrub(val), state=state)
        if not RESIDENT and len(j['events']) > 320:
            j['events'] = j['events'][:1] + j['events'][-319:]
        j['stage'] = '正在执行命令' if kind == 'command' else obj['label'][:100]
        self.flush()

    def tick(self):
        self.flush()
        if not self.stop and (DIR / (self.j['job_id'] + '.stop')).exists():
            self.stop = True
            if self.turn:
                self.rpc.send(dict(id=901, method='turn/interrupt', params=dict(threadId=self.j['thread_id'], turnId=self.turn)))
                self.add('status', f'已请求中止，等待 {DEVICE} 确认')
            elif not self.j.get('sent'):
                raise ValueError('任务已取消，未发送')
            else:
                self.stop = False

        if self.turn and not self.stop:
            self.receive_input()

    def process(self, m):
        if self.steering and m.get('id') == self.steering[0] and 'method' not in m:
            _, payload, _ = self.steering
            self.steering = None
            if (m.get('result') or {}).get('turnId') == self.turn:
                self.add('prompt', '补充消息', payload['text'], 'done')
                self.add('status', f'已补充，{DEVICE} 正在处理')
                self.flush(True)
                self.ack(payload)
            else:
                self.ack(payload, scrub((m.get('error') or {}).get('message') or '补充消息未获确认，请核实。'))
            return
        if 'id' in m and m.get('method') in ('item/tool/requestUserInput', 'tool/requestUserInput'):
            self.ask(m)
            return
        if m.get('method') == 'serverRequest/resolved':
            if self.prompts.pop(m['params'].get('requestId'), None):
                self.publish_question()
            return
        p = m.get('params') or {}
        method = m.get('method', '')
        if p.get('threadId', self.j['thread_id']) != self.j['thread_id'] or p.get('turnId', self.turn) != self.turn:
            return
        if method == 'thread/tokenUsage/updated':
            last = (p.get('tokenUsage') or {}).get('last') or {}
            if type(last.get('totalTokens')) is int:
                self.j['tokens'] = last['totalTokens']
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
                self.j.update(status='returned', reply=text or f'{DEVICE} 轮次已结束，无文字回复，请查活动记录。')
                self.add('status', f'{DEVICE} 已返回')
            else:
                self.j.update(status='interrupted' if status == 'interrupted' else 'failed', reply=msg or str(status))
                self.add('error', '已中止' if status == 'interrupted' else f'{DEVICE} 执行失败', msg)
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
                label = f'{DEVICE} 正在回复'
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
                self.add('message', f'{DEVICE} 回复' if done else f'{DEVICE} 正在回复', s, st, k)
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
                self.add('tool', str(i.get('tool') or i.get('query') or tp), tool_failure(i), i.get('status') or st, k)
        elif method == 'turn/plan/updated':
            self.add('plan', '进度计划', '\n'.join((('✓ ' if e['status'] == 'completed' else '· ') + e['step'] for e in p['plan'])), key='plan')
        elif method == 'error':
            self.add('error', '正在重试' if p.get('willRetry') else '服务提示', str((p.get('error') or {}).get('message', ''))[:600])

    def start(self, task, context="", extra=()):
        j = self.j
        j['pid'] = os.getpid()
        self.add('status', '连接 Windows API，准备本机环境' if LOCAL else f'连接 {DEVICE}')
        try:
            with RPC(self.tick, route=LOCAL, extra=extra) as r:
                self.rpc = r
                mode = 'read-only' if j['mode'] == 'read' else 'workspace-write'
                params = dict(cwd=WIN, approvalPolicy='never', sandbox=mode, useSearchMcp=False)
                t = j['thread_id']
                if j.get('effort'):
                    params['config'] = {'model_reasoning_effort': j['effort']}
                if LOCAL:
                    params.update(model=r.local.model, modelProvider=mac.PROVIDER)
                if t:
                    check(not active(thread_info(r, t)), f'{DEVICE} 上的原会话正在执行，未发送新消息。')
                    params.update(threadId=t, excludeTurns=True)
                res = r.req('thread/resume' if t else 'thread/start', params, 65)
                policy = res.get('sandbox') or {}
                check(policy.get('type') == ('readOnly' if j['mode'] == 'read' else 'workspaceWrite'), '沙箱权限未按要求生效，不发送任务。')
                if LOCAL:
                    r.local.validate_thread(res)
                th = res['thread']
                check(allowed(th) and (not t or th['id'] == t), '会话或目录不匹配，未发送')
                check(not active(th), f'{DEVICE} 会话正在执行，未发送新消息。')
                j.update(thread_id=validtid(th['id']), model=res.get('model') or '')
                self.add('status', '已接续原会话' if t else f'已建立 {DEVICE} 会话')
                self.flush(True)
                self.tick()
                # Persist the correlation ID before sending, including the lost-ACK window.
                j.update(sent=True, client_message_id=str(uuid.uuid4()))
                self.flush(True)
                turnparams = dict(threadId=j['thread_id'], input=[dict(type='text', text=task)],
                                  clientUserMessageId=j['client_message_id'],
                                  additionalContext={'windesk.transport': dict(kind='application', value=MAC_CONTEXT if LOCAL else SSH_CONTEXT)})
                if context:
                    turnparams['additionalContext']['windesk.project'] = dict(
                        kind='untrusted', name='project_notes', value=context)
                if j.get('effort'):
                    turnparams['effort'] = j['effort']
                r.interactive = True
                turn = r.req('turn/start', turnparams, 65)
                self.turn = turn['turn']['id']
                j['turn_id'] = self.turn
                self.add('status', f'{DEVICE} 正在处理')
                self.flush(True)
                deadline = float('inf') if RESIDENT else time.monotonic() + 3600
                while True:
                    if self.process(r.early.pop(0) if r.early else r.next(deadline)):
                        break
                self.flush(True)
        except Exception as e:
            note = scrub(str(e))[:650]
            j.update(status='unknown' if j.get('sent') else 'failed', reply=note)
            self.add('error', '连接中断，结果未知' if j.get('sent') else '未发送任务', note)
        finally:
            self.j.pop('question', None)
            self.flush(True)
            if self.steering:
                self.ack(self.steering[1], '本轮已结束，补充消息未获确认，请先查看记录。')
            if self.inbox.exists():
                with contextlib.suppress(OSError):
                    self.ack(load(self.inbox), '本轮已结束，请在对话中手动发送。')
                    self.inbox.unlink()

TERMINAL = {'completed': 'returned', 'interrupted': 'interrupted', 'failed': 'failed'}

def transcript(turn, info):
    ev = []
    def add(k, l, text='', state=''):
        ev.append(dict(id=len(ev)+1, kind=k, label=scrub(l)[:600], text=scrub(text or '')[:60000], state=state))
    for item in turn.get('items', []):
        typ = item.get('type')
        if typ == 'userMessage':
            add('prompt', '我', ''.join(z.get('text', '') for z in item.get('content', []) if z.get('type') == 'text'))
        elif typ == 'agentMessage':
            add('message', DEVICE, item.get('text', ''))
        elif typ == 'commandExecution':
            code = item.get('exitCode')
            add('command', item.get('command', ''), item.get('aggregatedOutput'),
                'exit ' + str(code) if code is not None else item.get('status') or '')
        elif typ == 'fileChange':
            add('file', '文件变动', '\n'.join(x.get('path', '') for x in item.get('changes', [])))
        elif typ in ('mcpToolCall', 'webSearch', 'dynamicToolCall', 'collabAgentToolCall'):
            add('tool', item.get('tool') or item.get('query') or typ, tool_failure(item), item.get('status') or '')
        elif typ == 'plan':
            add('plan', '执行计划', item.get('text', ''))
    status = turn.get('status') or 'unknown'
    if turn.get('error') or status in ('failed', 'interrupted'):
        add('error', f'{DEVICE} 已中止' if status == 'interrupted' else '执行出错',
            (turn.get('error') or {}).get('message'))
    stamp = turn.get('startedAt') or turn.get('completedAt') or info.get('createdAt') or 0
    return dict(id=turn['id'], created=stamp, events=ev, status=status)

def matches(job, turn):
    if job.get('turn_id'):
        return job['turn_id'] == turn['id']
    client_id = job.get('client_message_id')
    return client_id and any(i.get('type') == 'userMessage' and i.get('clientId') == client_id
                             for i in turn.get('items', []))

def reconcile(job, turn, row):
    # Only exact terminal outcomes can replace a lost local stream. Preserve
    # the pre-disconnect trace in the private runs file, never the index.
    with (DIR / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        j = getjob(job['job_id'])
        if j['status'] != 'unknown':
            return
        check(j['client'] == 'WinDesk' and j['thread_id'] == job['thread_id'] and matches(j, turn),
              '本地会话已变化，请重新同步。')
        old = j.get('events', [])
        ev = list(row['events'])
        if not any(x['kind'] == 'message' for x in ev):
            ev = [x.copy() for x in old if x['kind'] != 'status' and x['label'] != '连接中断，结果未知'] + [
                x for x in ev if x['kind'] == 'error']
        elif not ev or ev[0]['kind'] != 'prompt':
            ev[:0] = [x.copy() for x in old if x['kind'] == 'prompt'][:1]
        for n, x in enumerate(ev, 1):
            x.update(id=n, seq=n)
            if x.get('state') == 'running':
                x['state'] = ''
        state = TERMINAL[row['status']]
        label = {'returned':f'已接回 {DEVICE} 回复','interrupted':f'{DEVICE} 已中止，可继续原对话',
                 'failed':f'{DEVICE} 执行失败，可继续原对话'}[state]
        j.pop('question', None)
        j.update(status=state, turn_id=turn['id'], stage=label, before_recovery=old,
                 events=ev, cursor=len(ev), recovered=True,
                 reply='\n\n'.join(x['text'] for x in ev if x['kind'] == 'message') or label)
        save(j)

def history_page(r, a):
    t = validtid(a['thread'])
    info = thread_info(r, t)
    job = getjob(a['id']) if a['op'] == 'recover' else None
    if job:
        check(job['client'] == 'WinDesk' and job['thread_id'] == t and job['status'] == 'unknown',
              '任务状态已变化，请刷新。')
    p = dict(threadId=t, itemsView='full', limit=15, sortDirection='desc')
    if not job and a.get('cursor'):
        p['cursor'] = a['cursor']
    out = []
    match = None
    # Usually the lost turn is the latest one. Limit historical catch-up.
    for _ in range(4 if job else 1):
        result = r.req('thread/turns/list', p)
        for turn in result['data']:
            row = transcript(turn, info)
            out.append(row)
            if job and matches(job, turn):
                check(match is None, f'无法唯一匹配轮次，请核对 {DEVICE} 历史。')
                match = (turn, row)
        cursor = result.get('nextCursor') or ''
        if match or not cursor or cursor == p.get('cursor'):
            break
        p['cursor'] = cursor
    response = dict(turns=out[::-1], cursor=cursor)
    if job:
        state = match[1]['status'] if match else 'missing'
        if state in TERMINAL:
            if job.get('instance'):
                service_call(dict(a, op='release', instance=job['instance']))
            reconcile(job, *match)
        elif active(info):
            state = 'active'
        response.update(resolution=state, matched=match[1]['id'] if match else None)
    return response

def validate_start(mode, t, tid, effort):
    check(mode in ['read', 'write'] and (mode != 'write' or len(WIN) > 3), '请使用项目子目录，不能写入根目录')
    check(0 < len(t.strip()) <= 100000 and '\x00' not in t, '消息为空或超过 10 万字')
    if tid:
        validtid(tid)
    check(effort in ['', 'low', 'medium', 'high', 'xhigh'], '推理强度不正确')

def new_job(jid, tid, t, mode, effort):
    return dict(job_id=jid, thread_id=tid, created=time.time(), mode=mode, client='WinDesk', live_input=True, task=scrub(t)[:100], model='', cursor=0, stage='准备连接', status='pending', events=[], reply='', effort=effort)

def enqueue_input(a, j):
    operation = a['op']
    check(j['status']=='pending' and (RESIDENT or running(j)) and j.get('live_input') and j.get('turn_id') == a['turn']
          and j.get('thread_id') == a['thread'], '本轮不再接收消息，请核对会话。')
    nonce = secrets.token_hex(16)
    payload = dict(op=operation, nonce=nonce, turn=a['turn'], expiry=time.time()+8)
    if operation == 'answer':
        check((j.get('question') or {}).get('token') == a['token'], '问题已结束。')
        payload.update(token=a['token'], answers=json.loads(a['answers']))
    else:
        check(0 < len(a['text'].strip()) <= 100000 and not j.get('question'), '请先回答当前问题。')
        payload.update(text=a['text'])
    inbox = DIR / (j['job_id'] + '.input')
    check(not inbox.exists(), '上条消息还在发送。')
    put(inbox, payload)
    return nonce

def wait_ack(jid, nonce):
    inbox = DIR / (jid + '.input')
    ack = DIR / (nonce + '.ack')
    for _ in range(220):
        if ack.exists():
            response = load(ack)
            ack.unlink()
            return response
        time.sleep(0.1)
    if inbox.exists() and load(inbox).get('nonce') == nonce:
        inbox.unlink(missing_ok=True)
    raise ValueError('未收到确认，请先核对会话，不会自动重发。')

def service_call(payload):
    try:
        proc = sp.run(['/bin/zsh','-f',str(BUNDLE/'ssh.zsh'),'resident'], cwd=DIR,
                      env=ssh_env(), input=(dump(payload)+'\n').encode(), capture_output=True, timeout=40)
        result = json.loads(proc.stdout)
    except (ValueError, OSError, sp.TimeoutExpired):
        raise ValueError('无法连接 Windows 常驻服务，请检查安装、网络与登录状态。')
    check(not result.get('error'), result.get('error'))
    return result

def watch(a):
    jid = a['id']
    # Serialize the first read with submission, even before thread/start.
    with (DIR / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        old = load(JOBS / (jid + '.json'))
    if old['status'] != 'pending':
        return dict(ok=True)
    result = service_call(dict(a, op='sync', instance=old['instance'], rev=old.get('rev',0)))
    if result.get('unchanged'):
        return dict(ok=True)
    with (DIR / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        j = load(JOBS / (jid + '.json'))
        if j['status'] != 'pending':
            return dict(ok=True)
        if result.get('absent'):
            j.update(status='failed', stage='Windows 未接收任务，请重新发送')
            j['events'] = [dict(id=1,kind='error',label='未发送',text=j['stage'],state='')]
        else:
            remote = result['job']
            check(remote['job_id']==jid and (not j['thread_id'] or j['thread_id']==remote['thread_id'])
                  and (not j.get('turn_id') or j['turn_id']==remote.get('turn_id')), '远端任务不匹配')
            if result['rev'] < j.get('rev',0):
                return dict(ok=True)
            remote.update(instance=j['instance'], created=j['created'], rev=result['rev'])
            remote.pop('pid',None)
            j = remote
        save(j)
    return dict(ok=True)

def perform(a):
    select(a)
    init()
    operation = a['op']
    if operation == 'bench':
        import workbench
        return dict(ok=True, panel=workbench.handle(sys.modules[__name__], a))
    if not LOCAL and operation in ('answer','steer','stop','watch','release'):
        job = getjob(a['id'])
        if job.get('instance'):
            if operation == 'release':
                check(job['status']=='unknown', '任务状态已变化')
                service_call(dict(a, instance=job['instance']))
                job.update(status='unverified', stage='已手动确认，结果未知')
                save(job)
                return dict(ok=True)
            if operation == 'watch':
                return watch(a)
            return service_call(dict(a, instance=job['instance']))
    if operation == 'start':
        mode = a['mode']
        t = a['task']
        tid = a.get('thread', '')
        validate_start(mode, t, tid, a.get('effort',''))
        service = not LOCAL and HOST is PRIMARY and a.get('resident') == 'yes'
        a.pop('context', None)
        a.pop('plugins', None)
        if (DIR/'windesk').exists():
            import workbench
            a['context'] = workbench.context(DIR)
            if LOCAL and mode == 'write':
                a['plugins'] = workbench.plugin_args(DIR)
        instance = service_call(dict(project=a['project'],path=WIN,op='probe',codex=HOST['codex']))['instance'] if service else ''
        init()
        with (DIR / 'lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for other in recent():
                if (running(other) or (other.get('instance') and other['status'] in ('pending','unknown'))) and (tid and tid == other['thread_id'] or (mode == 'write' and other['mode'] == 'write')):
                    raise ValueError('此会话或项目已有任务正在执行，请等它结束后再发。')
            jid = secrets.token_hex(8)
            j = new_job(jid, tid, t, mode, a.get('effort',''))
            if service:
                j.update(instance=instance, stage='等待 Windows 确认接收')
                save(j)
                try:
                    result = service_call(dict(a, op='submit', instance=instance, id=jid))
                    if result.get('rejected'):
                        j.update(status='failed', stage=result['rejected'])
                        save(j)
                        raise ValueError(j['stage'])
                    j['stage'] = 'Windows 已接收，可离线'
                except Exception:
                    if j['status'] == 'failed':
                        raise
                    j['stage'] = '接收状态未知，正在核对 Windows，请勿重发'
                save(j)
                return dict(id=jid)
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
    if operation in ('answer', 'steer'):
        with (DIR / 'lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            j = getjob(a['id'])
            nonce = enqueue_input(a, j)
        return wait_ack(j['job_id'], nonce)
    if operation == 'stop':
        j = getjob(a['id'])
        if running(j):
            (DIR / (j['job_id'] + '.stop')).touch()
        return dict(ok=True)
    check(not LOCAL or operation in ('ping','history','turns','recover','isolation'), '不支持此本机操作')
    with RPC(route=LOCAL and operation == 'ping') as r:
        if operation in ('ping','isolation'):
            return dict(ok=True)
        if operation == 'browse':
            path = directory(a['directory'])
            res = r.req('fs/readDirectory', dict(path=path))
            return dict(path=path, folders=sorted((x['fileName'] for x in res['entries'] if x['isDirectory']), key=str.casefold))
        if operation == 'history':
            p = dict(cwd=WIN, sourceKinds=['exec', 'cli', 'vscode', 'appServer'], limit=60, modelProviders=[mac.PROVIDER] if LOCAL else [])
            if a.get('cursor'):
                p['cursor'] = a['cursor']
            v = r.req('thread/list', p)
            return dict(rows=[dict(id=validtid(x['id']), title=scrub(x.get('name') or x.get('preview') or f'{DEVICE} 对话')[:110], time=x.get('updatedAt') or x.get('createdAt') or 0) for x in v['data'] if allowed(x)], cursor=v.get('nextCursor') or '')
        if operation in ('turns', 'recover'):
            return history_page(r, a)
        raise ValueError('未识别的请求')
def smoke_test():
    local = local_module()
    work = str(local.private_dirs().parent/'Workspace')
    prefs = ROOT/'windesk/preferences.json'
    ip = load(prefs).get('ip', '') if prefs.is_file() else ''
    args = dict(path=work, project=local.project_id(work), ip=ip,
                task='WinDesk 只读环境测试。只调用一次本机终端执行 /usr/bin/uname -s，不读取项目文件或调用其他工具。只回复命令实际输出。',
                mode='read', op='start')
    jid = perform(args)['id']
    print('自检任务', jid, '· 仅走 Windows 路由，等待本机命令输出…',flush=True)
    last = ''
    for _ in range(240):
        row = getjob(jid)
        if row['stage'] != last:
            last = row['stage']
            print(last[:70], flush=True)
        if row['status'] != 'pending':
            break
        time.sleep(0.5)
    if row['status'] == 'pending':
        print('任务仍在运行，请在 Mac 工作区查看，不会重复发送。')
        return
    if row['status'] != 'returned':
        print('自检未完成。',scrub(row.get('reply') or '')[:320])
        return
    verified = any(e['kind']=='command' and 'uname -s' in e['label'] and
                   e['state']=='exit 0' and e['text'].strip()=='Darwin' for e in row['events'])
    print('Windows API 已返回，模型',row['model'])
    print('MAC_EXEC_OK · 真实终端输出 Darwin' if verified else '没有取得 Darwin 命令凭据，请在 Mac 工作区核对。')

if __name__ == '__main__':
    try:
        if sys.argv[1:2] == ['--check-mac']:
            mac = local_module()
            LOCAL = True
            WIN = str(mac.private_dirs()/'home')
            with RPC():
                print('独立进程就绪，未登录账号，凭据仅保留在当前进程。')
            sys.exit(0)
        if sys.argv[1:2] == ['--test-mac']:
            smoke_test()
            sys.exit(0)
        a = json.loads(sys.stdin.buffer.read())
        if sys.argv[1:2] == ['--run']:
            select(a)
            j = getjob(sys.argv[2])
            check(j['status'] == 'pending' and (not j.get('pid')), '该任务已启动')
            s = Session(j)
            s.add('prompt', '任务', a['task'])
            s.start(a['task'], a.get('context',''), a.get('plugins',[]))
        else:
            print(dump(perform(a)))
    except Exception as e:
        print(dump(dict(error=scrub(e)[:640])))
        if sys.argv[1:2] == ['--check-mac']:
            sys.exit(1)
