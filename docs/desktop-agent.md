# Windows 远程 Computer Use（Session 0 ↔ 授权本地 IPC ↔ Session 1）

为 WinDesk Preview 增加远程 Windows 桌面操作能力，按会话隔离架构运行：

```text
远程请求（Mac WinDesk Preview → SSH）
    │
    ▼
WinDesk 后台服务（Session 0：desktop_service.py / desktop-relay.ps1）
    │  经过授权的本地通信（Named Pipe + SDDL ACL + PIPE_REJECT_REMOTE_CLIENTS + HMAC-SHA256 + 防重放）
    ▼
桌面代理（Session 1：desktop_agent.py）
    ├── Computer Use（多步骤编排 + 紧急停止）
    ├── 浏览器操作（独立 Edge/Chrome Profile + 127.0.0.1 CDP + 域名白名单）
    ├── 窗口截图（EnumWindows / PrintWindow / BitBlt + 纯标准库 PNG）
    └── 鼠标键盘操作（DPI 感知 SendInput / Unicode 输入 / 快捷键拦截）
```

## 安全边界（默认拒绝）

- **不开放任何监听 TCP 端口**：Session 0 与 Session 1 仅通过本机 Named Pipe 通信，启用 `PIPE_REJECT_REMOTE_CLIENTS`，DACL 仅允许当前用户、SYSTEM 与 Administrators。
- **消息签名与防重放**：所有 IPC 请求与响应均使用 `ipc.key` 做 HMAC-SHA256 签名，校验协议版本、时间戳窗口（30s）与 nonce 去重。
- **默认全关**：`desktop_policy.json` 中 `screenshot_enabled`、`browser_enabled`、`input_enabled`、`computer_use_enabled` 默认均为 `false`，需显式开启。
- **禁止危险快捷键与凭据落盘**：Session 0 与 Session 1 双层拦截 `Ctrl+Alt+Delete`；审计日志 `audit.jsonl` 对 `key_type` / `browser_fill` 仅记录文本长度 `[len=N]`。
- **独立浏览器环境**：远程浏览器使用独立的 `browser-profile` 目录，不读取用户日常浏览器凭据。

## 安装（Windows）

在配对 Windows 上解压 `.build/WinDeskPreview-Resident.zip` 后运行：

```powershell
.\install-desktop-agent.ps1 -Python C:\Python312\python.exe
```

如需覆盖升级，增加 `-Force`。安装器会创建：

- `WinDesk Preview Desktop Service`（Session 0 后台代理服务）
- `WinDesk Preview Desktop Agent`（Session 1 交互式登录会话桌面代理）

## 卸载（Windows）

```powershell
Stop-ScheduledTask -TaskName 'WinDesk Preview Desktop Agent'
Stop-ScheduledTask -TaskName 'WinDesk Preview Desktop Service'
Unregister-ScheduledTask -TaskName 'WinDesk Preview Desktop Agent' -Confirm:$false
Unregister-ScheduledTask -TaskName 'WinDesk Preview Desktop Service' -Confirm:$false
```
