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
    if text == 'ask':
        emit(method='item/tool/requestUserInput',id=45,params=dict(
            threadId=tid,turnId=unique,itemId='input1',
            questions=[dict(id='os',question='使用哪个系统？',isOther=False,
                            options=[dict(label='macOS'),dict(label='Linux')]),
                       dict(id='extra',question='补充说明',options=None)]))
        return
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
    if q.get('id')==45 and 'method' not in q:
        assert q['result']=={'answers':{'os':{'answers':['macOS']},'extra':{'answers':['中文回答']}}}
        stream('serverRequest/resolved',requestId=45)
        stream('item/completed',item=dict(type='agentMessage',text='已收到回答',id='ans',phase='final_answer'))
        stream('turn/completed',turn=dict(id=unique,status='completed'))
        continue
    m = q['method']
    a = q.get('params') or {}
    if 'id' not in q:
        continue
    r = {}
    if m in ['thread/start', 'thread/resume', 'thread/read']:
        tid = a.get('threadId', str(uuid.uuid4()))
        if m=='thread/read' and Path(tid+'.offline').exists():
            Path(tid+'.offline').unlink()
            break
        if m!='thread/read':
            assert a['useSearchMcp'] is False
        cwd = a.get('cwd', cwd)
        if m != 'thread/start':
            assert tid in ids
        else:
            ids[tid] = []
        r = {'thread': {'id': tid, 'cwd': cwd}, 'model': 'test', 'sandbox': {'type': 'workspaceWrite' if a.get('sandbox') == 'workspace-write' else 'readOnly'}}
    elif m == 'turn/start':
        unique = str(uuid.uuid4())
        text = a['input'][0]['text']
        assert a['additionalContext']['windesk.transport']['kind']=='application'
        if text=='带项目技能的常驻任务':
            assert a['additionalContext']['windesk.project']==dict(kind='untrusted',name='project_notes',value='[Skill demo]\nRESIDENT_NOTE')
        assert a['clientUserMessageId']
        ids[tid].append(text)
        db.write_text(json.dumps(ids))
        r = {'turn': {'id': unique}}
        if text.startswith('drop'):
            status={'drop-interrupt':'interrupted','drop-failed':'failed','drop-running':'inProgress'}.get(text,'completed')
            row=dict(id=unique,status=status,startedAt=time.time(),items=[
                dict(type='userMessage',content=[dict(type='text',text=text)],clientId=a['clientUserMessageId']),
                dict(type='agentMessage',text='::browser-complete{title="Encountered browser startup failure"}'),
                dict(type='agentMessage',text='接回测试')])
            if text=='drop-mismatch':
                row.update(id=str(uuid.uuid4()))
            if text=='drop-outage':
                Path(tid+'.offline').touch()
            Path(tid+'.json').write_text(json.dumps(row))
            if text!='drop-before-ack':
                emit(id=q['id'],result=r)
            break
    elif m == 'fs/readDirectory':
        r = {'entries': [{'isDirectory': True, 'fileName': '中文目录'}, {'isDirectory': False, 'fileName': 'test'}]}
    elif m == 'thread/list':
        r = dict(data=[dict(id=i, cwd=cwd, preview='test', source='exec') for i in ids])
    elif m == 'thread/turns/list':
        saved=Path(tid+'.json')
        if saved.is_file():
            r=dict(data=[json.loads(saved.read_text())])
        else:
            r = dict(data=[dict(id=str(uuid.uuid4()), items=[dict(type='userMessage', content=[dict(type='text', text=x)])]) for x in ids[tid]])
    elif m == 'turn/steer':
        assert a['expectedTurnId']==unique and a['threadId']==tid
        msg = a['input'][0]['text']
        if msg == 'reject':
            emit(id=q['id'],error={'message':'任务已结束'})
            continue
        emit(id=q['id'],result={'turnId':unique})
        stream('item/completed',item=dict(type='agentMessage',text='已补充 '+msg,id='steered',phase='commentary'))
        continue
    elif m == 'turn/interrupt':
        stream('turn/completed', turn=dict(id=unique, status='interrupted'))
        break
    emit(id=q['id'], result=r)
    if m == 'turn/start':
        threading.Thread(target=run, daemon=True).start()
