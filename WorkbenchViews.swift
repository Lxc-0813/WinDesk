import SwiftUI

struct WorkbenchSheet: View {
  @ObservedObject var s: Desk
  let section: String

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack {
        Text(title).font(.title2.bold())
        Spacer()
        Button("关闭") { s.modal = "" }.keyboardShortcut(.cancelAction)
      }
      Divider()
      Text(subtitle).foregroundStyle(.secondary)
      Spacer()
    }
    .padding(24)
    .frame(width: 560, height: 380)
  }

  private var title: String {
    switch section {
    case "skills": return "Skills 技能管理中心"
    case "mcp": return "MCP 插件中心"
    case "automation": return "浏览器与电脑自动化"
    case "memory": return "本地长期记忆"
    case "collab": return "双机协同与多 Agent"
    case "hosts": return "多主机配置（Windows / Linux）"
    case "tasks": return "多任务面板"
    case "mobile": return "移动端配对"
    case "files": return "只读文件浏览器"
    case "git": return "Git Diff"
    default: return "WinDesk 工作台"
    }
  }

  private var subtitle: String {
    switch section {
    case "skills": return "管理本地与远端 SKILL.md 技能模板、启用状态与项目上下文注入。"
    case "mcp": return "安装、授权、测试 stdio/HTTP MCP 服务；密钥独立保存，不回传模型。"
    case "automation": return "配置域名白名单、人工审批门禁与审计日志。"
    case "memory": return "SQLite FTS5 本地长期记忆库，支持跨项目检索与自动过滤密钥。"
    case "collab": return "Mac / Windows / Linux 多节点 DAG 分工与成果汇总。"
    case "hosts": return "按主机隔离 Windows 与 Linux 项目、SSH 密钥与执行后端。"
    case "tasks": return "汇总跨设备活动任务、等待审批项与并行写入锁。"
    case "mobile": return "生成 6 位配对码连接 Mobile Web 或 iOS/iPadOS 客户端。"
    case "files": return "在项目根目录内只读预览文本、图片与目录结构。"
    case "git": return "按文件查看新增、删除与修改差异，已自动脱敏敏感字段。"
    default: return "WinDesk 3.0"
    }
  }
}
