"""Check or install the Windows worker through the existing pinned SSH connection."""
import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))
import build

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--install', action='store_true')
args = parser.parse_args()
host = build.config(ROOT / 'host.local.json')
env = dict(os.environ, WIN_WORKER_IP=host['address'])
for key in ['user','known_host','host_fingerprint','mac_fingerprint','codex']:
    env['WINDESK_'+key.upper()] = host[key]
payload = dict(op='check')
if args.install:
    payload.update(op='install',codex=host['codex'],
                   archive=base64.b64encode((ROOT / '.build/WinDeskPreview-Resident.zip').read_bytes()).decode())
try:
    result = subprocess.run(['/bin/zsh','-f',str(SCRIPT_DIR / 'ssh.zsh'),'resident-setup'],
                            input=(json.dumps(payload)+'\n').encode(), env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
    response = json.loads(result.stdout)
except (ValueError, subprocess.TimeoutExpired):
    raise SystemExit('无法连接 Windows 或检查未完成。没有变更 Mac 登录环境。')
if response.get('error'):
    raise SystemExit(response['error'])
if not response.get('ok'):
    raise SystemExit('Windows 未确认完成。')
print('Windows 服务已安装。' if args.install else 'Windows 服务依赖检查通过。')
