"""Preview desktop bridge. The selected project, never model text, scopes each operation."""
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
from urllib.parse import urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parent))
import common
from common import check
import automation
import companion
import ecosystem as eco
import hosts
import memory
import project_io


def context(root):
    items = []
    for s in eco.skills_list(root)['skills']:
        if s['enabled']:
            items.append('[Skill '+s['id']+']\n'+Path(s['path']).read_text())
    for m in memory.list_memories(root, limit=500)['memories']:
        if m['pinned']:
            items.append('[项目记忆] '+m['title']+'\n'+m['content'])
    result = '\n\n'.join(items)
    check(len(result) <= 24000, '项目上下文超过 24000 字，请取消部分启用项')
    return result


def safe_url(value):
    parsed = urlsplit(value)
    check(not parsed.username and not parsed.password and not parsed.fragment and not parsed.query
          and not re.search(r'[\x00-\x20\\]', value), '请使用不含凭据、查询参数和片段的地址')
    return automation.check_url_policy(value, {})


def checked_server(server):
    eco._valid_id(server['id'])
    check(common.scrub(str(server))==str(server), '请勿填写密钥')
    if server['transport']=='http':
        safe_url(server['url'])
        check(len(server['url'])<=400, '地址过长')
    else:
        exe = Path(server['command'])
        check(exe.is_absolute() and exe.is_file() and os.access(exe,os.X_OK), '需要已安装的可执行文件绝对路径')
        check(all(len(arg)<=200 for arg in [str(exe), *server['args']]), '单项上限 200 字')
    return server


def plugin_args(root, only=None):
    result = []
    for s in eco.mcp_list(root)['servers']:
        if s['enabled'] and s['authorized'] and (only is None or only==s['id']):
            checked_server(s)
            result += eco.server_args(s)
    return result


def registry(w,a):
    section, act = a['section'], a['action']
    root, key, body = w.DIR, a.get('key','').strip(), a.get('body','').strip()
    on = a.get('on')=='yes'
    rows, note = [], ''
    if act=='save':
        check(key and body and len(body)<=8000 and common.scrub(body)==body, '请填写名称和正文，限 8000 字，不能包含密钥')
    if section=='skills':
        if act=='save':
            eco.skill_save(root,key,body,False)
        elif act=='toggle':
            eco.skill_toggle(root,key,on)
        elif act=='delete':
            eco.skill_delete(root,key)
        data = eco.skills_list(root)
        for s in data['skills']:
            rows.append(dict(id=s['id'],title=s['id'],detail=s['description'],body=Path(s['path']).read_text(),active=s['enabled']))
        for s in data['templates']:
            if not any(r['id']==s['id'] for r in rows):
                rows.append(dict(id=s['id'],title=s['name'],detail=s['description'],body=s['content'],kind='template'))
    elif section=='memory':
        if act=='save':
            memory.save_memory(root,key,body,scope='project',project_id=a['project'])
        elif act=='toggle':
            memory.pin_memory(root,key,on)
        elif act=='delete':
            memory.delete_memory(root,key)
        for m in memory.list_memories(root,limit=500)['memories']:
            rows.append(dict(id=m['id'],title=m['title'],detail=m['content'],body=m['content'],active=bool(m['pinned'])))
    elif section=='mcp':
        check(w.LOCAL,'请选择 Mac 项目。远端 MCP 由对应设备的 Codex 管理。')
        if act=='save':
            executable,*args = body.splitlines()
            s=dict(id=key,transport='stdio',command=executable,args=args)
            if executable.startswith(('http://','https://')):
                check(not args, 'HTTP 只填写一行地址')
                s=dict(id=key,transport='http',url=executable)
            eco.mcp_save(root,checked_server(s))
        elif act=='delete':
            eco.mcp_delete(root,key)
        elif act=='toggle':
            server=next(s for s in eco.mcp_list(root)['servers'] if s['id']==key)
            if on:
                checked_server(server)
            eco.mcp_save(root,dict(server,authorized=on,enabled=on))
        elif act=='probe':
            extra=plugin_args(root,key)
            check(extra, '请先启用')
            with w.RPC(extra=extra) as rpc:
                servers=rpc.req('mcpServerStatus/list',dict(serverName=key),30)['data']
                tools=next((s.get('tools',{}) for s in servers if s['name']==key),{})
                check(tools,'未检测到可用工具，请检查服务路径或授权')
                note='发现可用工具 · '+', '.join(tools)[:500]
        for s in eco.mcp_list(root)['servers']:
            content=s['url'] or '\n'.join([s['command']]+s['args'])
            rows.append(dict(id=s['id'],title=s['name'],detail=content,body=content,active=s['enabled'] and s['authorized']))
    if act=='save':
        note='已保存。请核对内容后手动启用。'
    return dict(rows=rows,note=note)


