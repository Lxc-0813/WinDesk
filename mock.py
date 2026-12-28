import json, sys, time, uuid, threading
from pathlib import Path
db = Path('ids.json')
ids = json.loads(db.read_bytes()) if db.exists() else {}
cwd = 'C:\\Projects\\AI-Worker'

def emit(**k):
    print(json.dumps(k), flush=True)

def stream(m, **p):
    emit(method=m, params={**p, 'threadId': tid, 'turnId': unique})

def run():
    stream('item/started', item=dict(id='a', type='agentMessage', text=''))
    stream('item/reasoning/textDelta', delta='PRIVATE_SAMPLE', itemId='rr')
    stream('item/agentMessage/delta', delta='你好', itemId='a')
    time.sleep(0.45)
    stream('item/agentMessage/delta', delta='，世界', itemId='a')
    stream('item/completed', item=dict(type='agentMessage', id='a', text='你好，世界', phase='commentary'))
    stream('item/started', item=dict(type='commandExecution', id='b', command='hostname'))
    stream('item/commandExecution/outputDelta', itemId='b', delta='WIN-DEV')
    time.sleep(0.7)
    if 'slow' in text:
        time.sleep(8)
    stream('item/completed', item=dict(type='commandExecution', id='b', command='hostname', aggregatedOutput='WIN-DEV\n' + cwd, exitCode=0))
    stream('item/completed', item=dict(type='agentMessage', text='答复' + str(len(ids[tid])), id='c', phase='final_answer'))
    stream('turn/completed', turn=dict(id=unique, status='completed'))
for line in sys.stdin:
    q = json.loads(line)
    m = q['method']
    a = q.get('params') or {}
    if 'id' not in q:
        continue
    r = {}
    if m in ['thread/start', 'thread/resume', 'thread/read']:
        tid = a.get('threadId', str(uuid.uuid4()))
        cwd = a.get('cwd', cwd)
        if m != 'thread/start':
            assert tid in ids
        else:
            ids[tid] = []
        r = {'thread': {'id': tid, 'cwd': cwd}, 'model': 'test', 'sandbox': {'type': 'workspaceWrite' if a.get('sandbox') == 'workspace-write' else 'readOnly'}}
    elif m == 'turn/start':
        unique = str(uuid.uuid4())
        text = a['input'][0]['text']
        ids[tid].append(text)
        db.write_text(json.dumps(ids))
        r = {'turn': {'id': unique}}
    elif m == 'fs/readDirectory':
        r = {'entries': [{'isDirectory': True, 'fileName': '中文目录'}, {'isDirectory': False, 'fileName': 'test'}]}
    elif m == 'thread/list':
        r = dict(data=[dict(id=i, cwd=cwd, preview='test', source='exec') for i in ids])
    elif m == 'thread/turns/list':
        r = dict(data=[dict(id=str(uuid.uuid4()), items=[dict(type='userMessage', content=[dict(type='text', text=x)])]) for x in ids[tid]])
    elif m == 'turn/interrupt':
        stream('turn/completed', turn=dict(id=unique, status='interrupted'))
        break
    emit(id=q['id'], result=r)
    if m == 'turn/start':
        threading.Thread(target=run, daemon=True).start()
