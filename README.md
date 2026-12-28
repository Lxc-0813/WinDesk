# WinDesk

**在 Mac 上聊天，让 Windows 上的 Codex 在项目目录里工作。**

WinDesk 是一个原生 macOS 客户端。左侧按 Windows 文件夹组织项目与会话，右侧显示流式回复、命令输出和文件变更。你可以在 Mac 上关闭 ChatGPT 和 DSH，直接用 WinDesk 开始新任务或继续之前的对话。

[快速开始](#快速开始) · [运行原理](#运行原理) · [测试](#测试) · [开发计划](#开发计划)

![WinDesk 界面示例，左侧项目列表，右侧显示一次 Windows 导出测试排查过程](preview.png)

*界面预览使用模拟对话和虚构主机名。项目文件保留在 Windows 上。*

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

- **Mac** · Apple Silicon，macOS 15 或更高版本，安装 Xcode Command Line Tools。构建及运行需要 `swiftc`、`make`、`/usr/bin/python3`（3.9+）、OpenSSH 和系统自带的签名工具。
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

构建脚本生成本地签名的应用压缩包和安装器。安装器校验文件后将应用放入 `~/Applications/WinDesk.app`，不会自动覆盖不同版本。可以先解压 `.build/WinDesk.zip` 试用。主机配置也可保存在仓库外，使用 `python3 build.py --config /path/to/host.local.json` 指定。

**请勿分享本机构建产物。** 它们包含配对地址、用户名、指纹和路径。源码仓库仅保留示例配置。更换主机需更新配置并重新构建。只有地址变化时，可以点击左下角的主机设置修改并重测。

### 4. 验证第一条任务

等左下角显示「已连接」，保留只读模式，发送下面的消息。

> 请实际调用一次 PowerShell，执行 hostname 和 Get-Location。只回复主机名和工作目录。

展开命令，检查退出码和目录。接着在同一对话里询问上一轮返回的目录，再点击「同步历史」确认可以重新打开会话。真实对话会消耗 Windows 端配置的 API 额度。

## 运行原理

1. SwiftUI 把项目、对话编号、权限和消息交给本机 Python 进程。
2. Python 通过 SSH 启动 Windows [Codex App Server](https://developers.openai.com/codex/app-server/)，通过标准输入输出交换 JSON-RPC 消息。无需额外开放应用端口。
3. 新对话使用 `thread/start`，续聊使用 `thread/resume`。校验返回的目录和沙箱权限后，`turn/start` 才会发送任务。
4. 客户端合并文字增量、命令输出和文件变更事件，写入本地缓存。界面约每 300 毫秒刷新一次。停止按钮发出 `turn/interrupt` 请求。

| 文件 | 职责 |
| --- | --- |
| [Main.swift](Main.swift) · [Chat.swift](Chat.swift) | 原生窗口、输入法、项目侧栏、消息渲染 |
| [Core.swift](Core.swift) | 选择会话、管理草稿、合并本地及远程历史 |
| [desk.py](desk.py) · [ssh.zsh](ssh.zsh) | 任务生命周期、事件处理、SSH 配对和传输 |
| [build.py](build.py) · [install.zsh](install.zsh) | 检查配置、编译、签名与安装 |
| [test.py](test.py) · [mock.py](mock.py) · [integration.sh](integration.sh) | 离线协议测试与 Swift 集成测试 |

### 使用边界

- 「同步历史」读取当前目录下的 Windows Codex 会话。ChatGPT 网页聊天记录独立保存。
- Mac 在 `~/.local/share/win-worker/` 下缓存任务内容、回复与命令输出。默认项目与早期 WinWorker 共用活动记录。按敏感数据管理这些文件，不要上传真实记录。
- 当前客户端不支持交互式提权审批。项目可写允许 Codex 在沙箱许可范围内改动文件。停止任务不会撤销已执行的操作。
- 单轮等待上限约一小时。网络中断时，先同步历史并核对远端文件状态，再决定是否重新派发写入任务。

## 测试

```sh
make test
```

测试使用临时 HOME 和模拟服务，不需要主机配对，不访问真实 Windows，也不调用模型 API。覆盖目录浏览、中文消息、增量回复、续聊、历史读取、停止、写入冲突和配置校验。真实 SSH、模型供应商兼容性及 Windows 沙箱需按上面的只读步骤另行验证。

## 开发计划

以下是候选功能，按使用场景分组。完成一项并通过验证后再勾选。

### 近期 · 打通文件往返

- [ ] **上传附件** · 把 Mac 文件拖入输入框，确认 Windows 目标目录，处理重名、进度与取消。
- [ ] **下载成果** · 在对话里点击生成的报告、图片或代码，选择 Mac 保存位置并校验文件。
- [ ] **只读文件浏览器** · 在当前项目内预览文本、图片和目录，复制远端路径。
- [ ] **任务通知** · 后台执行完成、失败或需要人工处理时发出 macOS 通知，点击回到对应会话。

### 下一步 · 让长任务更可靠

- [ ] **断线重连** · 网络恢复后按任务编号重新查询状态，补齐缺失消息，避免重复提交。
- [ ] **远端任务保活** · 让 Windows 独立保存任务进度，Mac 休眠或退出后仍可恢复查看。
- [ ] **Git Diff** · 按文件查看新增、删除和修改，在提交前逐项检查。
- [ ] **模型与费用** · 读取可用模型，显示各轮 Token 用量。费率未知时只显示用量。
- [ ] **审批与隐私** · 增加逐次审批、缓存保留期限和删除本地记录的入口。

### 长期 · 扩展工作环境

- [ ] **多主机配置** · 在界面配对不同 Windows 电脑，按主机隔离项目、密钥与历史。
- [ ] **Linux 执行端** · 适配 POSIX 路径和远程启动命令，复用现有会话界面。
- [ ] **多任务面板** · 汇总队列与运行状态，隔离并行写入的工作区。
- [ ] **更多 Agent** · 评估 Claude Code、DeepSeek Harness 等后端的会话、工具事件与权限接口。
- [ ] **移动端** · 探索 iPhone 和 iPad 上的进度查看、任务停止与审批。