def files(w,a):
    op=a['action']
    req=dict(base=w.WIN,action=op,rel=a.get('rel',''))
    if op=='upload':
        path=Path(a['local'])
        req.update(project_io.pack(path))
        req['rel']='/'.join(filter(None,[req['rel'],path.name]))
    if w.LOCAL:
        result=project_io.run(req)
    else:
        helper=base64.b64encode((w.BUNDLE/'project_io.py').read_bytes())
        proc=subprocess.run(['/bin/zsh','-f',str(w.BUNDLE/'ssh.zsh'),'fs-op'],
                            cwd=w.DIR,env=w.ssh_env(),input=helper+b'\n'+w.dump(req).encode(),
                            capture_output=True,timeout=75)
        try:
            result=json.loads(proc.stdout)
        except ValueError:
            raise ValueError('文件通道无法连接，请检查 SSH 和远端 Python 3.9+。'+w.scrub(proc.stderr.decode('utf8','replace'))[-180:])
        check(not result.get('error'),result.get('error'))
        check(proc.returncode==0,'文件通道中断，请刷新确认结果')
    if op=='download':
        result=project_io.store(Path(a['local']),result)
    if op=='upload':
        check(result['digest']==req['digest'],'上传校验失败，请刷新核对')
    if 'text' in result:
        result['text']=w.scrub(result['text'])
    return result


def computer_use(w, a):
    check(not w.LOCAL and w.DEVICE == 'Windows', '请选择远程 Windows 项目。本机 Mac 不使用 Windows Session 0/1 桌面代理。')
    act = a['action']
    if act == 'status':
        req = dict(op='health', params={})
    elif act == 'policy':
        raw = json.loads(a.get('body') or '{}')
        req = dict(op='policy_set', params=raw)
    elif act == 'windows':
        req = dict(op='list_windows', params={})
    elif act == 'focus':
        req = dict(op='focus_window', params=dict(hwnd=int(a['key'])))
    elif act == 'screenshot':
        params = {}
        if a.get('key'):
            params['hwnd'] = int(a['key'])
        req = dict(op='screenshot', params=params)
    elif act == 'browser':
        sub = a.get('sub') or 'browser_status'
        params = json.loads(a.get('body') or '{}')
        req = dict(op=sub, params=params)
    elif act == 'input':
        sub = a.get('sub') or 'mouse_click'
        params = json.loads(a.get('body') or '{}')
        req = dict(op=sub, params=params)
    elif act == 'run':
        steps = json.loads(a.get('body') or '[]')
        req = dict(op='computer_use_run', params=dict(steps=steps, capture_after=True))
    elif act == 'stop':
        req = dict(op='stop', params={})
    else:
        raise ValueError('不支持的远程桌面操作: ' + str(act))

    proc = subprocess.run(
        ['/bin/zsh', '-f', str(w.BUNDLE / 'ssh.zsh'), 'desktop-op'],
        cwd=w.DIR, env=w.ssh_env(), input=w.dump(req).encode('utf-8'),
        capture_output=True, timeout=50,
    )
    try:
        res = json.loads(proc.stdout)
    except ValueError:
        raise ValueError('无法连接 Windows 桌面代理。' + w.scrub(proc.stderr.decode('utf8', 'replace'))[-180:])
    check(not res.get('error'), res.get('error'))

    if act in ('status', 'policy'):
        pol = res.get('policy') or {}
        agent = res.get('agent') or {}
        svc = res.get('service') or {}
        meta = dict(
            computer_use='yes' if pol.get('computer_use_enabled') else 'no',
            screenshot='yes' if pol.get('screenshot_enabled') else 'no',
            browser='yes' if pol.get('browser_enabled') else 'no',
            input='yes' if pol.get('input_enabled') else 'no',
            domains='\n'.join(pol.get('allowed_domains') or []),
            session_id=str(agent.get('session_id', '')),
            service_session=str(svc.get('session_id', '')),
            driver=str(agent.get('driver', '')),
        )
        rows = [
            dict(
                id=str(i),
                title=f"{e.get('op', '')} · {'OK' if e.get('ok') else 'DENIED'}",
                detail=w.scrub(str(e.get('detail', '')))[:160],
            )
            for i, e in enumerate(res.get('audit') or [])
        ]
        note = 'Session 0 ↔ Session 1 桌面代理已就绪' if res.get('ok') else (res.get('error') or '策略已更新')
        return dict(ready=bool(res.get('ok')), note=note, meta=meta, rows=rows)
    if act == 'windows':
        rows = [
            dict(
                id=str(win['hwnd']),
                title=w.scrub(win.get('title', '')),
                detail=f"{win.get('process', '')} · {win.get('width', 0)}×{win.get('height', 0)}",
                active=bool(win.get('active')),
            )
            for win in (res.get('windows') or [])
        ]
        return dict(rows=rows, note=f'发现 {len(rows)} 个可见窗口')
    if act == 'screenshot' or (act == 'browser' and a.get('sub') == 'browser_screenshot'):
        return dict(
            image=res.get('image_b64', ''),
            meta=dict(width=str(res.get('width', '')), height=str(res.get('height', ''))),
            note='已获取 Session 1 截图',
        )
    if act == 'run':
        img = (res.get('screenshot') or {}).get('image_b64')
        text = w.scrub(json.dumps(res.get('steps') or [], ensure_ascii=False, indent=2))
        return dict(text=text, image=img, note='Computer Use 步骤已执行')
    return dict(text=w.scrub(json.dumps(res, ensure_ascii=False, indent=2)), note='操作已执行')


