#!/bin/sh
# Install WinDesk user-session resident worker on Linux via systemd --user.
set -eu
ROOT="$HOME/.local/share/windesk-resident"
UNIT_DIR="$HOME/.config/systemd/user"
SRC="$(cd "$(dirname "$0")" && pwd)"

mkdir -p "$ROOT" "$UNIT_DIR"
chmod 700 "$ROOT"

for f in desk.py common.py resident.py governance.py; do
    if [ -f "$SRC/$f" ]; then
        cp "$SRC/$f" "$ROOT/$f"
    fi
done

if [ ! -f "$ROOT/host.json" ]; then
    CODEX_BIN="$(command -v codex || echo /usr/local/bin/codex)"
    printf '{"codex":"%s","project":"/tmp/windesk-placeholder"}\n' "$CODEX_BIN" > "$ROOT/host.json"
    chmod 600 "$ROOT/host.json"
fi

cat > "$UNIT_DIR/windesk-resident.service" <<EOF
[Unit]
Description=WinDesk Resident Worker (Linux)
After=network-online.target

[Service]
Type=simple
WorkingDirectory=$ROOT
ExecStart=/usr/bin/python3 -I $ROOT/resident.py serve
Restart=always
RestartSec=3

[Install]
WantedBy=default.target
EOF

if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload || true
    systemctl --user enable --now windesk-resident.service || true
fi
echo "WinDesk Linux resident worker installed at $ROOT"
