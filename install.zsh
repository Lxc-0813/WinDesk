#!/bin/zsh -f
emulate -L zsh
set -euo pipefail
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
umask 077
dest="$HOME/Applications/WinDesk Preview.app"
tmp="$(mktemp -d "${TMPDIR:-/tmp}/WinDesk.XXXXXXXX")"
trap '/bin/rm -rf "$tmp"' EXIT
print '正在验证 WinDesk Preview @@VERSION@@ …'
/usr/bin/awk 'readnow {print} /^__WINDESK_BUNDLE__$/ {readnow=1}' "$0" | /usr/bin/base64 -D > "$tmp/WinDesk.zip"
[[ "$(shasum -a 256 "$tmp/WinDesk.zip" | awk '{print $1}')" == '@@HASH@@' ]] || { print '安装包校验失败。';exit 1; }
ditto -x -k "$tmp/WinDesk.zip" "$tmp"
codesign --verify --strict --deep "$tmp/WinDesk Preview.app"
print '正在检查独立 Codex 环境，不调用模型…'
/usr/bin/python3 -I "$tmp/WinDesk Preview.app/Contents/Resources/desk.py" --check-mac
mkdir -p "$HOME/Applications"
if [[ -L "$dest" ]]; then
  print '目标是符号链接，已停止安装。'
  exit 1
fi
if [[ -e "$dest" ]] && diff -qr "$dest" "$tmp/WinDesk Preview.app" >/dev/null; then
  print '同一版本已安装。'
else
  if [[ -e "$dest" ]]; then
    print '发现已有预览版，未替换任何应用。'
    exit 1
  fi
  ditto "$tmp/WinDesk Preview.app" "$dest"
  codesign --verify --strict --deep "$dest"
fi
print "已安装到 $dest"
if [[ "${1:-}" != "--no-open" ]]; then
  print '正在打开 WinDesk Preview，首次连接请允许访问本地网络。'
  /usr/bin/open "$dest"
fi
if [[ "${1:-}" == "--test-mac" ]]; then
  /usr/bin/python3 -I "$dest/Contents/Resources/desk.py" --test-mac
fi
exit 0
__WINDESK_BUNDLE__
