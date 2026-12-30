返回 [README](../README.md)

# 架构、模块说明与使用边界

## 运行原理

1. SwiftUI 把项目、对话编号、权限和消息交给本机 Python 进程。
2. Windows 模式通过 SSH 启动 Windows [Codex App Server](https://developers.openai.com/codex/app-server/)，通过标准输入输出交换 JSON-RPC 消息。Mac 模式在本机启动独立进程，仅在请求时建立临时回环端口转发。两者均无需向局域网额外开放应用端口。
3. 新对话使用 `thread/start`，续聊使用 `thread/resume`。校验返回的目录和沙箱权限后，`turn/start` 才会发送任务。
4. 客户端合并文字增量、命令输出和文件变更事件，写入本地缓存。界面约每 300 毫秒刷新一次。停止按钮发出 `turn/interrupt` 请求。

在此基础上，仓库还包含两条可选扩展链路：Windows/Linux 常驻任务队列（见 [resident.md](resident.md)）和 Session 0 后台服务 ↔ 授权本地 IPC ↔ Session 1 桌面代理的远程桌面与 Computer Use 链路（见 [desktop-agent.md](desktop-agent.md)）。

## 代码结构

| 目录 / 文件 | 职责 |
| --- | --- |
| [macos/Main.swift](../macos/Main.swift) · [macos/Chat.swift](../macos/Chat.swift) · [macos/WorkbenchViews.swift](../macos/WorkbenchViews.swift) · [macos/Core.swift](../macos/Core.swift) | 原生 macOS 窗口、输入法、项目侧栏、消息渲染、工作台界面与会话状态管理 |
| [backend/desk.py](../backend/desk.py) · [backend/common.py](../backend/common.py) · [backend/macenv.py](../backend/macenv.py) | 任务生命周期、事件处理、公共工具与 Mac 本机隔离环境 |
| [backend/workbench.py](../backend/workbench.py) · [backend/project_io.py](../backend/project_io.py) · [backend/hosts.py](../backend/hosts.py) · [backend/files_git.py](../backend/files_git.py) · [backend/governance.py](../backend/governance.py) · [backend/ecosystem.py](../backend/ecosystem.py) · [backend/automation.py](../backend/automation.py) · [backend/memory.py](../backend/memory.py) · [backend/agents.py](../backend/agents.py) · [backend/orchestrator.py](../backend/orchestrator.py) · [backend/companion.py](../backend/companion.py) | 工作台模块：文件读写、Git 差异、多主机管理、治理审批、Skills/MCP、项目记忆、双机协同与移动预览服务 |
| [backend/resident.py](../backend/resident.py) · [backend/remote-helper.py](../backend/remote-helper.py) · [scripts/windows/](../scripts/windows) · [scripts/linux/](../scripts/linux) | Windows/Linux 常驻执行服务与远端辅助脚本 |
| [backend/desktop_ipc.py](../backend/desktop_ipc.py) · [backend/desktop_service.py](../backend/desktop_service.py) · [backend/desktop_agent.py](../backend/desktop_agent.py) · [backend/desktop_win32.py](../backend/desktop_win32.py) · [backend/desktop_browser.py](../backend/desktop_browser.py) | Session 0 后台服务、授权本地 IPC 与 Session 1 远程桌面代理 |
| [mobile/web/index.html](../mobile/web/index.html) · [mobile/WinDeskMobile/Package.swift](../mobile/WinDeskMobile/Package.swift) | 本地只读移动预览页与 iOS Swift Package 客户端原型 |
| [assets/AppIcon.icns](../assets/AppIcon.icns) · [assets/preview.png](../assets/preview.png) | 应用图标与 README 界面预览图 |
| [Makefile](../Makefile) · [scripts/build.py](../scripts/build.py) · [scripts/deploy-resident.py](../scripts/deploy-resident.py) · [scripts/install.zsh](../scripts/install.zsh) · [scripts/ssh.zsh](../scripts/ssh.zsh) · [host.example.json](../host.example.json) · [.github/workflows/release.yml](../.github/workflows/release.yml) | 检查配置、编译、签名、DMG/ZIP 发布打包、SSH 传输与 CI 流程 |
| [tests/](../tests)（`test.py` · `test_build.py` · `test_mac.py` · `test_resident.py` · `test_desktop.py` · `test_workbench.py` · `test_hosts.py` · `test_files.py` · `test_features.py` · `test_ecosystem.py` · `test_collab.py` · `test_companion.py` · `mock.py` · `integration.sh`） | 离线协议/单元测试与 Swift 集成测试 |

## 使用边界

- 「同步历史」按所选设备和项目读取对应的 Codex 会话。ChatGPT 网页聊天记录独立保存。
- Mac 在 `~/.local/share/windesk-preview/` 下缓存任务内容、回复与命令输出。预览版有自己的活动记录。按敏感数据管理这些文件，不要上传真实记录。
- 当前客户端不支持交互式提权审批。项目可写允许 Codex 在沙箱许可范围内改动文件。停止任务不会撤销已执行的操作。
- 旧 SSH 模式和 Mac 本机单轮等待上限约一小时。Windows 常驻模式不设此客户端上限。

## 测试覆盖

```sh
make test
```

测试使用临时 `HOME` 和模拟服务，不需要主机配对，不访问真实 Windows，也不调用模型 API。

- `test_mac.py` 启动真实 CLI，使用模拟的本机 Responses 服务检查认证隔离、断路保护、历史、续聊和草稿切换。
- `test.py` 等离线测试覆盖目录浏览、中文消息、增量回复、续聊、历史读取、停止、写入冲突、丢失回执、重开应用、轮次错配、防重复发送、浏览器提示和配置校验。
- `Makefile` 同时执行 `ssh.zsh` 语法检查、`test_build.py`、`test_resident.py`、`test_desktop.py`、`test_workbench.py`、`test_hosts.py`、`test_files.py`、`test_features.py`、`test_ecosystem.py`、`test_collab.py`、`test_companion.py` 和 `integration.sh`。

真实 SSH、模型供应商兼容性及 Windows 沙箱仍需按 [安装与配对指南](setup.md#4-验证第一条任务) 的只读步骤另行验证。
