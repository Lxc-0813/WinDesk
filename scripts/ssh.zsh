#!/bin/zsh -f
# Mac → Windows Codex. No ssh config edits. Task text goes to stdin only.
emulate -L zsh
setopt pipefail
umask 077
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
script_dir=${0:h}
ps1() { [[ -r "$script_dir/$1" ]] && print -r -- "$script_dir/$1" || print -r -- "$script_dir/windows/$1"; }
fail() { print -ru2 -- "$1"; exit 1; }
ip=${WIN_WORKER_IP:?}
port=${WINDESK_PORT:-22}
[[ "$ip" =~ '^(10|172|192|127)\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$' ]] || fail '需要有效的内网 IPv4 地址。'
[[ "$port" == <1-65535> ]] || fail 'SSH 端口无效。'
key="${WINDESK_KEY_PATH:-$HOME/.ssh/id_ed25519}"
expectedHost="$WINDESK_HOST_FINGERPRINT"
expectedMac="$WINDESK_MAC_FINGERPRINT"
fingerprint() { /usr/bin/ssh-keygen -lf "$1" | /usr/bin/awk '{print $2}'; }
[[ -r "$key" && "$(fingerprint "$key.pub")" == "$expectedMac" ]] || fail '本机密钥不匹配，已停止。'
scratch=$(/usr/bin/mktemp -d /tmp/winworker.XXXXXXXX) || exit 1
trap '/bin/rm -f "$scratch/hosts"; /bin/rmdir "$scratch"' EXIT
# Only the verified server key from the paired address is trusted.
 /usr/bin/ssh-keygen -F "$WINDESK_KNOWN_HOST" -f "$HOME/.ssh/known_hosts" |
  /usr/bin/awk '$2=="ssh-ed25519" {print "win-worker", $2, $3}' > "$scratch/hosts"
[[ "$(fingerprint "$scratch/hosts")" == "$expectedHost" ]] || fail '历史主机公钥缺失或已变化，需重新核对主机指纹。'
remote() {
  /usr/bin/ssh -T -F /dev/null -p "$port" -i "$key" -o BatchMode=yes -o IdentitiesOnly=yes -o UseKeychain=yes \
    -o PreferredAuthentications=publickey -o HostKeyAlias=win-worker \
    -o "UserKnownHostsFile=$scratch/hosts" -o GlobalKnownHostsFile=/dev/null \
    -o StrictHostKeyChecking=yes -o HostKeyAlgorithms=ssh-ed25519 -o UpdateHostKeys=no \
    -o ConnectTimeout=8 -o ServerAliveInterval=20 -o ServerAliveCountMax=3 \
    "${extra[@]}" "$WINDESK_USER@$ip" "$1"
}
typeset -a extra
extra=()
if [[ "${1:-}" == route ]]; then
  local_port=${2:?}
  [[ "$local_port" == <1024-65535> ]] || fail '端口错误。'
  probe=$(/usr/bin/iconv -f UTF-8 -t UTF-16LE "$(ps1 route.ps1)" | /usr/bin/base64 | tr -d '\n') || exit 1
  route=$(remote "powershell.exe -NoProfile -NonInteractive -EncodedCommand $probe" </dev/null | tr -d '\r') || exit 1
  if [[ "$route" == NO_ROUTE || "$route" == NO_LISTENER ]]; then
    print -r -- "$route"
    exit 1
  fi
  [[ "$route" =~ '^ROUTE ([0-9]{2,5}) ([a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,119})$' ]] || exit 1
  remote_port=$match[1]
  model=$match[2]
  [[ "$remote_port" == <1024-65535> ]] || exit 1
  extra=(-o ExitOnForwardFailure=yes -L "127.0.0.1:$local_port:127.0.0.1:$remote_port")
  hold=$(print -rn -- "[Console]::WriteLine('READY $model'); [void][Console]::ReadLine()" | /usr/bin/iconv -f UTF-8 -t UTF-16LE | /usr/bin/base64 | tr -d '\n') || exit 1
  remote "powershell.exe -NoProfile -NonInteractive -EncodedCommand $hold"
elif [[ "${1:-}" == resident-setup ]]; then
  setup=$(/usr/bin/iconv -f UTF-8 -t UTF-16LE "$(ps1 resident-setup.ps1)" | /usr/bin/base64 | tr -d '\n') || exit 1
  remote "powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand $setup"
elif [[ "${1:-}" == resident ]]; then
  relay=$(/usr/bin/iconv -f UTF-8 -t UTF-16LE "$(ps1 resident-relay.ps1)" | /usr/bin/base64 | tr -d '\n') || exit 1
  remote "powershell.exe -NoProfile -NonInteractive -EncodedCommand $relay"
elif [[ "${1:-}" == desktop-op ]]; then
  relay=$(/usr/bin/iconv -f UTF-8 -t UTF-16LE "$(ps1 desktop-relay.ps1)" | /usr/bin/base64 | tr -d '\n') || exit 1
  remote "powershell.exe -NoProfile -NonInteractive -EncodedCommand $relay"
elif [[ "${1:-}" == linux-resident ]]; then
  remote "/usr/bin/python3 -I \$HOME/.local/share/windesk-resident/resident.py relay"
elif [[ "${1:-}" == linux-app-server ]]; then
  remote "$WINDESK_CODEX app-server --listen stdio://"
elif [[ "${1:-}" == fs-op ]]; then
  python=python.exe
  [[ "$WINDESK_HOST_OS" == linux ]] && python=/usr/bin/python3
  remote "$python -I -c \"import sys,base64;exec(base64.b64decode(sys.stdin.buffer.readline()))\""
else
  remote "$WINDESK_CODEX app-server --listen stdio://"
fi
