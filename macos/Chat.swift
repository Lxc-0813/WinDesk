import AppKit
import Combine
import SwiftUI

struct Mark: View {
  var size: CGFloat = 30
  var body: some View {
    ZStack {
      RoundedRectangle(cornerRadius: size * 0.30).fill(
        LinearGradient(
          colors: [
            Color(red: 0.09, green: 0.71, blue: 0.60), Color(red: 0.01, green: 0.39, blue: 0.39),
          ], startPoint: .topLeading, endPoint: .bottomTrailing))
      Image(systemName: "rectangle.connected.to.line.below").font(
        .system(size: size * 0.54, weight: .semibold)
      ).foregroundStyle(.white)
    }.frame(width: size, height: size)
  }
}
struct Hover: ButtonStyle {
  var active = false
  func makeBody(configuration: Configuration) -> some View {
    Over(cfg: configuration, active: active)
  }
  private struct Over: View {
    var cfg: Configuration
    var active: Bool
    @StateObject private var h = Highlight()
    var body: some View {
      cfg.label.contentShape(Rectangle()).background(
        active
          ? teal.opacity(0.13) : Color.primary.opacity(cfg.isPressed ? 0.09 : h.on ? 0.055 : 0),
        in: RoundedRectangle(cornerRadius: 8)
      ).onHover { h.on = $0 }
    }
  }
}
final class Highlight: ObservableObject { @Published var on = false }
struct Mini: View {
  var icon: String, tip: String, action: () -> Void
  var body: some View {
    Button(action: action) {
      Image(systemName: icon).font(.system(size: 14, weight: .medium)).foregroundStyle(.secondary)
        .frame(width: 28, height: 28)
    }.buttonStyle(Hover()).help(tip).accessibilityLabel(tip)
  }
}
struct Side: View {
  @ObservedObject var s: Desk
  func rows(_ p: Project) -> [Chat] {
    let key = s.search.trimmingCharacters(in: .whitespacesAndNewlines)
    let chats = s.threads[p.id] ?? []
    if key.isEmpty || p.name.localizedCaseInsensitiveContains(key) { return chats }
    return chats.filter {
      ($0.title + $0.id + ($0.local?.task ?? "")).localizedCaseInsensitiveContains(key)
    }
  }
  @ViewBuilder func section(_ p: Project) -> some View {
    let items = rows(p)
    let folded = s.prefs.folded.contains(p.id) && s.search.isEmpty
    if s.search.isEmpty || !items.isEmpty || p.name.localizedCaseInsensitiveContains(s.search) {
      HStack(spacing: 1) {
        Button {
          if folded { s.prefs.folded.remove(p.id) } else { s.prefs.folded.insert(p.id) }
          s.savePrefs()
        } label: {
          Image(systemName: folded ? "chevron.right" : "chevron.down").font(
            .system(size: 10, weight: .semibold)
          ).foregroundStyle(.secondary).frame(width: 19, height: 29)
        }.buttonStyle(Hover())
        Button {
          s.choose(p)
        } label: {
          HStack(spacing: 7) {
            Image(
              systemName: p.isMac ? "laptopcomputer" : s.project == p ? "folder.fill" : "folder"
            ).foregroundStyle(
              s.project == p ? teal : Color.secondary)
            Text(p.name).font(.system(size: 13, weight: .semibold)).lineLimit(1)
            Spacer(minLength: 0)
          }.padding(.horizontal, 4).frame(height: 30)
        }.buttonStyle(Hover(active: s.project == p && s.selected.isEmpty)).help(p.path)
        Mini(icon: "square.and.pencil", tip: "在此项目中新建对话") { s.choose(p) }
      }.contextMenu {
        Button("新建对话") { s.choose(p) }
        Button(p.isMac ? "载入 Mac 独立历史" : "载入 \(p.device) 历史") { s.sync(p) }
        Button(p.isMac ? "复制 Mac 路径" : "复制 \(p.device) 路径") { copyText(p.path) }
        if p.id != "main"
          && p.path
            != home.appendingPathComponent("Library/Application Support/WinDesk Preview/Workspace").path
        {
          Button("从侧栏移除（保留文件和历史）") {
            if p == s.project { s.choose(initial) }
            s.prefs.projects.removeAll { $0.id == p.id }
            s.savePrefs()
          }.disabled(s.threads[p.id]?.contains(where: { $0.busy }) == true || s.sending)
        }
      }
      if !folded {
        ForEach(items) { c in
          Button {
            s.choose(p, c.id)
          } label: {
            HStack(spacing: 7) {
              if c.busy {
                ProgressView().controlSize(.mini)
              } else if s.prefs.pinned.contains(c.id) {
                Image(systemName: "pin.fill").font(.caption).foregroundStyle(.secondary)
              } else if ["unknown", "failed"].contains(c.local?.status ?? "") {
                Image(systemName: "exclamationmark.circle").foregroundStyle(.orange)
              }
              Text(c.title).font(.system(size: 13)).lineLimit(1)
              Spacer(minLength: 4)
              Text(stamp(c.time)).font(.system(size: 10)).foregroundStyle(.secondary)
            }.padding(.horizontal, 9).frame(height: 32)
          }.buttonStyle(Hover(active: s.selected == c.id && p == s.project)).padding(.leading, 23)
            .help(c.title)
            .contextMenu {
              Button(s.prefs.pinned.contains(c.id) ? "取消置顶" : "置顶") {
                if !s.prefs.pinned.insert(c.id).inserted { s.prefs.pinned.remove(c.id) }
                s.savePrefs()
              }
              Button("重命名") {
                s.renameID = c.id
                s.modal = "rename"
              }
              Button("复制会话编号") { copyText(c.id) }
            }
        }
        if items.isEmpty && s.search.isEmpty {
          Button(p.isMac ? "载入 Mac 独立历史" : "载入 \(p.device) 历史") { s.sync(p) }.buttonStyle(.plain)
            .foregroundStyle(.secondary)
            .font(.caption).padding(.leading, 31).padding(.vertical, 4)
        }
        if !(s.moreRows[p.id] ?? "").isEmpty {
          Button("更多对话…") { s.sync(p, more: true) }.buttonStyle(.plain).foregroundStyle(teal).font(
            .caption
          ).padding(.leading, 31)
        }
      }
    }
  }
  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack(spacing: 10) {
        Mark(size: 29)
        Text("WinDesk").font(.system(size: 18, weight: .bold))
        Text("PREVIEW").font(.system(size: 10, weight:.bold)).foregroundStyle(teal)
        Spacer()
        Mini(icon: "sidebar.left", tip: "收起侧边栏") { s.side = false }
      }.padding(.horizontal, 5)
      Button {
        s.newChat()
      } label: {
        HStack {
          Image(systemName: "square.and.pencil")
          Text("新对话").fontWeight(.medium)
          Spacer()
          Text("⌘N").opacity(0.78).font(.caption)
        }.foregroundStyle(.white).padding(.horizontal, 13).frame(height: 37).background(
          teal, in: RoundedRectangle(cornerRadius: 10))
      }.buttonStyle(.plain).keyboardShortcut("n", modifiers: .command)
      HStack(spacing: 8) {
        Image(systemName: "magnifyingglass").foregroundStyle(.secondary)
        TextField("搜索项目和对话", text: $s.search).textFieldStyle(.plain)
        if !s.search.isEmpty {
          Button {
            s.search = ""
          } label: {
            Image(systemName: "xmark.circle.fill")
          }.buttonStyle(.plain).foregroundStyle(.secondary)
        }
      }.padding(.horizontal, 11).frame(height: 32).background(
        Color.secondary.opacity(0.08), in: RoundedRectangle(cornerRadius: 9))
      HStack {
        Text("项目").font(.system(size: 12, weight: .semibold)).foregroundStyle(.secondary)
        Spacer()
        if s.checkingMac { ProgressView().controlSize(.small) }
        Mini(icon: "laptopcomputer", tip: "添加 Mac 文件夹") { s.pickMac() }.disabled(
          s.checkingMac || s.sending)
        Mini(icon: "folder.badge.plus", tip: "添加 Windows 文件夹") { s.modal = "add" }
      }.padding(.leading, 7).padding(.bottom, -9)
      ScrollView {
        LazyVStack(alignment: .leading, spacing: 3) {
          Text("本机 Mac").font(.caption).foregroundStyle(.secondary).padding(.leading, 8)
          ForEach(s.prefs.projects.filter { $0.isMac }) { p in section(p) }
          Button {
            s.pickMac()
          } label: {
            Label("添加 Mac 文件夹", systemImage: "plus").font(.callout).foregroundStyle(teal)
              .padding(.horizontal, 9).padding(.vertical, 6)
          }.buttonStyle(Hover()).disabled(s.checkingMac || s.sending)
          Divider().padding(.vertical, 6)
          Text("远程项目").font(.caption).foregroundStyle(.secondary).padding(.leading, 8)
          ForEach(s.prefs.projects.filter { !$0.isMac }) { p in section(p) }
          if !s.search.isEmpty && s.prefs.projects.allSatisfy({ rows($0).isEmpty }) {
            Text("没有匹配的对话").foregroundStyle(.secondary).padding(.leading, 12)
          }
        }
      }
      Button { s.modal = "tasks" } label: {
        HStack {
          Label("工作台", systemImage: "square.grid.2x2")
          Spacer()
          Text("任务 · 文件 · 工具").font(.caption).foregroundStyle(.secondary)
          Image(systemName: "chevron.right").font(.caption)
        }.padding(9).background(teal.opacity(0.08), in: RoundedRectangle(cornerRadius: 9))
      }.buttonStyle(.plain)
      HStack(spacing: 4) {
        Mini(icon: "sparkles", tip: "Skills 技能") { s.modal = "skills" }
        Mini(icon: "puzzlepiece.extension", tip: "MCP 插件") { s.modal = "mcp" }
        Mini(icon: "cursorarrow.click.2", tip: "自动化") { s.modal = "automation" }
        Mini(icon: "display", tip: "远程桌面 / Computer Use") { s.modal = "computer_use" }
        Mini(icon: "brain", tip: "长期记忆") { s.modal = "memory" }
        Mini(icon: "point.3.connected.trianglepath.dotted", tip: "双机协同") { s.modal = "collab" }
        Mini(icon: "iphone", tip: "移动端") { s.modal = "mobile" }
      }
      Divider()
      Button {
        s.modal = "settings"
      } label: {
        HStack(spacing: 10) {
          Image(systemName: "desktopcomputer").font(.title2)
          VStack(alignment: .leading, spacing: 4) {
            Text(target).font(.system(size: 12, weight: .medium)).lineLimit(1)
            HStack(spacing: 5) {
              Circle().fill(s.online ? teal : Color.secondary).frame(width: 7, height: 7)
              Text(s.link).font(.caption).foregroundStyle(.secondary)
            }
          }
          Spacer()
          Image(systemName: "gearshape").foregroundStyle(.secondary)
        }.padding(7)
      }.buttonStyle(Hover()).help("主机设置")
    }.padding(14).frame(minWidth: 218, idealWidth: 262, maxWidth: 345).background(
      Color(nsColor: .windowBackgroundColor))
  }
}
struct RichText: View {
  var text: String
  func inline(_ x: String) -> Text {
    if let attr = try? AttributedString(
      markdown: x, options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace))
    {
      return Text(attr)
    }
    return Text(verbatim: x)
  }
  @ViewBuilder func paragraph(_ x: String) -> some View {
    let a = x.trimmingCharacters(in: .newlines)
    if a.hasPrefix("### ") || a.hasPrefix("## ") || a.hasPrefix("# ") {
      inline(String(a.drop(while: { $0 == "#" })).trimmingCharacters(in: .whitespaces)).font(
        .headline)
    } else {
      inline(a.replacingOccurrences(of: "(?m)^[-*] ", with: "•  ", options: .regularExpression))
        .lineSpacing(5)
    }
  }
  var body: some View {
    let pieces = text.components(separatedBy: "```")
    VStack(alignment: .leading, spacing: 11) {
      ForEach(pieces.indices, id: \.self) { i in
        if i % 2 == 0 {
          let blocks = pieces[i].components(separatedBy: "\n\n")
          ForEach(blocks.indices, id: \.self) { k in if !blocks[k].isEmpty { paragraph(blocks[k]) }
          }
        } else {
          let seg = pieces[i].split(separator: "\n", maxSplits: 1, omittingEmptySubsequences: false)
          let code = seg.count > 1 ? String(seg[1]) : pieces[i]
          VStack(alignment: .leading, spacing: 7) {
            HStack {
              Text(seg.count > 1 && !seg[0].isEmpty ? String(seg[0]) : "代码").font(spec)
              Spacer()
              Mini(icon: "doc.on.doc", tip: "复制代码") { copyText(code) }
            }
            Text(verbatim: code).font(.system(size: 13, design: .monospaced)).lineSpacing(3)
          }.padding(13).background(
            Color.secondary.opacity(0.09), in: RoundedRectangle(cornerRadius: 12))
        }
      }
    }.font(.system(size: 15)).textSelection(.enabled).fixedSize(horizontal: false, vertical: true)
  }
}
struct ActionRow: View {
  let e: Event
  @StateObject var expanded = Highlight()
  var isCmd: Bool { e.kind == "command" }
  var failed: Bool { e.state.hasPrefix("exit ") && e.state != "exit 0" || e.state == "failed" }
  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      Button {
        expanded.on.toggle()
      } label: {
        HStack(spacing: 8) {
          if e.state == "running" {
            ProgressView().controlSize(.mini)
          } else {
            Image(
              systemName: failed
                ? "exclamationmark.circle"
                : isCmd ? "terminal" : e.kind == "file" ? "doc.badge.gearshape" : "square.stack"
            ).foregroundStyle(failed ? Color.orange : teal)
          }
          Text(isCmd ? "运行命令" : e.label).font(.system(size: 13, weight: .medium))
          if isCmd {
            Text(e.label.components(separatedBy: " -Command ").last ?? e.label).font(spec)
              .lineLimit(1).truncationMode(.middle)
          }
          Spacer()
          Text(e.state.hasPrefix("exit") ? e.state : "").font(spec).foregroundStyle(
            failed ? Color.orange : Color.secondary)
          Image(systemName: expanded.on ? "chevron.up" : "chevron.down").font(.caption)
        }.foregroundStyle(.secondary).contentShape(Rectangle())
      }.buttonStyle(.plain)
      if expanded.on || e.state == "running" || failed {
        if isCmd {
          VStack(alignment: .leading, spacing: 7) {
            Text(verbatim: "$ " + e.label).foregroundStyle(
              Color(red: 0.54, green: 0.94, blue: 0.81))
            if !e.text.isEmpty { Text(verbatim: e.text).foregroundStyle(.white.opacity(0.95)) }
          }.font(.system(size: 12, design: .monospaced)).lineSpacing(3).textSelection(.enabled)
            .frame(maxWidth: .infinity, alignment: .leading).padding(13).background(
              Color(red: 0.10, green: 0.14, blue: 0.17), in: RoundedRectangle(cornerRadius: 10))
        } else if !e.text.isEmpty {
          Text(verbatim: e.text).textSelection(.enabled).lineSpacing(4)
        }
      }
    }.padding(.vertical, 4)
  }
}
struct TurnBlock: View {
  @ObservedObject var s: Desk
  let t: Transcript
  var body: some View {
    VStack(alignment: .leading, spacing: 15) {
      ForEach(t.events) { e in
        Group {
          if e.kind == "prompt" {
            HStack {
              Spacer(minLength: 60)
              Text(verbatim: e.text).font(.system(size: 15)).lineSpacing(4).textSelection(.enabled)
                .padding(.vertical, 12).padding(.horizontal, 16).background(
                  Color.secondary.opacity(0.11), in: RoundedRectangle(cornerRadius: 18))
            }
          } else if e.kind == "message" {
            HStack(alignment: .top, spacing: 11) {
              Mark(size: 26)
              VStack(alignment: .leading, spacing: 7) {
                if e.state != "running", let list = SuggestedReplies(e.text) {
                  RichText(text: list.body)
                  ForEach(list.labels, id: \.self) { label in
                    Button {
                      s.useChoice(label, among: list.labels)
                    } label: {
                      HStack(spacing: 9) {
                        Image(systemName: s.draft == label ? "checkmark.circle.fill" : "circle")
                          .foregroundStyle(teal)
                        Text(verbatim: label).multilineTextAlignment(.leading).fixedSize(
                          horizontal: false, vertical: true)
                        Spacer()
                        Image(systemName: "arrow.down.left").foregroundStyle(.secondary)
                      }.padding(10).contentShape(Rectangle())
                        .background(
                          teal.opacity(s.draft == label ? 0.12 : 0.045),
                          in: RoundedRectangle(cornerRadius: 10))
                    }.buttonStyle(Hover()).disabled(s.sending || s.prompt != nil).help(
                      "填入输入框，不会自动发送")
                  }
                  Text("点选后可编辑，按回车发送").font(.caption).foregroundStyle(.secondary)
                } else if !e.text.isEmpty {
                  RichText(text: e.text)
                }
                if e.state != "running" {
                  Mini(icon: "doc.on.doc", tip: "复制回复") { copyText(e.text) }
                }
              }.frame(maxWidth: .infinity, alignment: .leading)
            }
          } else if e.kind == "browserError" {
            VStack(alignment: .leading, spacing: 7) {
              Label(e.text, systemImage: "globe.badge.chevron.backward")
                .foregroundStyle(.orange).textSelection(.enabled)
              Button("改用网页搜索 · 填入草稿") {
                s.useChoice("请只继续上次未完成的公开资料查询，优先使用可用的网页搜索。若无法访问，请说明限制，不要重复已执行的操作。", among: [])
              }.buttonStyle(.link).disabled(s.sending || s.prompt != nil)
            }.padding(.leading, 37)
          } else if e.kind == "error" {
            Label(e.text.isEmpty ? e.label : e.text, systemImage: "exclamationmark.triangle")
              .foregroundStyle(.orange).textSelection(.enabled)
          } else if e.kind != "status" {
            ActionRow(e: e).padding(.leading, 37)
          }
        }.id(t.id + "-" + String(e.id))
      }
    }.frame(maxWidth: .infinity, alignment: .leading)
  }
}
struct Welcome: View {
  @ObservedObject var s: Desk
  var body: some View {
    VStack(spacing: 17) {
      Spacer()
      Mark(size: 54)
      Text(s.project.isMac ? "在这台 Mac 上工作" : "在 \(s.project.device) 上开始工作").font(
        .system(size: 26, weight: .semibold))
      Label(s.project.path, systemImage: "folder").font(.system(size: 13, design: .monospaced))
        .foregroundStyle(.secondary).textSelection(.enabled)
      if s.project.isMac {
        Text("文件与命令在 Mac 上处理。任务内容会经 Windows 转给 API 供应商。\n独立历史与凭据，不使用 Mac 的 ChatGPT 账号。")
          .multilineTextAlignment(.center).font(.callout).foregroundStyle(.secondary).lineSpacing(4)
        Button("在 Finder 中打开项目") { NSWorkspace.shared.open(URL(fileURLWithPath: s.project.path)) }
          .buttonStyle(.link)
      }
      HStack(spacing: 10) {
        Button {
          s.draft = "请列出当前项目的主要文件，概括它的用途和目录结构。"
          s.focus += 1
        } label: {
          Label("了解项目", systemImage: "folder.badge.questionmark").padding(11)
        }
        Button {
          s.draft = "只读检查当前 Git 分支和工作区状态，概括未提交的改动。"
          s.focus += 1
        } label: {
          Label("检查改动", systemImage: "arrow.triangle.branch").padding(11)
        }
        Button {
          s.draft =
            s.project.isMac
            ? "只读执行 uname -s 和 pwd，报告系统与当前目录，不读取其他文件。"
            : "请检查这台 \(s.project.device) 电脑的 CPU、GPU、可用内存和 Python 环境。"
          s.focus += 1
        } label: {
          Label("检查环境", systemImage: "cpu").padding(11)
        }
      }.buttonStyle(Hover()).foregroundStyle(.secondary).font(.system(size: 13)).disabled(
        !s.draft.isEmpty || s.sending)
      Spacer()
    }.frame(maxWidth: .infinity)
  }
}
