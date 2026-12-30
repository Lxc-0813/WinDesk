"""Exercise the packaged stdin protocol and a simulated second computer, without API access."""
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import unittest
import urllib.request
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _paths
import macenv
import project_io
import workbench


class Panels(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=h=Path(temp.name).resolve()
        self.project=h/'本机'
        self.remote=h/'远端'
        for folder in (self.project, self.remote):
            folder.mkdir()
        for name in 'desk workbench project_io automation companion common hosts macenv memory ecosystem desktop_ipc desktop_win32 desktop_browser desktop_service desktop_agent'.split():
            shutil.copy(_paths.BACKEND / (name+'.py'), h)
        shutil.copy(_paths.ROOT / 'host.example.json', h/'host.json')
        self.primary=json.loads((h/'host.json').read_bytes())
        self.env=dict(HOME=str(h),PATH='/bin:/usr/bin')
        # Test the exact SSH byte stream and loader, substituting the remote root on this Mac.
        (h/'ssh.zsh').write_text("""[[ "$1" == fs-op ]] || exit 1
exec /usr/bin/python3 -I -c 'import sys,base64;exec(base64.b64decode(sys.stdin.buffer.readline()))'
""")
        (h/'project_io.py').write_text((_paths.BACKEND / 'project_io.py').read_text(encoding='utf-8').replace(
            "raw = Path(a['base'])", "raw = Path.home() / '远端'"))

    def call(self, section, action, remote=False, expect_error=False, **fields):
        req=dict(path=str(self.project),project=macenv.project_id(str(self.project)))
        if remote:
            req.update(path=self.primary['project'],project='main')
        req.update(op='bench',section=section,action=action,**fields)
        res=json.loads(sp.check_output([sys.executable,'-I',str(self.home/'desk.py')],
                       env=self.env,input=json.dumps(req).encode(),timeout=15))
        if expect_error:
            self.assertIn('error',res)
            return res['error']
        self.assertIn('panel',res)
        return res['panel']

    def test_file_roundtrip(self):
        local=self.project/'示例 文件.txt'
        local.write_bytes(os.urandom(512*1024))
        self.call('files','upload',True,local=str(local))
        self.assertEqual(self.call('files','files',True)['rows'][0]['title'],local.name)
        dest=self.project/'下载.txt'
        self.call('files','download',True,rel=local.name,local=str(dest))
        self.assertEqual(dest.read_bytes(),local.read_bytes())
        local.write_text('changed')
        self.call('files','upload',True,True,local=str(local))
        self.assertEqual((self.remote/local.name).read_bytes(),dest.read_bytes())
        self.call('files','download',True,True,rel=local.name,local=str(local))
        self.assertEqual(local.read_text(),'changed')
        bad=project_io.pack(local)
        bad['digest']='0'*64
        with self.assertRaises(ValueError):
            project_io.store(self.remote/'corrupt',bad)
        self.assertFalse((self.remote/'corrupt').exists())

    def test_boundary_and_redaction(self):
        (self.remote/'sample').write_text('api_key=EXAMPLE_PRIVATE')
        (self.remote/'link').symlink_to(self.project)
        (self.remote/'.env').write_text('SECRET')
        for rel in ['../host.json','link/file','C:\\secrets','.git/config','.env','x:stream']:
            self.call('files','preview',True,True,rel=rel)
        self.assertNotIn('EXAMPLE_PRIVATE',self.call('files','preview',True,rel='sample')['text'])
        self.assertEqual(len(self.call('files','files',True)['rows']),1)

    def test_git(self):
        def git(*args):
            sp.check_call(['/usr/bin/git',*args],cwd=self.remote,env=self.env,stdout=sp.DEVNULL)
        git('init','-q')
        name='测试 文件.md'
        path=self.remote/name
        path.write_text('example')
        git('add','--',name)
        path.write_text('update')
        self.assertEqual(self.call('git','git',True)['rows'][0]['id'],name)
        text=self.call('git','diff',True,rel=name)['text']
        self.assertIn('+example',text)
        self.assertIn('+update',text)
        path.unlink()
        self.assertIn('-example',self.call('git','diff',True,rel=name)['text'])

    def test_isolation(self):
        self.call('skills','save',True,key='remote',body='Remote skill')
        self.call('skills','toggle',True,key='remote',on='yes')
        self.assertIn('Remote skill',workbench.context(self.home/'.local/share/windesk-preview/activity'))
        self.assertFalse(any(row['id']=='remote' for row in self.call('skills','list')['rows']))
        self.call('mcp','save',expect_error=True,key='bad',body='https://user:pass@example.com/api')
        self.call('mcp','save',True,True,key='remote',body='https://example.com')
        self.call('automation','save',body='example.com')
        self.call('automation','open',expect_error=True,key='https://badexample.com/')
        host=dict(self.primary,os_type='linux',codex='/usr/bin/codex',project='/srv/desk',
                  host_fingerprint='SHA256:'+'x'*43, mac_fingerprint='SHA256:'+'y'*43)
        row=self.call('hosts','save',body=json.dumps(host))['rows'][-1]
        self.assertEqual(row['kind'],'Linux')
        self.call('hosts','save',expect_error=True,body=json.dumps(dict(host,codex='/bin/x;ls')))

    def test_monitor_lifetime(self):
        proc=sp.Popen([sys.executable,'-I',str(self.home/'workbench.py')],env=self.env,stdin=sp.PIPE,stdout=sp.PIPE)
        try:
            port,code=proc.stdout.readline().decode().split()
            base='http://127.0.0.1:'+port+'/api/v1/'
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            def post():
                return opener.open(base+'pair',json.dumps(dict(code=code)).encode(),timeout=3)
            with post() as result:
                token=json.load(result)['token']
            with self.assertRaises(urllib.error.HTTPError):
                post()
            headers={'Authorization':'Bearer '+token}
            with opener.open(urllib.request.Request(base+'tasks',headers=headers),timeout=3) as result:
                self.assertEqual(json.load(result)['tasks'],[])
            with self.assertRaises(urllib.error.HTTPError) as result:
                opener.open(urllib.request.Request(base+'tasks/abc/stop',data=b'{}',headers=headers),timeout=3)
            self.assertEqual(result.exception.code,403)
        finally:
            proc.communicate(timeout=5)
        self.assertEqual(proc.returncode,0)


if __name__=='__main__':
    unittest.main()