def handle(w,a):
    section, act = a['section'], a['action']
    if section in ('skills','memory','mcp'):
        return registry(w,a)
    if section in ('files','git'):
        return files(w,a)
    if section == 'computer_use':
        return computer_use(w,a)
    if section=='tasks':
        check(not w.LOCAL and w.HOST is w.PRIMARY, '请切换到默认 Windows 主机')
        probe=w.service_call(dict(op='probe',path=w.WIN,project=a['project'],codex=w.HOST['codex']))
        check(probe.get('instance'),'服务未确认')
        return dict(ready=True,note='心跳正常，已为本次启动启用常驻模式。')
    if section=='collab':
        j=w.getjob(a['key'])
        check(j['status']=='returned' and j.get('reply'), '等待原任务完成后再交接')
        return dict(text=w.scrub(j['reply'])[:16000])
    if section=='hosts':
        if act=='save':
            data=json.loads(a['body'])
            check(isinstance(data,dict) and 'id' not in data and data.get('agent_backend','codex')=='codex','请导入不含 id 的 Codex 配对配置')
            check(set(data)<=set(w.PRIMARY)|{'port','os_type','key_path','agent_backend'}, '配置包含多余字段，请勿导入任何密码或私钥')
            hosts.save_host(w.ROOT,w.PRIMARY,data)
        return dict(rows=[dict(id=h['id'],title=h['name'],kind=h['os_type'].title(),path=h['project'],
                               detail=f"{h['user']}@{h['address']} · {h['project']}")
                          for h in hosts.list_hosts(w.ROOT,w.PRIMARY)])
    if section=='automation':
        if act=='save':
            domains=[d.strip().lower() for d in a['body'].splitlines() if d.strip()]
            check(all(re.fullmatch('[a-z0-9.-]+',d) for d in domains),'每行填写一个域名')
            automation.set_policy(w.DIR,dict(allowed_domains=domains,browser_enabled=bool(domains)))
        policy=automation.get_policy(w.DIR)
        allowed=policy.get('allowed_domains',[])
        log=w.DIR/'browser.json'
        history=w.load(log) if log.exists() else []
        if act=='open':
            url=a['key'].strip()
            check(allowed and policy['browser_enabled'] and url.startswith('https://'),'请填写 HTTPS 地址并设置允许域名')
            host=safe_url(url)
            automation.check_url_policy(url,policy)
            subprocess.run(['/usr/bin/open',url],check=True,timeout=10)
            import time
            history=[dict(id=os.urandom(8).hex(),title=host,detail=time.strftime('%Y-%m-%d %H:%M  ·  已请求浏览器打开'))]+history[:29]
            w.put(log,history)
        return dict(text='\n'.join(allowed),rows=history)
    raise ValueError('不支持该操作')


def mobile():
    root=Path.home()/'.local/share/windesk-preview'
    def snapshot():
        tasks=[]
        for path in [root/'activity',*(root/'windesk').glob('*')]:
            for item in (path/'index').glob('*.json'):
                try:
                    j=common.load(item)
                    tasks.append(dict(job_id=j['job_id'],task=j['task'],status=j['status'],stage=j['stage'],
                                      host_id='Mac' if path.name.startswith('mac-') else 'Remote',updated=j['updated']))
                except (ValueError, KeyError, OSError):
                    continue
        return dict(tasks=sorted(tasks,key=lambda j:-j['updated'])[:50],write_locks={})
    with tempfile.TemporaryDirectory() as tmp:
        with companion.make_server(Path(tmp),tasks_fn=snapshot) as server:
            code=companion.create_pair_code(tmp)['code']
            print(server.server_port,code,flush=True)
            threading.Thread(target=server.serve_forever,daemon=True).start()
            sys.stdin.buffer.read(1)
            server.shutdown()


if __name__=='__main__':
    mobile()
