返回 [README](../README.md)

# 安装与配对指南

本文说明 WinDesk Preview 3.0.1 的两端环境要求、SSH 指纹核验、本地配置字段、构建安装及首次只读验证步骤。如需启用本机 Mac 模式，请另见 [本机 Mac 模式与路由隔离](mac-mode.md)。

## 1. 确认两端环境

- **Mac**：Apple Silicon，macOS 15 或更高版本，安装 Xcode Command Line Tools。构建及运行需要 `swiftc`、`make`、`/usr/bin/python3`（3.9+）、OpenSSH 和系统自带的签名工具。2.0 安装器还会检查本机 `ChatGPT.app` 随附的 Codex CLI。
- **Windows**：OpenSSH Server 已运行，已配置 Ed25519 公钥登录，已创建工作目录。Codex CLI 能独立执行只读任务并支持 `app-server --listen stdio://`。最初配对环境使用 `0.181.0-alpha.33`，其他版本需要核对协议兼容性。
- **模型**：使用 Windows 端 Codex 已有的供应商配置。可选用 [CC Switch](https://github.com/farion1231/cc-switch) 管理。无需在 Mac 客户端填写 API Key。

在 Windows 本机 PowerShell 查看主机公钥指纹和 Codex 路径：

```powershell
ssh-keygen -lf C:\ProgramData\ssh\ssh_host_ed25519_key.pub
(Get-Command codex.cmd).Source
```

如果单独安装了 WinDesk 专用 CLI，使用该版本的实际路径。Mac 端固定使用 `~/.ssh/id_ed25519`，配对前核对公钥指纹。下面的地址和用户名均为示例：

```sh
ssh-keygen -lf ~/.ssh/id_ed25519.pub
ssh -o HostKeyAlgorithms=ssh-ed25519 -i ~/.ssh/id_ed25519 developer@10.0.0.42 hostname
```

首次连接时，将终端显示的主机指纹与 Windows 本机输出逐字比对，仅在一致时接受。客户端会在 `~/.ssh/known_hosts` 中查找已核验的主机公钥。

## 2. 填写本地配置

从示例模板 [host.example.json](../host.example.json) 复制本地配置文件：

```sh
cp host.example.json host.local.json
```

编辑 `host.local.json`，保留 JSON 中的双反斜杠。不要填写密码、私钥或 API Key。

| 字段 | 填写内容 |
| --- | --- |
| `name` / `user` | 侧栏显示的主机名和 SSH 登录账号 |
| `address` | 当前 Windows IPv4 地址，首版限定 `10.x.x.x`，端口 22 |
| `known_host` | Mac 保存已核验主机公钥时使用的地址。IP 变化后可与当前地址不同 |
| `host_fingerprint` | Windows 主机 Ed25519 公钥的完整 `SHA256:…` 指纹 |
| `mac_fingerprint` | Mac 登录公钥的完整 `SHA256:…` 指纹 |
| `project` | 已存在的 Windows 本地项目绝对路径，不能使用盘符根目录 |
| `codex` | `codex.cmd` 或 `codex.exe` 的绝对路径。当前启动器要求路径不含空格，只用 ASCII 字母、数字、点、下划线和连字符作为目录名字符 |

## 3. 构建、安装与更新

```sh
make build
.build/InstallWinDeskPreview.command
```

构建脚本生成本地签名的 `.build/WinDeskPreview.zip` 和安装器。安装器只写入 `~/Applications/WinDesk Preview.app`，遇到不同内容的已有预览版时会停止。也可以用 `python3 build.py --config /path/to/host.local.json` 指定仓库外的配对文件。

> [!CAUTION]
> **请勿分享本机构建产物。** 它们包含配对地址、用户名、指纹和路径。源码仓库仅保留示例配置。更换主机需更新配置并重新构建。只有地址变化时，可以点击左下角的主机设置修改并重测。

## 4. 验证第一条任务

等左下角显示「已连接」，保留只读模式，发送下面的消息：

> 请实际调用一次 PowerShell，执行 hostname 和 Get-Location。只回复主机名和工作目录。

展开命令，检查退出码和目录。接着在同一对话里询问上一轮返回的目录，再点击「同步历史」确认可以重新打开会话。真实对话会消耗 Windows 端配置的 API 额度。

延伸阅读：

- [本机 Mac 模式与路由隔离](mac-mode.md)
- [Windows 常驻服务指南](../RESIDENT.md)
- [远程桌面代理指南](../DESKTOP_AGENT.md)
