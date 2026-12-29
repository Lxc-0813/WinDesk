#!/bin/zsh -f
emulate -L zsh
set -euo pipefail
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
umask 077
dest="$HOME/Applications/WinDesk.app"
tmp="$(mktemp -d "${TMPDIR:-/tmp}/WinDesk.XXXXXXXX")"
trap '/bin/rm -rf "$tmp"' EXIT
print '正在验证 WinDesk 3.0 …'
/usr/bin/awk 'readnow {print} /^__WINDESK_BUNDLE__$/ {readnow=1}' "$0" | /usr/bin/base64 -D > "$tmp/WinDesk.zip"
[[ "$(shasum -a 256 "$tmp/WinDesk.zip" | awk '{print $1}')" == '@@HASH@@' ]] || { print '安装包校验失败。';exit 1; }
ditto -x -k "$tmp/WinDesk.zip" "$tmp"
codesign --verify --strict --deep "$tmp/WinDesk.app"
print '正在检查独立 Codex 环境，不调用模型…'
/usr/bin/python3 -I "$tmp/WinDesk.app/Contents/Resources/desk.py" --check-mac
mkdir -p "$HOME/Applications"
if [[ -L "$dest" ]]; then
  print '目标是符号链接，已停止安装。'
  exit 1
fi
if [[ -e "$dest" ]] && diff -qr "$dest" "$tmp/WinDesk.app" >/dev/null; then
  print '同一版本已安装。'
else
  previous=""
  if [[ -e "$dest" ]]; then
    bundle=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$dest/Contents/Info.plist")
    old=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$dest/Contents/Info.plist")
    [[ "$bundle" == local.winworker.windesk && ( "$old" == 1.0.0 || "$old" == 1.1.0 || "$old" == 1.2.0 || "$old" == 2.0.0 || "$old" == 2.1.0 ) ]] || { print '版本不匹配，保留现有应用。'; exit 1; }
    if [[ "${1:-}" != "--no-open" ]] && /usr/bin/pgrep -x -u "$UID" WinDesk >/dev/null; then
      print '请先保存草稿，在 WinDesk 按 ⌘Q 退出，再运行此安装器。'
      exit 1
    fi
    codesign --verify --strict --deep "$dest"
    backup="$HOME/Library/Application Support/WinDesk/Backups"
    mkdir -p "$backup"
    previous="$(mktemp -d "$backup/$old.XXXXXXXX")/WinDesk.app"
    mv "$dest" "$previous"
    print "旧版已保存到 $previous"
  fi
  if ! ditto "$tmp/WinDesk.app" "$dest" || ! codesign --verify --strict --deep "$dest"; then
    if [[ -e "$dest" ]]; then mv "$dest" "$tmp/Failed.app"; fi
    if [[ -n "$previous" ]]; then mv "$previous" "$dest"; fi
    print '新版本安装失败，已回退。'
    exit 1
  fi
fi
print "已安装到 $dest"
if [[ "${1:-}" != "--no-open" ]]; then
  print '正在打开 WinDesk，首次连接请允许访问本地网络。'
  /usr/bin/open "$dest"
fi
if [[ "${1:-}" == "--test-mac" ]]; then
  /usr/bin/python3 -I "$dest/Contents/Resources/desk.py" --test-mac
fi
exit 0
__WINDESK_BUNDLE__
