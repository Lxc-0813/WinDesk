# WinDesk Preview 3.0.1

**在 Mac 上聊天，选择在本机或远程 Windows 上执行任务。**

WinDesk 是一个原生 macOS 客户端。左侧按设备和文件夹组织项目与会话，右侧显示流式回复、命令输出和文件变更。你可以在 Mac 上关闭 ChatGPT 和 DSH，直接用 WinDesk 开始新任务或继续之前的对话。

[快速开始](#快速开始) · [运行原理](#运行原理) · [测试](#测试) · [开发计划](#开发计划)

![WinDesk 界面示例，左侧项目列表，右侧显示一次 Windows 导出测试排查过程](preview.png)

*界面预览使用模拟对话和虚构主机名。项目文件保留在 Windows 上。*

## 预览分支

本分支从 `54a270f` 继续开发，使用独立应用标识、独立本地缓存和独立 Mac 运行环境。首次打开不会迁移旧版项目列表。可在侧栏重新添加已有文件夹。两版连接同一 Windows 时共享远端文件、模型额度和 Codex 会话，请避免在同一目录或同一会话同时写入。

### 工作台

从左下角进入。表中描述桌面已接入的范围，常驻与远程 SSH 仍需真机验证。

| 入口 | 操作和限制 |
| --- | --- |
| 任务总览 | 列出每个对话的最近任务，读取当前状态、设备和服务端报告的最近一次用量。点开对话可回答、补充或停止。默认 SSH。另见 [Windows 常驻指南](RESIDENT.md)。 |
| 项目文件 | 浏览文本及图片，上传和下载单个文件，单次 16 MiB。拒绝链接、常见敏感文件及同名覆盖。远端需 python.exe 或 /usr/bin/python3，版本至少 3.9。上传独立于对话的只读开关，需要单独确认。 |
| Git 变更 | 选择 Git 仓库根目录，查看已暂存和未暂存差异。未跟踪文件用项目文件预览。 |
| 双机协同 | 填写任务或导入当前对话最新完成的回复（前 16000 字），核对文字后交另一台设备复核，也可同时创建两个独立只读任务。两端分别计费，文件需手动传输。 |
| Skills 技能、项目记忆 | 按项目存储。只有启用的 SKILL.md 正文和置顶的记忆会发送给模型。单条 8000 字，合计 24000 字。禁用不清除之前的远端历史。 |
| MCP 服务 | 只在 Mac 项目的可写任务中加载已授权服务。支持本地已安装的 stdio 程序和无需登录的 HTTPS 服务。授权覆盖该服务的全部工具，独立程序可能访问沙箱外的资源。只添加可信程序，不要填写密钥。 |
| 浏览器 | 保存域名列表，确认后在本机打开 HTTPS 地址，记录初始域名。不会代替用户点击网页或控制桌面。 |
| 远程桌面 | 经 Session 0 后台服务与授权本地 IPC 调用 Session 1 桌面代理，支持 Windows 窗口截图、鼠标键盘操作、隔离浏览器 CDP 操作与 Computer Use 编排（默认全部关闭）。见 [DESKTOP_AGENT.md](DESKTOP_AGENT.md)。 |
| 主机管理 | 导入与 host.example.json 同结构的配对文件。Linux 增加 os_type 设为 linux，project 和 codex 使用绝对路径。可另填 port、key_path，仍需在 known_hosts 中预先验证主机。 |
| 移动预览 | 仅绑定 127.0.0.1，浏览器凭一次性配对码只读查看最近 50 条任务标题和进度。离开此页即停止。跨设备访问需自行配置安全隧道。 |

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

Mac 模式单独启动 ChatGPT.app 随附的 Codex 可执行文件，运行时需要保留该应用。无需启动 ChatGPT 窗口。WinDesk 只给子进程指定独立的 `HOME`、`CODEX_HOME` 和临时目录，位于 `~/Library/Application Support/WinDesk Preview/Local/`。账号缓存使用 `ephemeral`，不继承外部 API 环境变量。发送前会检查账号为空、专用供应商、回环地址、执行目录及沙箱策略。路由不通时不切换到 Mac 的账号。账号与配置隔离不等同于系统用户隔离。请只添加可信的项目。

安装器启动时会离线检查 Mac 运行环境。显式指定 `--test-mac` 会另外发起一次使用供应商额度的只读任务，检查 `uname -s` 的真实终端输出是否为 `Darwin`。测试记录保存在「Mac 工作区」。不要在自检尚未结束时重复运行。

## 1.2 断线续聊与浏览器提示

- **接回原对话** · 当前对话断线，或打开上次断线的会话时，WinDesk 自动重连。启动时如果最近一条 WinDesk 任务结果未知，会直接打开该对话。重试间隔从 2 秒逐步延长到 30 秒，也可以点「重新连接」。可在等待期间编辑草稿。
- **核对结果** · 通过 SSH 只读查询同一目录、同一会话的 Windows 历史，最多检查最近 60 轮。优先匹配轮次编号。新版在发送前保存消息编号，连接在回执前丢失时也可据此匹配。只有确认完成、失败或中止才更新本地结果，不自动重发任务。
- **继续执行** · 如果 Windows 进程随 SSH 退出，已执行的操作可能仍然有效。可在原对话里要求先核对进度，再继续剩余工作。缺少可靠结束记录时，先核对远端进程和文件，再选择「继续原对话」解锁输入。确认本身不发送任何内容。
- **浏览器** · 远程公开资料查询优先请求可用的原生网页搜索。WinDesk 会提示模型避开不可用的桌面浏览器。独立的浏览器状态标记会显示为可读提示，启动失败时可点「改用网页搜索」填入草稿。实际访问取决于 Windows 环境、供应商和网络权限。远程任务不自动控制 Mac 浏览器。工作台另有需要手动确认的本机链接入口。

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
.build/InstallWinDeskPreview.command
```

构建脚本生成本地签名的 `.build/WinDeskPreview.zip` 和安装器。安装器只写入 `~/Applications/WinDesk Preview.app`，遇到不同内容的已有预览版时会停止。也可用 `python3 build.py --config /path/to/host.local.json` 指定仓库外的配对文件。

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
- Mac 在 `~/.local/share/windesk-preview/` 下缓存任务内容、回复与命令输出。预览版有自己的活动记录。按敏感数据管理这些文件，不要上传真实记录。
- 当前客户端不支持交互式提权审批。项目可写允许 Codex 在沙箱许可范围内改动文件。停止任务不会撤销已执行的操作。
- 旧 SSH 模式和 Mac 本机单轮等待上限约一小时。Windows 常驻模式不设此客户端上限。

## 测试

```sh
make test
```

测试使用临时 HOME 和模拟服务，不需要主机配对，不访问真实 Windows，也不调用模型 API。Mac 测试启动真实 CLI，使用模拟的本机 Responses 服务检查认证隔离、断路保护、历史、续聊和草稿切换。其他测试覆盖目录浏览、中文消息、增量回复、续聊、历史读取、停止、写入冲突、丢失回执、重开应用、轮次错配、防重复发送、浏览器提示和配置校验。真实 SSH、模型供应商兼容性及 Windows 沙箱需按上面的只读步骤另行验证。

## 开发计划

本预览版的范围见上方工作台表格。原合并版本的历史计划保存在 [开发交接](HANDOFF.md)。下列功能仍待实现或验收。

- Windows 真机常驻与合盖后恢复，Linux 主机及多机联调。
- 分块传输、进度、取消与大文件断点续传。
- MCP 安装、受保护的凭据管理和逐个工具授权。
- 完整浏览器及桌面自动化，跨项目记忆的可见性管理。
- 多 Agent 自动分工和汇总，Claude Code 与 DeepSeek 适配器接入。
- 逐次工具审批、费用面板、缓存清理与系统通知。
- 局域网移动配对、iOS 客户端实机验证。
