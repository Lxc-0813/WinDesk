# WinDesk

在 Mac 上聊天，选择在本机或远程 Windows 上执行任务。

WinDesk 是一个原生 macOS 客户端（Apple Silicon，macOS 15+）。左侧按设备和文件夹组织项目与会话，右侧显示流式回复、命令输出和文件变更；在 Mac 上关闭 ChatGPT 和 DSH 也可直接开始或继续 Codex 任务。当前源码构建为独立预览版 `WinDesk Preview 3.0.1`。

[快速开始](#快速开始) · [核心能力](#核心能力) · [项目文档](#项目文档) · [测试](#测试) · [开发计划](#开发计划)

![WinDesk 界面示例，左侧项目列表，右侧显示一次 Windows 导出测试排查过程](assets/preview.png)

*界面预览使用模拟对话和虚构主机名。项目文件保留在 Windows 上。*

> [!NOTE]
> 当前预览版从 `54a270f` 继续演化，使用独立应用标识、本地缓存和 Mac 运行环境，首次打开不迁移旧版项目列表。两版连接同一 Windows 时共享远端文件、模型额度和 Codex 会话，请避免在同一目录或会话同时写入。详见 [预览分支说明](docs/workbench.md#预览分支说明)。

## 核心能力

- **双端执行，不额外暴露端口** — 远程 Windows 经 SSH 以 stdio JSON-RPC 驱动 Codex App Server；本机 Mac 在独立隔离目录中运行，按需经临时 SSH 回环转发复用 Windows 侧 CC Switch 路由。
- **可控对话与实时过程** — 默认只读，按需切「项目可写」；实时显示流式回复、命令退出码、终端输出与文件变更；支持运行中补充发送（`turn/steer`）、交互式答题卡（`requestUserInput`）、快捷回复、停止任务、并发写入拦截及快捷键（`⌘N` / `Return` / `Shift + Return`）。
- **断线重连与结果核对** — 断线后按 2–30 秒退避自动重连，只读核对远端最近 60 轮历史确认状态，不盲目重发；可选部署 Windows 常驻服务在合盖或断网后继续执行。
- **内置工作台** — 提供任务总览、单文件 16 MiB 项目文件读写、Git 差异查看、双机协同、项目级 Skills / 记忆、Mac 可写任务 MCP、手动确认的本机链接入口、多主机导入与本地只读移动预览。
- **远程桌面代理（默认关闭）** — 经 Session 0 后台服务与授权本地 IPC 调用 Session 1 桌面代理，支持 Windows 窗口截图、鼠标键盘操作、隔离浏览器 CDP 与 Computer Use 编排。

## 快速开始

前提条件：

- **Mac**：Apple Silicon、macOS 15+、Xcode Command Line Tools、`swiftc`、`make`、`/usr/bin/python3`（3.9+）、OpenSSH；2.0 Mac 模式另需 `ChatGPT.app`。
- **Windows**：OpenSSH Server 已运行并配置 Ed25519 公钥登录、已创建工作目录、Codex CLI 支持 `app-server --listen stdio://`。
- **模型**：使用 Windows 端已有供应商配置（可选 [CC Switch](https://github.com/farion1231/cc-switch)），无需在 Mac 填写 API Key。

指纹核验命令与全部配置字段说明见 [安装与配对指南](docs/setup.md)。

### 1. 准备本地配对配置

```sh
cp host.example.json host.local.json
```

按 [配置字段说明](docs/setup.md#2-填写本地配置) 填入 Windows 地址、Ed25519 公钥指纹、项目路径和 Codex 路径（保留 JSON 中的双反斜杠，不填密码、私钥或 API Key）。

### 2. 构建并安装

```sh
make build
.build/InstallWinDeskPreview.command
```

安装器仅写入 `~/Applications/WinDesk Preview.app`。也可用 `python3 scripts/build.py --config /path/to/host.local.json` 指定仓库外配对文件。

### 3. 只读验证

等左下角显示「已连接」，在只读模式下执行一次 PowerShell `hostname` 与 `Get-Location` 查询，再测试同会话续聊与「同步历史」。详细步骤见 [docs/setup.md](docs/setup.md#4-验证第一条任务)。

> [!CAUTION]
> **请勿分享本机构建产物。** `.build/` 中的产物包含配对地址、用户名、指纹与路径；同时不要上传 `~/.local/share/windesk-preview/` 下的对话与命令缓存。

## 项目文档

| 文档 | 内容 |
| --- | --- |
| [docs/setup.md](docs/setup.md) | Mac/Windows 环境要求、指纹校验、`host.local.json` 字段与首次验证 |
| [docs/mac-mode.md](docs/mac-mode.md) | 本机 Mac 与远程 Windows 对比、CC Switch 路由配置与账号隔离 |
| [docs/workbench.md](docs/workbench.md) | 预览分支说明、工作台能力与限制、1.1 交互控制与 1.2 断线续聊 |
| [docs/architecture.md](docs/architecture.md) | 运行原理、模块文件职责、使用边界与测试覆盖 |
| [docs/resident.md](docs/resident.md) | Windows 常驻服务安装与真机验收 |
| [docs/desktop-agent.md](docs/desktop-agent.md) | Session 0 / Session 1 远程桌面代理与 Computer Use 部署 |
| [docs/handoff.md](docs/handoff.md) | 合并前的开发交接、历史版本脉络与协作边界 |

## 测试

```sh
make test
```

使用临时 `HOME` 和本机模拟服务运行离线测试与 Swift 集成测试，无需真实主机配对或模型 API。覆盖范围见 [docs/architecture.md](docs/architecture.md#测试覆盖)。

## 开发计划

本预览版的已接入范围见 [工作台能力与限制](docs/workbench.md#工作台能力与限制)，原合并版本的历史计划保存在 [开发交接](docs/handoff.md)。下列功能仍待实现或验收：

- Windows 真机常驻与合盖后恢复，Linux 主机及多机联调。
- 分块传输、进度、取消与大文件断点续传。
- MCP 安装、受保护的凭据管理和逐个工具授权。
- 完整浏览器及桌面自动化，跨项目记忆的可见性管理。
- 多 Agent 自动分工和汇总，Claude Code 与 DeepSeek 适配器接入。
- 逐次工具审批、费用面板、缓存清理与系统通知。
- 局域网移动配对、iOS 客户端实机验证。
