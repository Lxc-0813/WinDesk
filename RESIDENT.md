# Windows 常驻执行

> 开发暂停。以下为原型设计与待验证的安装流程，尚未在 Windows 实机部署。请先阅读 [交接清单](HANDOFF.md)。

## 安装

Windows 需要保持登录和唤醒，锁屏可以继续工作。请使用与 SSH 配对相同的 Windows 用户、已安装的 Python 3.9+（含 sqlite3）、Windows PowerShell 5.1、原有 Codex CLI 和供应商配置。

在 Mac 运行 `make build`。只将 `.build/WinDesk-Resident.zip` 复制到 Windows，解压后在该目录打开 PowerShell。将下面两个示例路径换成已配对的 CLI 和 Windows Python 实际位置。

```powershell
.\install-resident.ps1 -Codex C:\Tools\codex.cmd -Python C:\Python312\python.exe
Get-ScheduledTask -TaskName 'WinDesk Resident'
```

安装器使用当前用户的普通权限，创建登录后自动启动的计划任务，立即启动并检查状态。它不开放端口，不修改 Codex 账号或配置。服务及敏感任务数据位于 `%LOCALAPPDATA%\WinDesk\Resident`，不要上传该目录。升级前请先完成所有任务。

Mac 使用 `.build/InstallWinDesk.command` 升级。Mac 安装包包含个人配对信息，请勿分享。Windows 项目默认「常驻执行」。服务未就绪时不会自动回退。可手动选择旧 SSH 模式，该模式断线可能中止。

## 运行和恢复

Mac 先保存任务编号。Windows 通过 SSH 接收请求，写入 SQLite 后确认，常驻进程独立启动 Codex App Server。确认接收后可以关闭 Mac。重新打开 WinDesk 后，客户端每三秒尝试同步所有项目未完成的常驻任务，按版本替换快照，不重发任务。补充消息、回答和停止也通过 SSH 交付。需要人工回答时会等待用户上线。

提交回执丢失时按任务编号核对。服务没有接收时会阻止迟到的同编号提交。服务进程重启后通过系统锁识别存活的任务，执行进程意外退出时标为结果未知，不自动重跑。未知结果可能阻止冲突写入，请先核对 Windows 的执行记录和文件。

常驻模式不设原客户端的一小时上限，保存完整的已采集事件和输出，沿用敏感内容过滤，不记录模型内部推理。每次传输完整快照，超长任务会增加内存、磁盘和网络开销。没有自动清理。不要跨执行模式对同一目录并发写入。

Windows 休眠、关机、注销或供应商故障可能中断任务。旧 SSH 任务无法中途迁移，Mac 本机任务仍依赖 Mac 运行。

## 验收与停用

运行 `python3 test_resident.py` 可在临时目录模拟离线、重连和重复提交。真实验收时发送持续数分钟的 Windows 测试任务，确认接收后关闭 Mac，在 Windows 核实进度继续。打开 WinDesk 核对原会话的命令、文件变化、回复及执行次数，再测试提问、补充、停止与断网恢复。

如需停用，先等待所有任务结束，然后在 Windows PowerShell 执行以下命令。操作会保留本地数据。

```powershell
Stop-ScheduledTask -TaskName 'WinDesk Resident'
Unregister-ScheduledTask -TaskName 'WinDesk Resident' -Confirm:$false
```
