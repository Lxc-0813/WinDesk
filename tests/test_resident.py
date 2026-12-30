"""Offline cross-process test. Persistent worker and throwaway SSH relays."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _paths

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    mac, win = root/'mac', root/'win'
    for folder in (mac, win):
        folder.mkdir()
        shutil.copy(_paths.BACKEND / 'desk.py', folder)
        shutil.copy(_paths.ROOT / 'host.example.json', folder/'host.json')
    for name in 'workbench ecosystem memory common hosts project_io companion automation'.split():
        shutil.copy(_paths.BACKEND / (name+'.py'), mac)
    shutil.copy(_paths.BACKEND / 'resident.py', win)
    shutil.copy(_paths.TESTS / 'mock.py', win)
    (win/'ssh.zsh').write_text('exec /usr/bin/python3 -I "${0:h}/mock.py"')
    (mac/'ssh.zsh').write_text('[[ "$1" == resident ]] || exit 1\nexec /usr/bin/python3 -I "${0:h}/../win/resident.py" relay')
    env = dict(os.environ, HOME=tmp)
    def call(op, **kw):
        req = dict(op=op, project='main', path=r'C:\Projects\AI-Worker', **kw)
        result = sp.run([sys.executable,'-I',str(mac/'desk.py')],input=json.dumps(req).encode(),
                        env=env, stdout=sp.PIPE,check=True, timeout=30)
        return json.loads(result.stdout)
    def read(jid):
        return json.loads((root/'.local/share/windesk-preview/activity/runs'/(jid+'.json')).read_bytes())
    def start(task, **kw):
        result = call('start',resident='yes',task=task,mode='write',**kw)
        assert 'id' in result, result
        return result['id']
    def sync(jid, condition):
        for _ in range(40):
            response = call('watch',id=jid)
            assert response.get('ok'), response
            j = read(jid)
            if condition(j):
                return j
            time.sleep(.15)
        raise AssertionError(j)
    def done(jid):
        return sync(jid, lambda j:j['status']!='pending')
    def serve():
        proc = sp.Popen([sys.executable,'-I',str(win/'resident.py'),'serve'],env=env)
        for _ in range(50):
            if (win/'state/jobs.sqlite').exists():
                time.sleep(.2)
                return proc
            time.sleep(.1)
        raise AssertionError('daemon not ready')
    def remote(payload):
        return json.loads(sp.check_output([sys.executable,'-I',str(win/'resident.py'),'relay'],
                          input=json.dumps(payload).encode()+b'\n',env=env))
    assert 'error' in call('start',resident='yes',task='offline',mode='read')
    proc = serve()
    try:
        jid = start('中文离线任务')
        assert read(jid)['status']=='pending'
        # No Mac process or relay remains connected while the task executes.
        time.sleep(3)
        assert read(jid)['status']=='pending'
        j = done(jid)
        assert j['status']=='returned' and j['reply']=='答复1',j
        assert any(e['kind']=='command' and 'WIN-DEV' in e['text'] for e in j['events'])
        assert 'PRIVATE_SAMPLE' not in json.dumps(j)
        data = dict(op='submit', id=jid, project='main', path=r'C:\Projects\AI-Worker',
                    task='中文离线任务', mode='write', resident='yes',instance=j['instance'])
        assert remote(data)=={'ok':True}
        assert 'error' in remote(dict(data,task='changed'))
        assert 'error' in remote(dict(data,instance='wrong'))
        missing = '1234567812345678'
        assert remote(dict(data,id=missing,op='sync'))['absent']
        assert 'error' in remote(dict(data,id=missing))
        print('offline completion, replay, fencing passed')
        assert call('bench',section='tasks',action='probe')['panel']['ready']
        call('bench',section='skills',action='save',key='demo',body='RESIDENT_NOTE')
        call('bench',section='skills',action='toggle',key='demo',on='yes')
        assert done(start('带项目技能的常驻任务'))['status']=='returned'
        print('resident probe and skill delivery passed')
        jid = start('ask',thread=j['thread_id'])
        q = sync(jid,lambda x:x.get('question'))
        r = call('answer',id=jid,turn=q['turn_id'],thread=q['thread_id'],token=q['question']['token'],
                 answers=json.dumps(dict(os='macOS',extra='中文回答')))
        assert r.get('ok'),r
        assert done(jid)['reply']=='已收到回答'
        jid = start('slow')
        running = sync(jid,lambda x:x.get('turn_id'))
        assert 'error' in call('start',resident='yes',task='second',mode='write')
        assert call('steer', id=jid, thread=running['thread_id'], turn=running['turn_id'], text='补充要求').get('ok')
        sync(jid,lambda x:any(e['text']=='补充要求' for e in x['events']))
        proc.terminate()
        proc.wait(timeout=5)
        proc = serve()
        time.sleep(.6)
        assert call('stop',id=jid).get('ok')
        assert done(jid)['status']=='interrupted'
        print('resident answer, write lock, stop passed')
    finally:
        proc.terminate()
        proc.wait(timeout=5)
