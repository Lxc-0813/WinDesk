"""Isolated test HOME, real Mac CLI and fake Responses API. No upstream access."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _paths
import macenv

requests = []

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get('content-length','0')))
        requests.append((self.path, self.headers.get('Authorization'), raw))
        self.send_response(200)
        self.send_header('Content-Type','text/event-stream')
        self.end_headers()
        def event(typ, **data):
            payload = json.dumps(dict(type=typ,**data))
            self.wfile.write(('event: '+typ+'\ndata: '+payload+'\n\n').encode())
        item = dict(type='message',id='msg_test',role='assistant',phase='final_answer',
                    content=[dict(type='output_text',text='MAC_TEST_OK')])
        event('response.created',response=dict(id='resp_test',status='in_progress'))
        event('response.output_item.added',item=dict(item,content=[]),output_index=0)
        event('response.output_text.delta',delta='MAC_TEST_OK',item_id='msg_test',output_index=0,content_index=0)
        event('response.output_item.done',item=item,output_index=0)
        event('response.completed',response=dict(id='resp_test',output=[item],status='completed',
            usage=dict(input_tokens=10,output_tokens=4,total_tokens=14)))

(_paths.ROOT / '.build').mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(dir=(_paths.ROOT / '.build').resolve()) as td:
    home=Path(td)
    os.environ['HOME']=td
    os.environ['CODEX_HOME']=str(home/'.codex')
    os.environ['OPENAI_API_KEY']='unused_test_sentinel'
    old=home/'.codex'
    old.mkdir()
    (old/'config.toml').write_text('model="old-sentinel"\n')
    (old/'auth.json').write_text('{"OPENAI_API_KEY":"unused_test_sentinel"}')
    old_state={f.name:f.read_bytes() for f in old.iterdir()}
    for f in ['macenv.py','desk.py','common.py','workbench.py','ecosystem.py','memory.py','automation.py','hosts.py','companion.py','project_io.py']:
        shutil.copy(_paths.BACKEND / f, home)
    shutil.copy(_paths.ROOT / 'host.example.json', home / 'host.json')
    script=home/'ssh.zsh'
    script.write_text("echo NO_ROUTE")
    cli=['/usr/bin/python3','-I',str(home/'desk.py')]
    subprocess.run(cli+['--check-mac'],check=True)
    project=home/'本机 Mac 测试'
    project.mkdir()
    pid=macenv.project_id(str(project))
    def call(op, **kwargs):
        req=dict(path=str(project),project=pid,op=op)
        req.update(kwargs)
        return json.loads(subprocess.check_output(cli,input=json.dumps(req).encode(),timeout=45))
    def wait(jid):
        file=home/'.local/share/windesk-preview/windesk'/pid/'runs'/(jid+'.json')
        for _ in range(220):
            row=json.loads(file.read_text())
            if row['status']!='pending':
                return row
            time.sleep(.10)
        raise AssertionError(row['stage'])
    def panel(section, action, **kwargs):
        result = call('bench', section=section,action=action,**kwargs)
        assert 'panel' in result, result
        return result['panel']
    panel('skills','save',key='sample',body='PREVIEW_SKILL_SENTINEL')
    panel('skills','toggle',key='sample',on='yes')
    mid=panel('memory','save',key='Project fact',body='PREVIEW_NOTE_SENTINEL')['rows'][0]['id']
    panel('memory','toggle',key=mid,on='yes')
    panel('memory','save',key='Private',body='UNPINNED_SENTINEL')
    mock=home/'example-mcp.py'
    mock.write_text("""
import json,sys
for line in sys.stdin:
    m=json.loads(line)
    if 'id' not in m: continue
    if m['method']=='initialize':
        data=dict(protocolVersion=m['params']['protocolVersion'],capabilities={'tools':{}},serverInfo=dict(name='test',version='1'))
    elif m['method']=='tools/list':
        data=dict(tools=[dict(name='preview_hello',description='Test',inputSchema=dict(type='object',properties={}))])
    else: data={}
    print(json.dumps(dict(jsonrpc='2.0',id=m['id'],result=data)),flush=True)
""")
    panel('mcp','save',key='sample',body='/usr/bin/python3\n-I\n'+str(mock))
    panel('mcp','toggle',key='sample',on='yes')
    probe=panel('mcp','probe',key='sample')
    assert 'preview_hello' in probe['note'],probe
    print('real app-server MCP discovery passed')
    assert call('isolation')=={'ok':True}
    assert 'error' in call('isolation',path=str(old),project=macenv.project_id(str(old)))
    assert 'error' in call('isolation',project='main')
    assert 'error' in call('ping')
    lost=wait(call('start',task='offline',mode='read')['id'])
    assert lost['status']=='failed' and not lost.get('sent'),lost
    assert not requests
    script.write_text('''[[ "$1" == route ]] || exit 1
echo "READY windesk-test"
read -r line
''')
    # Substitute only the tunnel handshake, using the unmodified CLI, policy checks and bridge.
    source=(home/'macenv.py').read_text()
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        (home/'macenv.py').write_text(source.replace('port = sock.getsockname()[1]','port = '+str(server.server_port)))
        assert call('ping')=={'ok':True}
        assert not requests
        a=wait(call('start',task='local round one',mode='read')['id'])
        print(a['status'],a['reply'][:280],[(x[0],len(x[2])) for x in requests])
        assert a['reply']=='MAC_TEST_OK',str(a['events'])[-550:]
        assert b'PREVIEW_SKILL_SENTINEL' in requests[0][2] and b'PREVIEW_NOTE_SENTINEL' in requests[0][2]
        assert b'UNPINNED_SENTINEL' not in requests[0][2] and b'preview_hello' not in requests[0][2]
        assert panel('collab','read',key=a['job_id'])['text']=='MAC_TEST_OK'
        print('project notes, skills, MCP exclusion for reads and handoff passed')
        t=a['thread_id']
        assert call('history')['rows'][0]['id']==t
        b=wait(call('start',task='local round two',mode='write',thread=t)['id'])
        assert b['thread_id']==t and b['reply']=='MAC_TEST_OK',b['reply']
        assert len(call('turns',thread=t)['turns'])==2
        assert len(requests)==2
        assert b'preview_hello' in requests[1][2], 'MCP tool missing from write turn'
        for p,auth,body in requests:
            assert p=='/v1/responses' and auth=='Bearer PROXY_MANAGED'
            assert b'unused_test_sentinel' not in body and b'old-sentinel' not in body
        server.shutdown()
    assert {f.name:f.read_bytes() for f in old.iterdir()}==old_state
    isolated=home/'Library/Application Support/WinDesk Preview/Local/codex'
    assert not (isolated/'auth.json').exists()
    assert list((isolated/'sessions').rglob('*.jsonl'))
    (isolated/'config.toml').write_text('model_provider="openai"\n')
    assert 'error' in call('isolation')
    print('Mac account separation, fail-closed, history and resume passed')
