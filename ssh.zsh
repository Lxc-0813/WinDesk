#!/bin/zsh -f
# Mac → Windows Codex. No ssh config edits. Task text goes to stdin only.
emulate -L zsh
setopt pipefail
umask 077
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
fail() { print -ru2 -- "$1"; exit 1; }
ip=${WIN_WORKER_IP:?}
[[ "$ip" =~ '^10\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$' ]] || fail '需要 10.x.x.x 格式的局域网 IPv4 地址。'
key="$HOME/.ssh/id_ed25519"
expectedHost="$WINDESK_HOST_FINGERPRINT"
expectedMac="$WINDESK_MAC_FINGERPRINT"
fingerprint() { /usr/bin/ssh-keygen -lf "$1" | /usr/bin/awk '{print $2}'; }
[[ -r "$key" && "$(fingerprint "$key.pub")" == "$expectedMac" ]] || fail '本机密钥不匹配，已停止。'
scratch=$(/usr/bin/mktemp -d /tmp/winworker.XXXXXXXX) || exit 1
trap '/bin/rm -f "$scratch/hosts"; /bin/rmdir "$scratch"' EXIT
# Only the verified server key from the paired address is trusted.
 /usr/bin/ssh-keygen -F "$WINDESK_KNOWN_HOST" -f "$HOME/.ssh/known_hosts" |
  /usr/bin/awk '$2=="ssh-ed25519" {print "win-worker", $2, $3}' > "$scratch/hosts"
[[ "$(fingerprint "$scratch/hosts")" == "$expectedHost" ]] || fail '历史主机公钥缺失或已变化，需重新核对 Windows 主机指纹。'
remote() {
  /usr/bin/ssh -T -F /dev/null -i "$key" -o BatchMode=yes -o IdentitiesOnly=yes -o UseKeychain=yes \
    -o PreferredAuthentications=publickey -o HostKeyAlias=win-worker \
    -o "UserKnownHostsFile=$scratch/hosts" -o GlobalKnownHostsFile=/dev/null \
    -o StrictHostKeyChecking=yes -o HostKeyAlgorithms=ssh-ed25519 -o UpdateHostKeys=no \
    -o ConnectTimeout=8 -o ServerAliveInterval=20 -o ServerAliveCountMax=3 \
    "$WINDESK_USER@$ip" "$1"
}
remote "$WINDESK_CODEX app-server --listen stdio://"
