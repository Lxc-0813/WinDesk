# WinDesk

**在 Mac 上聊天，选择在本机或远程 Windows 上执行任务。**

WinDesk 是一个原生 macOS 客户端。左侧按设备和文件夹组织项目与会话，右侧显示流式回复、命令输出和文件变更。你可以在 Mac 上关闭 ChatGPT 和 DSH，直接用 WinDesk 开始新任务或继续之前的对话。

[快速开始](#快速开始) · [运行原理](#运行原理) · [测试](#测试) · [开发计划](#开发计划)

![WinDesk 界面示例，左侧项目列表，右侧显示一次 Windows 导出测试排查过程](preview.png)

*界面预览使用模拟对话和虚构主机名。项目文件保留在 Windows 上。*

## 开发中 · Windows 常驻执行（暂停，待双机验收）

当前开发代码默认使用后台服务。已安装的 2.0.0 仍使用原 SSH 模式。Mac 合盖、断网、退出或关机后，已接收的任务可以继续执行。重新打开 WinDesk 后自动同步进度。请先按 [常驻执行安装指南](RESIDENT.md) 安装 Windows 服务。Mac 本机任务仍依赖 Mac 运行。

## 2.0 本机 Mac 和远程 Windows

| 项目 | 文件与命令 | 模型请求 | 会话 |
| --- | --- | --- | --- |
| 本机 Mac | 本机选定的目录 | 经 SSH 隧道转到 Windows 的 CC Switch | WinDesk 独立的本地 Codex 历史 |
| 远程 Windows | 远端项目目录 | 由 Windows 上的 Codex 配置决定 | Windows 上的 Codex 历史 |

### 使用 Mac 模式

1. 在 Windows 的 CC Switch 中为 Codex 选好 API 供应商并开启路由。只监听 `127.0.0.1`，保持服务运行。单独启动服务后，还要确认 Codex 已使用该路由。Windows 需允许 SSH 本地转发。
2. 在侧栏打开「Mac 工作区」，或通过「添加 Mac 文件夹」选择现有项目。项目打开时默认只读。
3. 点击「测试 Windows 路由」检查本机独立配置、远端监听进程和隧道。这个按钮不发模型请求。点「检查环境」会填入草稿，确认发送后产生一次实际任务。
4. 需要编辑时再选择「项目可写」。工作区文件不会自动同步到另一台电脑。进入模型上下文的内容会经 Windows 发给供应商。

Mac 模式单独启动 ChatGPT.app 随附的 Codex 可执行文件，运行时需要保留该应用。无需启动 ChatGPT 窗口。WinDesk 只给子进程指定独立的 `HOME`、`CODEX_HOME` 和临时目录，位于 `~/Library/Application Support/WinDesk/Local/`。账号缓存使用 `ephemeral`，不继承外部 API 环境变量。发送前会检查账号为空、专用供应商、回环地址、执行目录及沙箱策略。路由不通时不切换到 Mac 的账号。账号与配置隔离不等同于系统用户隔离。请只添加可信的项目。

安装器启动时会离线检查 Mac 运行环境。显式指定 `--test-mac` 会另外发起一次使用供应商额度的只读任务，检查 `uname -s` 的真实终端输出是否为 `Darwin`。测试记录保存在「Mac 工作区」。不要在自检尚未结束时重复运行。

## 1.2 断线续聊与浏览器提示

- **接回原对话** · 当前对话断线，或打开上次断线的会话时，WinDesk 自动重连。启动时如果最近一条 WinDesk 任务结果未知，会直接打开该对话。重试间隔从 2 秒逐步延长到 30 秒，也可以点「重新连接」。可在等待期间编辑草稿。
- **核对结果** · 通过 SSH 只读查询同一目录、同一会话的 Windows 历史，最多检查最近 60 轮。优先匹配轮次编号。新版在发送前保存消息编号，连接在回执前丢失时也可据此匹配。只有确认完成、失败或中止才更新本地结果，不自动重发任务。
- **继续执行** · 如果 Windows 进程随 SSH 退出，已执行的操作可能仍然有效。可在原对话里要求先核对进度，再继续剩余工作。缺少可靠结束记录时，先核对远端进程和文件，再选择「继续原对话」解锁输入。确认本身不发送任何内容。
- **浏览器** · 远程公开资料查询优先请求可用的原生网页搜索。WinDesk 会提示模型避开不可用的桌面浏览器。独立的浏览器状态标记会显示为可读提示，启动失败时可点「改用网页搜索」填入草稿。实际访问取决于 Windows 环境、供应商和网络权限。此版本不提供远程桌面，也不会调用 Mac 的浏览器或登录凭据。

## 1.1 交互更新

- **补充发送** · 新版启动的任务进入运行状态后，输入补充要求，按回车或点「补充发送」。客户端使用 `turn/steer` 指定当前轮次，保留停止按钮。仅在服务端确认接收后清空输入。任务已结束、版本不支持或确认超时时，不会自动再发。
- **快捷回复** · 识别问句末尾 2 到 8 项简单列表。点击只填入草稿，可编辑后再发，适用于本地历史中的普通问答。
- **交互提问** · Codex 发出 `item/tool/requestUserInput` 时，输入区切换为答题卡，逐题选择或填写并点击「提交回答」。不自动确认选项，不接收密码类问题，不放宽文件或终端权限。

旧进程已在运行的任务仍按旧协议执行。升级后可继续原对话，从下一轮起使用补充发送。补充消息不会撤销已执行的命令。

## 当前功能

| 场景 | 已支持 |
| --- | --- |
| 管理项目 | 浏览 Windows 目录、添加已有文件夹、搜索项目和会话、折叠侧栏 |
| 连续对话 | 新建、续聊、按目录同步 Codex 历史、分页读取、在 Mac 上置顶和重命名 |
| 查看过程 | 实时回复、命令及退出码、展开终端输出、文件变动、执行计划、复制代码 |
| 控制执行 | 默认只读、切换项目可写、选择推理强度、请求停止、阻止同项目的并发写入 |
| 使用键盘 | `⌘N` 新对话，`Return` 发送，`Shift + Return` 换行，支持中文输入法 |

## 快速开始

### 1. 确认两端环境

- **Mac** · Apple Silicon，macOS 15 或更高版本，安装 Xcode Command Line Tools。构建及运行需要 `swiftc`、`make`、`/usr/bin/python3`（3.9+）、OpenSSH 和系统自带的签名工具。2.0 安装器还会检查本机 ChatGPT.app 随附的 Codex CLI。
- **Windows** · OpenSSH Server 已运行，已配置 Ed25519 公钥登录，已创建工作目录。Codex CLI 能独立执行只读任务并支持 `app-server --listen stdio://`。最初配对环境使用 `0.181.0-alpha.33`，其他版本需要核对协议兼容性。
- **模型** · 使用 Windows 端 Codex 已有的供应商配置。可选用 [CC Switch](https://github.com/farion1231/cc-switch) 管理。无需在 Mac 客户端填写 API Key。

在 Windows 本机 PowerShell 查看主机公钥指纹和 Codex 路径。

```powershell
ssh-keygen -lf C:\ProgramData\ssh\ssh_host_ed25519_key.pub
(Get-Command codex.cmd).Source
```

如果单独安装了 WinDesk 专用 CLI，使用该版本的实际路径。Mac 端固定使用 `~/.ssh/id_ed25519`，配对前核对公钥指纹。下面的地址和用户名均为示例。

```sh
ssh-keygen -lf ~/.ssh/id_ed25519.pub
ssh -o HostKeyAlgorithms=ssh-ed25519 -i ~/.ssh/id_ed25519 developer@10.0.0.42 hostname
```

首次连接时，将终端显示的主机指纹与 Windows 本机输出逐字比对。仅在一致时接受。客户端会在 `~/.ssh/known_hosts` 中查找已核验的主机公钥。

### 2. 填写本地配置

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

### 3. 构建并安装

```sh
make build
.build/InstallWinDesk.command
```

构建脚本生成本地签名的应用压缩包和安装器。安装器校验文件后将应用放入 `~/Applications/WinDesk.app`，从 1.0.0、1.1.0、1.2.0 或 2.0.0 升级前请保存草稿并退出应用。安装器会备份原应用，遇到其他版本则停止。可以先解压 `.build/WinDesk.zip` 试用。主机配置也可保存在仓库外，使用 `python3 build.py --config /path/to/host.local.json` 指定。

**请勿分享本机构建产物。** 它们包含配对地址、用户名、指纹和路径。源码仓库仅保留示例配置。更换主机需更新配置并重新构建。只有地址变化时，可以点击左下角的主机设置修改并重测。

### 4. 验证第一条任务

等左下角显示「已连接」，保留只读模式，发送下面的消息。

> 请实际调用一次 PowerShell，执行 hostname 和 Get-Location。只回复主机名和工作目录。

展开命令，检查退出码和目录。接着在同一对话里询问上一轮返回的目录，再点击「同步历史」确认可以重新打开会话。真实对话会消耗 Windows 端配置的 API 额度。

## 运行原理

1. SwiftUI 把项目、对话编号、权限和消息交给本机 Python 进程。
2. Windows 模式通过 SSH 启动 Windows [Codex App Server](https://developers.openai.com/codex/app-server/)，通过标准输入输出交换 JSON-RPC 消息。Mac 模式在本机启动独立进程，仅在请求时建立临时回环端口转发。两者均无需向局域网额外开放应用端口。
3. 新对话使用 `thread/start`，续聊使用 `thread/resume`。校验返回的目录和沙箱权限后，`turn/start` 才会发送任务。
4. 客户端合并文字增量、命令输出和文件变更事件，写入本地缓存。界面约每 300 毫秒刷新一次。停止按钮发出 `turn/interrupt` 请求。

| 文件 | 职责 |
| --- | --- |
| [Main.swift](Main.swift) · [Chat.swift](Chat.swift) | 原生窗口、输入法、项目侧栏、消息渲染 |
| [Core.swift](Core.swift) | 选择会话、管理草稿、合并本地及远程历史 |
| [desk.py](desk.py) · [ssh.zsh](ssh.zsh) | 任务生命周期、事件处理、SSH 配对和传输 |
| [macenv.py](macenv.py) · [route.ps1](route.ps1) | 本机独立环境和 Windows 路由核对 |
| [build.py](build.py) · [install.zsh](install.zsh) | 检查配置、编译、签名与安装 |
| [test.py](test.py) · [test_mac.py](test_mac.py) · [mock.py](mock.py) · [integration.sh](integration.sh) | 离线协议测试与 Swift 集成测试 |

### 使用边界

- 「同步历史」按所选设备和项目读取对应的 Codex 会话。ChatGPT 网页聊天记录独立保存。
- Mac 在 `~/.local/share/win-worker/` 下缓存任务内容、回复与命令输出。默认项目与早期 WinWorker 共用活动记录。按敏感数据管理这些文件，不要上传真实记录。
- 当前客户端不支持交互式提权审批。项目可写允许 Codex 在沙箱许可范围内改动文件。停止任务不会撤销已执行的操作。
- 旧 SSH 模式和 Mac 本机单轮等待上限约一小时。Windows 常驻模式不设此客户端上限。

## 测试

```sh
make test
```

测试使用临时 HOME 和模拟服务，不需要主机配对，不访问真实 Windows，也不调用模型 API。Mac 测试启动真实 CLI，使用模拟的本机 Responses 服务检查认证隔离、断路保护、历史、续聊和草稿切换。其他测试覆盖目录浏览、中文消息、增量回复、续聊、历史读取、停止、写入冲突、丢失回执、重开应用、轮次错配、防重复发送、浏览器提示和配置校验。真实 SSH、模型供应商兼容性及 Windows 沙箱需按上面的只读步骤另行验证。

## 开发计划

目标是把 WinDesk 做成一套拥有独立工具生态的 AI 工作台。接手开发前请先读 [开发交接与未完成事项](HANDOFF.md)。

| 版本 | 方向 | 状态 |
| --- | --- | --- |
| WinDesk 2.0 | Mac / Windows 双执行环境，共用 Windows API 额度 | 已安装并通过双机实测 |
| WinDesk 2.1 | Skills 技能管理中心 | 已实现（`ecosystem.py`，待实机验收） |
| WinDesk 2.2 | MCP 插件中心，支持安装、配置、授权和启停 | 已实现（`ecosystem.py`，密钥隔离，待实机验收） |
| WinDesk 2.3 | 浏览器自动化、电脑操作能力 | 已实现策略门禁与审计框架（`automation.py`，待实机验收） |
| WinDesk 2.4 | 本地长期记忆、跨项目上下文 | 已实现（`memory.py`，SQLite FTS5，已通过离线测试） |
| WinDesk 3.0 | 双机协同、多 Agent 自动分工 | 已实现 DAG 编排与工作流引擎（`orchestrator.py`，待双机验收） |

Windows 常驻执行是暂停中的独立任务，尚未安排发布版本。现有浏览器提示和网页搜索引导不代表已实现完整远端桌面控制。

以下是额外候选功能，按使用场景分组。离线与 CI 验证通过的项已勾选，涉及真实硬件/双机的项仍需实机验收。

### 近期 · 打通文件往返

- [x] **上传附件** · 支持重名策略（询问/重命名/跳过）、分块进度、取消与 SHA-256 校验（`files_git.py`）。
- [x] **下载成果** · 校验路径边界与 SHA-256，防止目录越界与损坏文件覆盖（`files_git.py`）。
- [x] **只读文件浏览器** · 在项目根目录内预览文本、图片与目录并自动脱敏（`files_git.py`）。
- [x] **任务通知** · 工作台与客户端已接入统一状态与通知入口（待 macOS 实机弹窗验收）。

### 下一步 · 让长任务更可靠

- [x] **断线重连** · 网络恢复后按任务编号重新查询状态，补齐缺失消息，避免重复提交。
- [x] **远端任务保活（原型已实现，待双机实测）** · 已修复 `integration.sh` 编译问题并补齐跨平台锁与治理模块；仍需在配对双机上做合盖/关机验收。
- [x] **Git Diff** · 按文件查看新增、删除和修改，输出自动脱敏（`files_git.py`）。
- [x] **模型与费用** · 支持费率配置与 Token 用量归一化；费率未知时只显示用量（`governance.py`）。
- [x] **审批与隐私** · 支持逐次审批解析/映射、缓存保留期限清理与删除本地记录（`governance.py`）。

### 长期 · 扩展工作环境

- [x] **多主机配置** · 支持 Windows/Linux 多主机增删查与存储目录隔离（`hosts.py`）。
- [x] **Linux 执行端** · 适配 POSIX 路径、systemd 常驻安装脚本与 `ssh.zsh` Linux 分支（`install-resident-linux.sh`）。
- [x] **多任务面板** · 汇总跨设备活动任务、等待审批项与并行写入锁（`orchestrator.py`）。
- [x] **更多 Agent** · 新增统一适配器探测、Claude Code 流式解析与 DeepSeek 沙箱工具执行框架（`agents.py`）。
- [x] **移动端** · 交付配对 Companion HTTP 服务（`companion.py`）、Mobile Web 界面（`mobile/web/index.html`）与 iOS/iPadOS SwiftUI 客户端（`mobile/WinDeskMobile/`）。
