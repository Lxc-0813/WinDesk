#!/bin/zsh -f
emulate -L zsh
set -euo pipefail
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
umask 077
dest="$HOME/Applications/WinDesk.app"
tmp="$(mktemp -d "${TMPDIR:-/tmp}/WinDesk.XXXXXXXX")"
trap '/bin/rm -rf "$tmp"' EXIT
print '正在验证 WinDesk 1.0 …'
/usr/bin/awk 'readnow {print} /^__WINDESK_BUNDLE__$/ {readnow=1}' "$0" | /usr/bin/base64 -D > "$tmp/WinDesk.zip"
[[ "$(shasum -a 256 "$tmp/WinDesk.zip" | awk '{print $1}')" == '@@HASH@@' ]] || { print '安装包校验失败。';exit 1; }
ditto -x -k "$tmp/WinDesk.zip" "$tmp"
codesign --verify --strict --deep "$tmp/WinDesk.app"
if [[ -e "$dest" || -L "$dest" ]]; then
  if [[ ! -L "$dest" ]] && diff -qr "$dest" "$tmp/WinDesk.app" >/dev/null; then
    print '同一版本已安装。'
  else
    print "检测到已有的其他版本，未覆盖 $dest"
    exit 1
  fi
else
  mkdir -p "$HOME/Applications"
  /usr/bin/ditto "$tmp/WinDesk.app" "$dest"
fi
codesign --verify --strict --deep "$dest"
print "已安装到 $dest"
if [[ "${1:-}" != "--no-open" ]]; then
  print '正在打开 WinDesk，首次连接请允许访问本地网络。'
  /usr/bin/open "$dest"
fi
exit 0
__WINDESK_BUNDLE__
