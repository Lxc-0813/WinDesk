import AppKit
import Combine
import SwiftUI

final class Editor: NSTextView {
  var submit: (() -> Void)?
  override func keyDown(with event: NSEvent) {
    if (event.keyCode == 36 || event.keyCode == 76) && !hasMarkedText() {
      if event.modifierFlags.contains(.shift) || event.modifierFlags.contains(.option) {
        insertNewline(nil)
      } else {
        submit?()
      }
    } else {
      super.keyDown(with: event)
    }
  }
}
struct Input: NSViewRepresentable {
  @ObservedObject var s: Desk
  class Delegate: NSObject, NSTextViewDelegate {
    let s: Desk
    var focus = -1
    init(_ s: Desk) { self.s = s }
    func textDidChange(_ n: Notification) { if let e = n.object as? Editor { s.draft = e.string } }
  }
  func makeCoordinator() -> Delegate { Delegate(s) }
  func makeNSView(context: Context) -> NSScrollView {
    let v = NSScrollView()
    let e = Editor()
    v.drawsBackground = false
    v.hasVerticalScroller = true
    v.autohidesScrollers = true
    e.isRichText = false
    e.font = NSFont.systemFont(ofSize: 15)
    e.drawsBackground = false
    e.textColor = .labelColor
    e.isAutomaticQuoteSubstitutionEnabled = false
    e.isAutomaticDashSubstitutionEnabled = false
    e.isAutomaticTextReplacementEnabled = false
    e.isAutomaticSpellingCorrectionEnabled = false
    e.isVerticallyResizable = true
    e.isHorizontallyResizable = false
    e.autoresizingMask = [.width]
    e.maxSize = NSSize(
      width: CGFloat.greatestFiniteMagnitude, height: CGFloat.greatestFiniteMagnitude)
    e.textContainer?.widthTracksTextView = true
    e.textContainer?.lineFragmentPadding = 0
    e.delegate = context.coordinator
    e.submit = { [weak s] in s?.send() }
    v.documentView = e
    return v
  }
  func updateNSView(_ v: NSScrollView, context: Context) {
    guard let e = v.documentView as? Editor else { return }
    if !e.hasMarkedText() && e.string != s.draft {
      e.string = s.draft
      e.setSelectedRange(NSRange(location: (s.draft as NSString).length, length: 0))
    }
    e.isEditable = !s.sending
    if context.coordinator.focus != s.focus {
      context.coordinator.focus = s.focus
      DispatchQueue.main.async { e.window?.makeFirstResponder(e) }
    }
  }
}
final class Answers: ObservableObject {
  @Published var values = [String: String]()
}
struct PromptCard: View {
  @ObservedObject var s: Desk
  let q: Question
  @StateObject var state = Answers()
  var ready: Bool {
    q.fields.allSatisfy {
      !(state.values[$0.id] ?? "").trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }
  }
  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Label(s.project.device + " 正在等你回答", systemImage: "questionmark.bubble").font(.headline)
        Spacer()
        Button("停止任务") { s.confirmStop = true }.disabled(s.sending)
      }
      ScrollView {
        VStack(alignment: .leading, spacing: 10) {
          ForEach(q.fields) { field in
            Text(verbatim: field.question).font(.body).fixedSize(horizontal: false, vertical: true)
            ForEach(field.options.indices, id: \.self) { i in
              let opt = field.options[i]
              Button {
                state.values[field.id] = opt.label
              } label: {
                HStack(alignment: .top) {
                  Image(
                    systemName: state.values[field.id] == opt.label
                      ? "checkmark.circle.fill" : "circle"
                  ).foregroundStyle(teal)
                  VStack(alignment: .leading, spacing: 3) {
                    Text(verbatim: opt.label).fontWeight(.medium)
                    if !opt.description.isEmpty {
                      Text(verbatim: opt.description).font(.callout).foregroundStyle(.secondary)
                    }
                  }.multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                  Spacer()
                }.padding(8).frame(maxWidth: .infinity, alignment: .leading).contentShape(
                  Rectangle())
              }.buttonStyle(Hover(active: state.values[field.id] == opt.label))
            }
            if field.other {
              TextField(
                "输入你的回答",
                text: Binding(
                  get: { state.values[field.id] ?? "" }, set: { state.values[field.id] = $0 })
              ).textFieldStyle(.roundedBorder)
            }
          }
        }.frame(maxWidth: .infinity, alignment: .leading).padding(.trailing, 7)
      }.frame(height: 200).disabled(s.sending)
      HStack {
        Text("提交给当前任务 · 请勿填写密码或密钥").font(.caption).foregroundStyle(.secondary)
        Spacer()
        Button(s.sending ? "提交中…" : "提交回答") { s.live(q, answers: state.values) }
          .buttonStyle(.borderedProminent).tint(teal).disabled(!ready || s.sending)
      }
    }.padding(15).background(teal.opacity(0.05), in: RoundedRectangle(cornerRadius: 15))
      .frame(maxWidth: 785).padding(.horizontal, 29).padding(.bottom, 14)
  }
}
struct Composer: View {
  @ObservedObject var s: Desk
  let levels = ["", "low", "medium", "high", "xhigh"]
  let names = ["跟随配置", "低", "中", "高", "极高"]
  var body: some View {
    VStack(spacing: 8) {
      if s.inFlight {
        HStack(spacing: 7) {
          ProgressView().controlSize(.small)
          Text(s.sending ? "准备发送" : s.latest?.stage ?? "正在处理").font(.callout).foregroundStyle(
            .secondary
          ).lineLimit(1)
          Spacer()
        }.padding(.horizontal, 8)
      }
      VStack(spacing: 8) {
        ZStack(alignment: .topLeading) {
          if s.draft.isEmpty {
            Text(s.canSteer ? "向当前任务补充消息…" : "给 " + s.project.device + " 发送消息…").font(
              .system(size: 15)
            )
            .foregroundStyle(.tertiary)
            .allowsHitTesting(false)
          }
          Input(s: s)
        }.frame(height: 64)
        HStack(spacing: 14) {
          Menu {
            Button("只读") { s.writable = false }
            Button("允许修改项目文件") { s.writable = true }
          } label: {
            HStack(spacing: 5) {
              Image(systemName: s.writable ? "pencil.line" : "lock")
              Text(s.writable ? "项目可写" : "只读")
            }
            Image(systemName: "chevron.down").font(.caption2)
          }.fixedSize().foregroundStyle(s.writable ? Color.orange : Color.primary).help(
            "仅在需要编辑项目文件时开启项目可写"
          ).disabled(s.inFlight)
          Menu {
            ForEach(levels.indices, id: \.self) { i in Button(names[i]) { s.effort = levels[i] } }
          } label: {
            HStack(spacing: 5) {
              Image(systemName: "slider.horizontal.3")
              Text(
                s.effort.isEmpty ? "默认推理" : "推理 · " + names[levels.firstIndex(of: s.effort) ?? 0])
            }
            Image(systemName: "chevron.down").font(.caption2)
          }.fixedSize().foregroundStyle(.secondary).disabled(s.inFlight)
          if s.project.supportsResident {
            Menu {
              Button("检测并启用 Windows 常驻执行…") { s.modal = "tasks" }
              Button("SSH 会话执行，断线可能中止") { s.resident = false }
            } label: {
              Label(s.resident ? "常驻执行" : "SSH 执行", systemImage: "server.rack")
            }.fixedSize().disabled(s.inFlight)
          }
          Spacer(minLength: 0)
          Text(s.latest.flatMap { $0.model.isEmpty ? nil : $0.model } ?? "CC Switch").font(.caption)
            .foregroundStyle(.secondary).lineLimit(1)
          if s.busy {
            if s.canSteer {
              Button("补充发送") { s.send() }.buttonStyle(.borderedProminent).tint(teal)
                .disabled(!s.canSend).help("将消息补充到正在运行的这一轮")
            }
            Button {
              s.confirmStop = true
            } label: {
              Image(systemName: "stop.circle.fill").font(.system(size: 32))
            }.buttonStyle(.plain).help("停止当前任务").disabled(s.stopID == s.latest?.job_id)
          } else {
            Button {
              s.send()
            } label: {
              Image(systemName: "arrow.up.circle.fill").font(.system(size: 32)).foregroundStyle(
                s.canSend ? teal : Color.secondary.opacity(0.32))
            }.buttonStyle(.plain).help("发送 ↩").disabled(!s.canSend)
          }
        }.font(.system(size: 13)).menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize(
          horizontal: false, vertical: true)
      }.padding(.horizontal, 16).padding(.top, 16).padding(.bottom, 10)
        .background(Color(nsColor: .textBackgroundColor), in: RoundedRectangle(cornerRadius: 21))
        .overlay(RoundedRectangle(cornerRadius: 21).stroke(Color.secondary.opacity(0.26)))
        .shadow(color: .black.opacity(0.05), radius: 7, y: 2)
      HStack {
        Label(s.project.path, systemImage: "folder").lineLimit(1).truncationMode(.middle).help(
          s.project.path)
        Spacer()
        Text(
          s.lostJob != nil
            ? "重连期间可编辑草稿"
            : s.busy && !s.canSteer ? "本轮结束后可发送" : s.canSteer ? "↩ 补充发送    ⇧↩ 换行" : "↩ 发送    ⇧↩ 换行"
        )
        .fixedSize()
      }.foregroundStyle(.secondary).font(.caption).padding(.horizontal, 8)
    }.frame(maxWidth: 785).padding(.horizontal, 29).padding(.bottom, 15)
  }
}
struct Timeline: View {
  @ObservedObject var s: Desk
  var body: some View {
    ScrollViewReader { proxy in
      ScrollView {
        VStack(spacing: 24) {
          if s.loading {
            ProgressView().controlSize(.small)
          } else if !s.moreTurns.isEmpty {
            Button("载入更早的消息") { s.fetchTurns(more: true) }.buttonStyle(.plain).foregroundStyle(teal)
          }
          ForEach(s.turns) { t in TurnBlock(s: s, t: t).id(t.id) }
          Color.clear.frame(height: 1).id("bottom")
        }.frame(maxWidth: 765).padding(.horizontal, 32).padding(.top, 23).frame(maxWidth: .infinity)
      }.onChange(of: s.redraw, initial: true) { _, _ in
        if s.follow { DispatchQueue.main.async { proxy.scrollTo("bottom", anchor: .bottom) } }
      }.onChange(of: s.follow) { _, v in if v { proxy.scrollTo("bottom", anchor: .bottom) } }
        .onScrollPhaseChange { _, phase in if phase == .interacting { s.follow = false } }
        .overlay(alignment: .bottom) {
          if !s.follow {
            Button {
              s.follow = true
            } label: {
              Image(systemName: "arrow.down").padding(8).background(.regularMaterial, in: Circle())
            }.buttonStyle(.plain).help("回到最新消息").padding(8)
          }
        }
    }
  }
}
struct Panel: View {
  @ObservedObject var s: Desk
  var body: some View {
    VStack(spacing: 0) {
      HStack(spacing: 9) {
        if !s.side { Mini(icon: "sidebar.left", tip: "展开侧边栏") { s.side = true } }
        Text(s.project.name).foregroundStyle(.secondary).lineLimit(1).help(s.project.path)
        Image(systemName: "chevron.right").foregroundStyle(.tertiary).font(.caption2)
        Text(s.current?.title ?? "新对话").fontWeight(.semibold).lineLimit(1)
        Spacer()
        if s.syncing { ProgressView().controlSize(.small) }
        Button {
          s.sync(s.project)
        } label: {
          Label("同步历史", systemImage: "arrow.triangle.2.circlepath").font(.callout).padding(7)
        }.buttonStyle(Hover()).foregroundStyle(.secondary).help("读取此目录的 Codex 历史").disabled(
          s.syncing)
        Mini(icon: "square.and.pencil", tip: "新对话") { s.newChat() }
      }.padding(.horizontal, 19).frame(height: 55)
      Divider()
      if s.project.isMac {
        HStack(spacing: 8) {
          Label("Mac 执行", systemImage: "laptopcomputer").foregroundStyle(teal)
          Text("·  " + s.macStatus).foregroundStyle(.secondary)
          Spacer()
          Button(s.checkingMac ? "检查中…" : "测试 Windows 路由") { s.checkMacRoute() }
            .disabled(s.checkingMac || s.inFlight).help("检查独立凭据和 SSH 隧道，不调用模型")
        }.font(.callout).padding(.horizontal, 20).padding(.vertical, 8).background(
          teal.opacity(0.065))
      }
      if !s.project.isMac, let job = s.latest, job.instance != nil {
        HStack {
          Label("Windows 常驻任务", systemImage: "server.rack").foregroundStyle(teal)
          Text(job.busy ? (s.serviceStatus[job.job_id] ?? job.stage) : job.stage)
            .foregroundStyle(.secondary).lineLimit(2)
          Spacer()
        }.font(.callout).padding(.horizontal, 20).padding(.vertical, 8)
      }
      if s.lostJob != nil {
        HStack(spacing: 10) {
          if s.recovering {
            ProgressView().controlSize(.small)
          } else {
            Image(systemName: "arrow.triangle.2.circlepath")
          }
          Text(verbatim: s.recoveryText.isEmpty ? "连接中断，等待重连…" : s.recoveryText)
            .font(.callout).textSelection(.enabled).lineLimit(3)
          Spacer()
          if s.canConfirm {
            Button("继续原对话") { s.confirmResume = true }.disabled(s.recovering)
          }
          Button("重新连接") { s.reconnect() }.disabled(s.recovering)
        }.padding(.horizontal, 17).padding(.vertical, 9).background(teal.opacity(0.09))
      }
      if !s.notice.isEmpty {
        HStack {
          Text(verbatim: s.notice).textSelection(.enabled).font(.callout)
          Spacer()
          Mini(icon: "xmark", tip: "关闭") { s.notice = "" }
        }.padding(.horizontal, 17).padding(.vertical, 7).background(Color.orange.opacity(0.1))
      }
      if s.selected.isEmpty { Welcome(s: s) } else { Timeline(s: s).id(s.selected) }
      if let q = s.prompt { PromptCard(s: s, q: q).id(q.token) } else { Composer(s: s) }
    }.frame(minWidth: 570, maxWidth: .infinity, maxHeight: .infinity).background(
      Color(nsColor: .textBackgroundColor))
  }
}
final class Fields: ObservableObject {
  @Published var path = initialPath
  @Published var valid = ""
  @Published var name = ""
  @Published var ip = ""
  @Published var error = ""
  @Published var folders = [String]()
  @Published var checking = false
}
struct Sheet: View {
  @ObservedObject var s: Desk
  @StateObject var f = Fields()
  func browse(_ path: String) {
    f.path = path
    f.checking = true
    f.error = ""
    f.folders = []
    f.valid = ""
    request(s.project, s.ip, "browse", ["directory": path]) { r in
      f.checking = false
      if let path = r.path, let folders = r.folders {
        f.valid = path
        f.path = path
        f.folders = folders
      } else {
        f.error = r.error ?? "目录读取失败"
      }
    }
  }
  var ready: Bool { !f.checking && f.valid == f.path && !f.valid.isEmpty && f.valid.count > 3 }
  var picker: some View {
    VStack(alignment: .leading, spacing: 12) {
      Text("添加 Windows 项目").font(.title2.bold())
      Text("选择 Windows 上已有的文件夹，也可以输入完整路径后点击读取。").foregroundStyle(.secondary)
      HStack {
        Button {
          browse(f.path + "\\..")
        } label: {
          Image(systemName: "arrow.up")
        }.disabled(f.checking || f.path.count <= 3)
        TextField("Windows 路径", text: $f.path).onSubmit { browse(f.path) }.disabled(f.checking)
        Button("读取") { browse(f.path) }.disabled(f.checking)
      }
      if f.checking {
        ProgressView("正在读取 Windows 目录…").frame(maxWidth: .infinity, minHeight: 250)
      } else {
        ScrollView {
          LazyVStack(alignment: .leading, spacing: 2) {
            if f.valid == f.path {
              if f.folders.isEmpty { Text("此目录下没有子文件夹").foregroundStyle(.secondary).padding() }
              ForEach(f.folders, id: \.self) { folder in
                Button {
                  browse(f.path + "\\" + folder)
                } label: {
                  HStack {
                    Image(systemName: "folder.fill").foregroundStyle(teal)
                    Text(verbatim: folder)
                    Spacer()
                    Image(systemName: "chevron.right").foregroundStyle(.secondary)
                  }.padding(8)
                }.buttonStyle(Hover())
              }
            }
          }.padding(5)
        }.frame(height: 250).background(
          Color.secondary.opacity(0.06), in: RoundedRectangle(cornerRadius: 10))
      }
      TextField("项目名称（默认使用文件夹名）", text: $f.name)
      if !f.error.isEmpty { Text(f.error).foregroundStyle(.orange).textSelection(.enabled) }
      HStack {
        cancel
        Spacer()
        Button("添加当前文件夹") {
          let name = f.name.trimmingCharacters(in: .whitespacesAndNewlines)
          s.add(f.valid, name.isEmpty ? String(f.valid.split(separator: "\\").last ?? "") : name)
        }.disabled(!ready || s.sending)
      }
    }.onAppear { browse(f.path) }
  }
  var cancel: some View { Button("取消") { s.modal = "" }.keyboardShortcut(.cancelAction) }
  var settings: some View {
    VStack(alignment: .leading, spacing: 15) {
      Label("连接设置", systemImage: "desktopcomputer").font(.title2.bold())
      Text(host.user + " @ " + target + "    ·    SSH 22").font(.body.monospaced())
      TextField("Windows 的 10.x.x.x 地址", text: $f.ip)
      Text("连接时会核对已配对的主机和 Mac 公钥。地址只对 WinDesk 生效。模型和 API 由 Windows 端的 CC Switch 提供。")
        .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
      Divider()
      Text("Mac 项目在本机独立进程中执行，需 Windows CC Switch 开启 Codex 本地路由。Windows 项目仍在远端执行。新打开的对话默认只读。")
        .foregroundStyle(.secondary)
        .fixedSize(horizontal: false, vertical: true)
      HStack {
        cancel
        Spacer()
        Button("保存并测试") {
          s.notice = ""
          s.prefs.ip = f.ip.trimmingCharacters(in: .whitespacesAndNewlines)
          s.savePrefs()
          s.modal = ""
          s.ping()
        }.disabled(!validIP).keyboardShortcut(.defaultAction)
      }
    }.onAppear { f.ip = s.ip }
  }
  var validIP: Bool {
    let octets = f.ip.split(separator: ".", omittingEmptySubsequences: false)
    return octets.count == 4 && octets[0] == "10" && octets.allSatisfy { UInt8($0) != nil }
  }
  var body: some View {
    Group {
      if s.modal == "add" {
        picker
      } else if s.modal == "settings" {
        settings
      } else if [
        "skills", "mcp", "automation", "memory", "collab", "hosts", "tasks", "mobile", "files",
        "git", "computer_use",
      ].contains(s.modal) {
        WorkbenchSheet(s: s, section: s.modal)
      } else {
        VStack(alignment: .leading, spacing: 16) {
          Text("在这台 Mac 上重命名对话").font(.headline)
          TextField("对话标题", text: $f.name)
          HStack {
            cancel
            Spacer()
            Button("保存") {
              s.prefs.titles[s.renameID] = f.name
              s.savePrefs()
              s.modal = ""
            }.keyboardShortcut(.defaultAction).disabled(f.name.isEmpty)
          }
        }.onAppear {
          f.name =
            s.threads.values.flatMap { $0 }.first(where: { $0.id == s.renameID })?.title ?? ""
        }
      }
    }.textFieldStyle(.roundedBorder).padding(25).frame(
      width: s.modal == "add"
        ? 550
        : [
          "skills", "mcp", "automation", "memory", "collab", "hosts", "tasks", "mobile", "files",
          "git", "computer_use",
        ].contains(s.modal)
          ? 864 : 430)
  }
}
struct Root: View {
  @StateObject var s = Desk()
  let clock = Timer.publish(every: 0.30, on: .main, in: .common).autoconnect()
  var body: some View {
    HSplitView {
      if s.side { Side(s: s) }
      Panel(s: s)
    }.frame(minWidth: 850, minHeight: 580)
      .onAppear { s.openWindow() }
      .onReceive(clock) { _ in s.tick() }
      .sheet(isPresented: Binding(get: { !s.modal.isEmpty }, set: { if !$0 { s.modal = "" } })) {
        Sheet(s: s)
      }
      .confirmationDialog("已确认上一轮停止？", isPresented: $s.confirmResume) {
        Button("已核对，继续原对话") { s.acceptUnverified() }
        Button("继续等待", role: .cancel) {}
      } message: {
        Text("请先检查执行设备上的进程和文件，避免重复修改。继续只会解锁输入，不会重新派发旧任务。")
      }
      .confirmationDialog("停止当前任务？", isPresented: $s.confirmStop) {
        Button("请求停止", role: .destructive) { s.stop() }
        Button("继续运行", role: .cancel) {}
      } message: {
        Text("已执行的操作不会自动撤销。")
      }
  }
}
@main struct WinDeskApp: App {
  var body: some Scene {
    Window("WinDesk Preview", id: "main") { Root() }.defaultSize(width: 1140, height: 770)
  }
}
