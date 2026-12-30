import json, tempfile, subprocess as sp, time, shutil, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _paths
base = _paths.ROOT
tmp = tempfile.TemporaryDirectory()
h = Path(tmp.name)
shutil.copy(_paths.BACKEND / 'desk.py', h)
shutil.copy(_paths.TESTS / 'mock.py', h)
(h / 'ssh.zsh').write_text('exec /usr/bin/python3 -I "${0:h}/mock.py"')
shutil.copy(_paths.ROOT / 'host.example.json', h / 'host.json')
cwd = 'C:\\Projects\\AI-Worker'

def call(op, project='main', path=cwd, **args):
    req = dict(op=op, project=project, path=path, **args)
    res = sp.run(['/usr/bin/python3', '-I', str(h / 'desk.py')], input=json.dumps(req).encode(), capture_output=True, env={**os.environ, 'HOME': str(h)})
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)

def read(j, pid='main'):
    path = h / '.local/share/windesk-preview' / ('activity' if pid == 'main' else 'windesk/' + pid) / 'runs' / (j + '.json')
    for _ in range(60):
        a = json.loads(path.read_text())
        if a['status'] != 'pending':
            return a
        time.sleep(0.12)
    raise Exception('no reply')
assert call('ping') == {'ok': True}
assert call('browse', directory=cwd)['folders'] == ['中文目录']
j = call('start', task='中文 $ test', mode='read')['id']
a = read(j)
print(a['reply'])
assert a['status'] == 'returned'
t = a['thread_id']
assert t == call('history')['rows'][0]['id']
b = call('turns', thread=t)
assert b['turns'][0]['events'][0]['text'] == '中文 $ test'
assert 'PRIVATE_SAMPLE' not in json.dumps(a)
assert read(call('start', task='接着来', mode='write', thread=t)['id'])['reply'] == '答复2'
j = call('start', task='slow', mode='read', thread=t)['id']
time.sleep(0.6)
assert 'error' in call('start', task='conflict', mode='write', thread=t)
call('stop', id=j)
assert read(j)['status'] == 'interrupted'
pid = 'd9b6360e-0a9d-4794-841d-afcdfa8830ce'
x = call('start', project=pid, path='D:\\课题 1', task='test', mode='read', effort='medium')['id']
assert read(x, pid)['status'] == 'returned'
assert 'error' in call('start', task='test', mode='write', path='D:\\', project=pid)
print('mock passed')

for task, result, status in [
    ('drop', 'completed', 'returned'), ('drop-before-ack', 'completed', 'returned'),
    ('drop-failed', 'failed', 'failed'), ('drop-interrupt','interrupted','interrupted'),
    ('drop-running','inProgress','unknown'), ('drop-mismatch','missing','unknown')]:
    jid = call('start', task=task, mode='write')['id']
    lost = read(jid)
    assert lost['status'] == 'unknown'
    tid = lost['thread_id']
    assert 'error' in call('recover', id=jid, thread=t)
    assert read(jid)['status'] == 'unknown'
    recovered = call('recover', id=jid, thread=tid)
    assert recovered['resolution'] == result, recovered
    final = read(jid)
    assert final['status'] == status
    if status != 'unknown':
        assert final['turn_id'] == recovered['matched'] and final['thread_id'] == tid
        assert final['reply'].endswith("接回测试")
        assert not any(e['label']=='连接中断，结果未知' for e in final['events'])
        assert 'error' in call('recover',id=jid,thread=tid)
    assert json.loads((h/'.local/share/windesk-preview/activity/ids.json').read_text())[tid] == [task]
print('recovery passed')

# Validate the pairing template without SSH, user credentials or the real host.
import build
paired = json.loads((_paths.ROOT / "host.example.json").read_bytes())
for field in ("mac_fingerprint", "host_fingerprint"):
    paired[field] = "SHA256:" + "A" * 43
example = h / "pairing.json"
example.write_text(json.dumps(paired))
assert build.config(example) == paired
for key, value in [
    ("address", "10.0.0.256"),
    ("user", "-invalid"),
    ("project", "C:\\"),
    ("codex", "C:\\Tools\\codex.cmd & echo bad"),
    ("mac_fingerprint", "SHA256:REPLACE_ME"),
    ("extra", "unexpected"),
]:
    example.write_text(json.dumps({**paired, key: value}))
    try:
        build.config(example)
    except ValueError:
        continue
    raise AssertionError(key)
print("config passed")
