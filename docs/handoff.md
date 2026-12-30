> 本文记录合并前的开发计划与测试状态。当前预览版入口、隔离目录和待办以 [README](../README.md) 为准。

# WinDesk 开发交接

目标是把 WinDesk 做成一套拥有独立工具生态的 AI 工作台。[README 版本路线](../README.md#开发计划) 是排期依据。仓库为 Lxc-0813/WinDesk，交接前的 main 基线为 9309f3a（1.0）。本次工作树同时包含 1.1、1.2、2.0 的积累和暂停中的常驻执行原型。

## 先区分两个版本

- 用户已安装并双机验证的是 2.0.0。Mac 本机和 Windows 远程分别执行，共用 Windows 侧的 API 额度。Mac 通过临时 SSH 回环转发使用 CC Switch。
- 当前源码已接入常驻原型，和已验证的 2.0.0 有差异。构建脚本、安装界面和协议曾临时使用 2.1.0 标识，尚未发布。正式 2.1 留给 Skills 技能管理中心。下一次打包前统一版本号，不要将原型作为 2.1 发布。
- 现有会话支持补充发送、回答问题、停止、历史分页及断线核对。旧 SSH 模式在 Mac 断线后无法保证继续执行。常驻模式只覆盖新提交的 Windows 任务。当前开发版默认选中常驻执行，未安装服务时可在输入栏明确选择 SSH 执行。

## Windows 常驻服务 · 暂停中

实现目标是 Mac 合盖、断网或关机后 Windows 继续执行，Mac 重新打开 WinDesk 后自动补齐进度。安装设计与人工验收步骤见 [resident.md](resident.md)。

- [x] resident.py 使用 SQLite 队列、固定任务编号、快照版本和独立执行进程。SSH 只负责提交、同步和控制。
- [x] desk.py 共享 App Server 会话处理，接入回答、补充、停止、写入冲突保护和丢失回执核对。
- [x] Core.swift 和 Main.swift 接入执行方式选择及跨项目轮询。安装脚本和独立 Windows 压缩包构建逻辑已编写。
- [x] 最后新增的 Swift 重开测试已修复变量名冲突（`residentJob`），并同步更新构建脚本与 GitHub Actions `macos-15` CI 工作流。
- [x] 已完成 2.1–3.0 及全部候选功能的模块化后端实现与离线单元测试（`common.py`、`hosts.py`、`files_git.py`、`governance.py`、`ecosystem.py`、`automation.py`、`memory.py`、`agents.py`、`orchestrator.py`、`companion.py`）。
- [ ] 在允许绑定回环端口的 Mac 运行 make test。test_mac.py 的模拟 HTTP 服务在本次环境被拒绝绑定 127.0.0.1，完整测试尚未跑完。
- [ ] 在配对 Windows 上验证 Python、PowerShell 脚本、计划任务权限、登录自启动、CLI 实际路径和 SSH 标准输入输出。deploy-resident.py 与 resident-setup.ps1 是可选部署原型，依赖检查未能连接 Windows，尚未安装。
- [ ] 重新构建并验证签名。早期原型曾构建成功，后续修改未完成最终构建。确认 Mac 升级、Windows 服务升级和回退流程。
- [ ] 实机验证合盖、断网、Mac 彻底关机后 Windows 仍产生新输出，重开后按原编号补齐命令、变更和回复。检查丢失回执不重复执行，测试提问、补充、停止、并发写入和多项目恢复。
- [ ] 检查 Windows 执行进程异常退出后的历史核对及手动解除冲突保护。验证服务升级时的任务竞争、长任务快照开销、磁盘占用和数据清理策略。当前依赖用户保持登录且 Windows 清醒，不能保证 Windows 注销或重启后继续原轮次。

已通过的离线检查包括 test.py、test_resident.py。模拟覆盖独立执行、回执防重、交互回答、补充、后台管理进程重启、写入冲突和停止。真实双机行为仍待确认。

## 后续版本待办

- [ ] WinDesk 2.1 · Skills 技能管理中心。
- [ ] WinDesk 2.2 · MCP 插件中心，支持安装、配置、授权和启停。
- [ ] WinDesk 2.3 · 浏览器自动化、电脑操作能力。
- [ ] WinDesk 2.4 · 本地长期记忆、跨项目上下文。
- [ ] WinDesk 3.0 · 双机协同、多 Agent 自动分工。

附件传输、成果下载、文件浏览、通知、Git Diff、模型和用量、审批与隐私、多主机等原有候选项保留在 README。

## 协作边界

所有测试先使用示例配置、临时 HOME 和模拟服务。真实配对由各开发者在本地单独完成。禁止修改 Mac 原有 ~/.codex 账号和配置。保持 WinDesk 的 HOME、CODEX_HOME、临时目录和临时认证隔离。隧道失败时不得回退到原 ChatGPT 账号。

不得提交个人配对配置、密钥、任务记录、Windows 服务数据库、已配对应用和安装包。不要把整个开发目录打包共享。提交前检查 git status、git diff --cached 和新增文件，尤其是 work、outputs、.build 和 host.local.json。
