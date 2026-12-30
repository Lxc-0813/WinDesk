返回 [README](../README.md)

# 本机 Mac 模式与路由隔离

WinDesk 2.0 支持在 Mac 本机执行项目任务，同时通过临时 SSH 回环转发复用 Windows 侧的 CC Switch 模型路由。

## 本机 Mac 与远程 Windows 对比

| 项目 | 文件与命令 | 模型请求 | 会话 |
| --- | --- | --- | --- |
| 本机 Mac | 本机选定的目录 | 经 SSH 隧道转到 Windows 的 CC Switch | WinDesk 独立的本地 Codex 历史 |
| 远程 Windows | 远端项目目录 | 由 Windows 上的 Codex 配置决定 | Windows 上的 Codex 历史 |

## 启用步骤

1. 在 Windows 的 CC Switch 中为 Codex 选好 API 供应商并开启路由。只监听 `127.0.0.1`，保持服务运行。单独启动服务后，还要确认 Codex 已使用该路由。Windows 需允许 SSH 本地转发。
2. 在侧栏打开「Mac 工作区」，或通过「添加 Mac 文件夹」选择现有项目。项目打开时默认只读。
3. 点击「测试 Windows 路由」检查本机独立配置、远端监听进程和隧道。这个按钮不发模型请求。点「检查环境」会填入草稿，确认发送后产生一次实际任务。
4. 需要编辑时再选择「项目可写」。工作区文件不会自动同步到另一台电脑。进入模型上下文的内容会经 Windows 发给供应商。

## 独立运行环境与隔离机制

Mac 模式单独启动 `ChatGPT.app` 随附的 Codex 可执行文件，运行时需要保留该应用，无需启动 ChatGPT 窗口。

WinDesk 只给子进程指定独立的 `HOME`、`CODEX_HOME` 和临时目录，位于：

```text
~/Library/Application Support/WinDesk Preview/Local/
```

账号缓存使用 `ephemeral`，不继承外部 API 环境变量。发送前会检查账号为空、专用供应商、回环地址、执行目录及沙箱策略。路由不通时不切换到 Mac 的账号。

> [!WARNING]
> 账号与配置隔离不等同于系统用户隔离。请只添加可信的项目。

## 安装自检与 `--test-mac`

安装器启动时会离线检查 Mac 运行环境。显式指定 `--test-mac` 会另外发起一次使用供应商额度的只读任务，检查 `uname -s` 的真实终端输出是否为 `Darwin`。测试记录保存在「Mac 工作区」。不要在自检尚未结束时重复运行。
