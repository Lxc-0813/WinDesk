import AppKit
import Combine
import CryptoKit
import SwiftUI

#if TESTING
  let home = URL(fileURLWithPath: ProcessInfo.processInfo.environment["HOME"]!)
#else
  let home = FileManager.default.homeDirectoryForCurrentUser
#endif
let cacheRoot = home.appendingPathComponent(".local/share/windesk-preview")
// The build script validates this resource before signing the app.
struct Host: Decodable {
  let name: String, user: String, address: String, project: String
}
let host: Host = try! JSONDecoder().decode(
  Host.self, from: Data(contentsOf: Bundle.main.url(forResource: "host", withExtension: "json")!))
let target = host.name
let initialPath = host.project
let initial = Project(
  id: "main", name: String(initialPath.split(separator: "\\").last!), path: initialPath)
let teal = Color(red: 0.03, green: 0.56, blue: 0.49)
let subdued = Color.secondary
let spec = Font.system(size: 11, weight: .medium, design: .monospaced)
func copyText(_ str: String) {
  let p = NSPasteboard.general
  p.clearContents()
  p.setString(str, forType: .string)
}
func stamp(_ at: Double) -> String {
  if at < 1 { return "" }
  let d = Date(timeIntervalSince1970: at > 1e12 ? at / 1000 : at)
  let f = DateFormatter()
  f.dateFormat = Calendar.current.isDateInToday(d) ? "HH:mm" : "MM/dd HH:mm"
  return f.string(from: d)
}
func jsonFile<T: Decodable>(_ path: URL) -> T? {
  guard let d = try? Data(contentsOf: path) else { return nil }
  return try? JSONDecoder().decode(T.self, from: d)
}
struct Project: Codable, Identifiable, Equatable {
  var id: String, name: String, path: String
  var isMac: Bool { id.hasPrefix("mac-") }
  var system: String?
  var device: String { isMac ? "Mac" : system ?? "Windows" }
  var supportsResident: Bool { !isMac && !id.hasPrefix("host-") }
  static func mac(_ url: URL) -> Project {
    let path = url.standardizedFileURL.resolvingSymlinksInPath().path
    let hex = SHA256.hash(data: Data(path.utf8)).prefix(18).map { String(format: "%02x", $0) }
      .joined()
    return Project(id: "mac-" + hex, name: url.lastPathComponent, path: path)
  }
  var root: URL { cacheRoot.appendingPathComponent(id == "main" ? "activity" : "windesk/" + id) }
}
struct Prefs: Codable {
  var projects = [initial], ip = "", titles = [String: String](), pinned = Set<String>(),
    folded = Set<String>()
}
struct Event: Decodable, Identifiable {
  var id: Int, kind: String, label: String, text: String, state: String
}
// Interpret only standalone assistant control lines. Keep quoted examples,
// fenced code, terminal output and user messages intact.
extension Event {
  var presented: Event? {
    guard kind == "message", text.contains("::") || (state == "running" && text.hasSuffix(":"))
    else { return self }
    var value = self
    let marker = "::browser-complete"
    var fence = ""
    var output = [String]()
    let lines = text.components(separatedBy: "\n")
    var failed = false
    for (index, line) in lines.enumerated() {
      let raw = line.trimmingCharacters(in: .whitespacesAndNewlines)
      if !fence.isEmpty {
        if raw.hasPrefix(fence) { fence = "" }
      } else if raw.hasPrefix("~~~") || raw.hasPrefix("```") {
        fence = String(raw.prefix(3))
      } else if !line.hasPrefix("    ") && !line.hasPrefix("\t") && !raw.isEmpty {
        if raw.hasPrefix(marker + "{"), raw.hasSuffix("}"),
          let start = raw.firstIndex(of: "\""), let end = raw.lastIndex(of: "\""), start < end,
          raw[..<start].replacingOccurrences(of: " ", with: "") == marker + "{title=",
          raw[raw.index(after: end)...].trimmingCharacters(in: .whitespaces) == "}"
        {
          let title = String(raw[raw.index(after: start)..<end])
          let error =
            title.range(
              of: #"(?i)fail|error|unavailable|could not|unable|失败|无法|出错"#,
              options: .regularExpression) != nil
          failed = failed || error
          output.append(
            error
              ? (title.lowercased().contains("startup")
                ? "Windows 浏览器启动失败，未能打开网页。" : "浏览器操作失败 · " + title) : "浏览器 · " + title)
          continue
        }
        if state == "running" && index == lines.count - 1
          && ((marker.hasPrefix(raw) && raw.count >= 2) || raw.hasPrefix(marker + "{"))
        {
          continue
        }
      }
      output.append(line)
    }
    value.text = output.joined(separator: "\n")
    if value.text.isEmpty { return nil }
    if failed && output.filter({ !$0.isEmpty }).count == 1 { value.kind = "browserError" }
    return value
  }
}
struct ChoiceOption: Decodable {
  let label: String
  let description: String
}
struct ChoiceField: Decodable, Identifiable {
  let id: String
  let question: String
  let other: Bool
  let options: [ChoiceOption]
}
struct Question: Decodable {
  let token: String
  let fields: [ChoiceField]
}

// Plain Markdown choices only edit the user's draft.
struct SuggestedReplies {
  let body: String
  let labels: [String]
  init?(_ text: String) {
    guard !text.contains("~~~"), !text.contains("```") else { return nil }
    var lines = text.split(whereSeparator: \.isNewline).map {
      String($0).trimmingCharacters(in: .whitespaces)
    }.filter { !$0.isEmpty }
    var options = [String]()
    while let last = lines.last,
      let prefix = last.range(
        of: #"^(?:[-+*•·]|\d{1,2}[.)、]|[A-H][.)、])\s*"#, options: .regularExpression)
    {
      let value = String(last[prefix.upperBound...]).trimmingCharacters(in: .whitespaces)
      guard (1...140).contains(value.count), !value.hasPrefix("["), !value.contains("://") else {
        return nil
      }
      options.insert(value, at: 0)
      lines.removeLast()
    }
    guard (2...8).contains(options.count), Set(options).count == options.count,
      let question = lines.last,
      question.contains("？") || question.contains("?") || question.contains("请选择")
    else { return nil }
    self.labels = options
    self.body = lines.joined(separator: "\n")
  }
}
struct Job: Decodable {
  var tokens: Int?
  var instance: String?
  var question: Question?
  var live_input: Bool?
  var job_id: String, thread_id: String, task: String, client: String, status: String,
    stage: String, created: Double, updated: Double, model: String, mode: String
  var turn_id: String?, events: [Event]?, sent: Bool?
  var uncertain: Bool { status == "unknown" || (status == "pending" && !busy) }
  var key: String { thread_id.isEmpty ? job_id : thread_id }
  var busy: Bool { status == "pending" && (instance != nil || Date().timeIntervalSince1970 - updated < 60) }
}
struct Transcript: Decodable, Identifiable {
  var id: String, created: Double, events: [Event]
}
struct Remote: Decodable, Identifiable { var id: String, title: String, time: Double }
struct PanelRow: Decodable, Identifiable {
  let id: String, title: String
  var detail: String?, body: String?, kind: String?, active: Bool?, path: String?
}
struct PanelData: Decodable {
  var rows: [PanelRow]?, note: String?, text: String?, image: String?, ready: Bool?,
    meta: [String: String]?
}
struct Response: Decodable {
  var panel: PanelData?
  var resolution: String?, matched: String?
  var id: String?, error: String?, cursor: String?, folders: [String]?, path: String?,
    rows: [Remote]?, turns: [Transcript]?, ok: Bool?
}
struct Chat: Identifiable {
  var id: String, title: String, time: Double, local: Job?
  var busy: Bool { local?.busy == true }
}
func request(
  _ project: Project, _ ip: String, _ op: String, _ fields: [String: String],
  _ done: @escaping (Response) -> Void
) {
  var args = fields
  args["op"] = op
  args["ip"] = ip
  args["path"] = project.path
  args["project"] = project.id
  let input = try! JSONEncoder().encode(args)
  DispatchQueue.global(qos: .userInitiated).async {
    var result = Response()
    do {
      let proc = Process()
      let i = Pipe()
      let o = Pipe()
      proc.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
      proc.arguments = ["-I", Bundle.main.resourceURL!.appendingPathComponent("desk.py").path]
      proc.currentDirectoryURL = home
      proc.standardInput = i
      proc.standardOutput = o
      proc.standardError = FileHandle.nullDevice
      try proc.run()
      try i.fileHandleForWriting.write(contentsOf: input)
      try i.fileHandleForWriting.close()
      let data = o.fileHandleForReading.readDataToEndOfFile()
      proc.waitUntilExit()
      result = try JSONDecoder().decode(Response.self, from: data)
    } catch { result.error = "本机连接程序未能启动或返回异常。" + error.localizedDescription }
    let out = result
    DispatchQueue.main.async { done(out) }
  }
}
final class Desk: ObservableObject {
  @Published var prefs = Prefs()
  @Published var project = initial
  @Published var selected = ""
  @Published var draft = ""
  @Published var writable = false
  @Published var effort = ""
  @Published var search = ""
  @Published var threads = [String: [Chat]]()
  @Published var turns = [Transcript]()
  @Published var sending = false
  @Published var follow = true
  @Published var side = true
  @Published var modal = ""
  @Published var notice = ""
  @Published var link = "未检测"
  @Published var checkingMac = false
  @Published var macStatus = "仅使用 Windows API"
  @Published var syncing = false
  @Published var loading = false
  @Published var moreTurns = ""
  @Published var moreRows = [String: String]()
  @Published var focus = 0
  @Published var redraw = 0
  @Published var stopID = ""
  @Published var resident = false
  @Published var serviceStatus = [String: String]()
  private var watching = Set<String>()
  private var nextWatch = Date.distantPast
  @Published var confirmStop = false
  @Published var recovering = false
  @Published var recoveryText = ""
  @Published var canConfirm = false
  @Published var confirmResume = false
  @Published private var acknowledged = ""
  private var observing = ""
  private var retryAt = Date.distantPast
  private var retryDelay = 2.0
  private var matchedTurn = ""
  @Published var renameID = ""
  private var remotes = [String: [Remote]]()
  private var archive = [String: [Transcript]]()
  private var fetched = [String: String]()
  private var cached = [String: Job]()
  private var drafts = [String: String]()
  private var lastSig = ""
  private var mapping = [String: String]()
  private var currentLoad = ""
  private var hostQuery = ""
  private var lastCheck = Date.distantPast
  private var file: URL { cacheRoot.appendingPathComponent("windesk/preferences.json") }
  var current: Chat? { threads[project.id]?.first(where: { $0.id == selected }) }
  var latest: Job? { current?.local }
  var busy: Bool { current?.busy == true }
  var inFlight: Bool { busy || sending }
  var online: Bool { link == "已连接" }
  var prompt: Question? { busy ? latest?.question : nil }
  var canSteer: Bool {
    busy && latest?.live_input == true && latest?.turn_id != nil && prompt == nil
      && stopID != latest?.job_id
  }
  var lostJob: Job? {
    guard let j = latest, j.uncertain, j.client == "WinDesk", !j.thread_id.isEmpty,
      j.job_id != acknowledged
    else { return nil }
    return j
  }
  var canSend: Bool {
    (!busy || canSteer) && !sending && !loading && lostJob == nil
      && !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
  }
  var ip: String {
    if !prefs.ip.isEmpty { return prefs.ip }
    return host.address
  }
  init() {
    if let cfg: Prefs = jsonFile(file), cfg.projects.first == initial { prefs = cfg }
    let workspace = home.appendingPathComponent("Library/Application Support/WinDesk Preview/Workspace")
    if FileManager.default.fileExists(atPath: workspace.path) {
      var starter = Project.mac(workspace)
      starter.name = "Mac 工作区"
      if !prefs.projects.contains(where: { $0.id == starter.id }) { prefs.projects.append(starter) }
    }
    refresh(true)
  }
  func savePrefs() {
    do {
      try FileManager.default.createDirectory(
        at: file.deletingLastPathComponent(), withIntermediateDirectories: true,
        attributes: [.posixPermissions: 0o700])
      try JSONEncoder().encode(prefs).write(to: file, options: .atomic)
      try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: file.path)
    } catch { notice = "偏好保存失败。" + error.localizedDescription }
    refresh(true)
  }
  func ping() {
    let token = UUID().uuidString
    hostQuery = token
    link = "连接中"
    lastCheck = Date()
    request(initial, ip, "ping", [:]) { r in
      guard self.hostQuery == token else { return }
      self.link = r.ok == true ? "已连接" : "未连接"
      if let e = r.error { self.notice = e }
    }
  }
  func title(_ key: String, _ name: String) -> String {
    let first = name.replacingOccurrences(of: "\n", with: " ").trimmingCharacters(
      in: .whitespacesAndNewlines)
    return prefs.titles[key] ?? (first.isEmpty ? "未命名对话" : String(first.prefix(70)))
  }
  func refresh(_ force: Bool = false) {
    var all = [String: [Job]]()
    for p in prefs.projects {
      let index = p.root.appendingPathComponent("index")
      let files =
        (try? FileManager.default.contentsOfDirectory(at: index, includingPropertiesForKeys: nil))
        ?? []
      let js = files.filter { $0.pathExtension == "json" }.compactMap { u -> Job? in
        let k = u.path
        if let j = cached[k], j.status != "pending", j.status != "unknown" { return j }
        if let j: Job = jsonFile(u) {
          cached[k] = j
          return j
        }
        return cached[k]
      }.sorted { $0.created < $1.created }
      all[p.id] = js
      for j in js where !j.thread_id.isEmpty { mapping[j.job_id] = j.thread_id }
    }
    if let next = mapping[selected], next != selected {
      if let d = drafts.removeValue(forKey: project.id + selected) { drafts[project.id + next] = d }
      selected = next
    }
    var sigParts = [String]()
    sigParts.append(project.id)
    sigParts.append(selected)
    for k in all.keys.sorted() {
      for j in all[k] ?? [] {
        sigParts.append(j.job_id)
        sigParts.append(String(j.updated))
        sigParts.append(String(j.busy))
      }
    }
    let sig = sigParts.joined(separator: "|")
    watchResidents(all)
    if !force && sig == lastSig { return }
    lastSig = sig
    var dict = [String: [Chat]]()
    for p in prefs.projects {
      var lines = [String: Chat]()
      for r in remotes[p.id] ?? [] {
        lines[r.id] = Chat(id: r.id, title: title(r.id, r.title), time: r.time, local: nil)
      }
      let list = all[p.id] ?? []
      for j in list {
        let orig = lines[j.key]
        let label = j.client == "自检" ? "连接与续聊自检" : j.task
        let name = orig?.title ?? title(j.key, label)
        lines[j.key] = Chat(id: j.key, title: name, time: max(orig?.time ?? 0, j.created), local: j)
      }
      dict[p.id] = lines.values.sorted { a, b in
        let aa = prefs.pinned.contains(a.id)
        let bb = prefs.pinned.contains(b.id)
        return aa != bb ? aa : a.time > b.time
      }
    }
    threads = dict
    let subset = (all[project.id] ?? []).filter { $0.key == selected }
    var ids = Set(subset.compactMap { $0.turn_id })
    if !matchedTurn.isEmpty { ids.insert(matchedTurn) }
    var out = (archive[selected] ?? []).filter { !ids.contains($0.id) }
    for j in subset {
      guard
        let item: Job = jsonFile(project.root.appendingPathComponent("runs/" + j.job_id + ".json"))
      else { continue }
      var ev = (item.events ?? []).filter { $0.kind != "status" }
      if item.uncertain {
        if item.job_id == observing, !matchedTurn.isEmpty,
          let remote = archive[selected]?.first(where: { $0.id == matchedTurn }),
          remote.events.contains(where: { $0.kind == "message" })
        {
          ev = remote.events
        }
        ev = ev.map { event in
          var e = event
          if e.state == "running" { e.state = "" }
          return e
        }
      }
      if ev.first?.kind != "prompt" {
        ev.insert(Event(id: -1, kind: "prompt", label: "我", text: item.task, state: ""), at: 0)
      }
      if item.status == "pending" && !item.busy {
        ev.append(
          Event(
            id: -2, kind: "error", label: "状态未知", text: "未收到新进度。请核对原任务的执行情况，勿直接重复发送。",
            state: ""))
      }
      out.append(Transcript(id: item.turn_id ?? item.job_id, created: j.created, events: ev))
    }
    turns = out.sorted { $0.created < $1.created }.map { row in
      var t = row
      t.events = row.events.compactMap { $0.presented }
      return t
    }
    redraw += 1
    if let j = latest, !project.isMac {
      if j.busy && j.sent == true && !online { link = "已连接" }
      if (j.status == "failed" || j.status == "unknown") && (j.events == nil)
        && j.updated > lastCheck.timeIntervalSince1970 && j.stage.contains("连接")
      {
        link = "未连接"
      }
    }
  }
  func watchResidents(_ all: [String: [Job]]) {
    guard Date() >= nextWatch else { return }
    nextWatch = Date().addingTimeInterval(3)
    for p in prefs.projects where !p.isMac {
      for j in all[p.id] ?? [] where j.instance != nil && j.status == "pending" {
        guard !watching.contains(j.job_id) else { continue }
        watching.insert(j.job_id)
        request(p, ip, "watch", ["id": j.job_id]) { r in
          self.watching.remove(j.job_id)
          self.serviceStatus[j.job_id] = r.error ?? "Windows 进度已同步"
          self.refresh(true)
        }
      }
    }
  }

  func choose(_ p: Project, _ key: String = "") {
    guard !sending else { return }
    drafts[project.id + selected] = draft
    project = p
    macStatus = "仅使用 Windows API"
    selected = key
    draft = drafts[p.id + key] ?? ""
    writable = false
    notice = ""
    follow = true
    resetRecovery()
    loading = false
    focus += 1
    moreTurns = fetched[key] ?? ""
    if prefs.folded.remove(p.id) != nil { savePrefs() }
    refresh(true)
    if lostJob != nil {
      reconnect()
      return
    }
    if !key.isEmpty && fetched[key] == nil
      && remotes[p.id]?.contains(where: { $0.id == key }) == true && !busy
    {
      fetchTurns()
    }
  }
  func resetRecovery() {
    recovering = false
    observing = ""
    matchedTurn = ""
    acknowledged = ""
    canConfirm = false
    confirmResume = false
    recoveryText = ""
    retryAt = .distantPast
    retryDelay = 2
    currentLoad = ""
  }
  func openWindow() {
    guard selected.isEmpty, draft.isEmpty, !sending else { return }
    let last = prefs.projects.compactMap { p -> (Project, Job)? in
      let jobs = (threads[p.id] ?? []).compactMap { $0.local }.filter { $0.client == "WinDesk" }
      guard let j = jobs.max(by: { $0.created < $1.created }) else { return nil }
      return (p, j)
    }.max { $0.1.created < $1.1.created }
    if let (p, j) = last, (j.instance != nil && j.busy) || (j.uncertain && !j.thread_id.isEmpty) {
      choose(p, j.key)
    } else {
      ping()
    }
  }
  func tick() {
    refresh()
    if lostJob != nil && !confirmResume && Date() >= retryAt { reconnect() }
  }
  func reconnect() {
    guard let j = lostJob, !recovering, !loading, !sending else { return }
    if observing != j.job_id {
      resetRecovery()
      observing = j.job_id
    }
    let token = UUID().uuidString
    currentLoad = token
    let address = ip
    recovering = true
    recoveryText = "正在接回原对话，核对历史记录…"
    request(project, address, "recover", ["thread": j.thread_id, "id": j.job_id]) { r in
      guard self.currentLoad == token else { return }
      self.recovering = false
      guard self.latest?.job_id == j.job_id, self.ip == address else {
        self.resetRecovery()
        return
      }
      self.lastCheck = Date()
      self.canConfirm = false
      self.retryAt = Date().addingTimeInterval(self.retryDelay)
      self.retryDelay = min(self.retryDelay * 2, 30)
      if let items = r.turns, let result = r.resolution {
        if !self.project.isMac { self.link = "已连接" }
        let ids = Set(items.map { $0.id })
        let prior = self.archive[j.thread_id] ?? []
        self.archive[j.thread_id] = items + prior.filter { !ids.contains($0.id) }
        self.moreTurns = r.cursor ?? ""
        self.fetched[j.thread_id] = self.moreTurns
        self.matchedTurn = r.matched ?? ""
        switch result {
        case "completed", "interrupted", "failed":
          self.notice =
            result == "completed"
            ? "已接回原对话，已同步执行记录。"
            : result == "interrupted" ? "已接回原对话。上一轮已中止，可以继续发送。" : "已接回原对话。上一轮执行失败，请查看记录。"
        case "active":
          self.recoveryText = "原任务仍在执行，正在等待新进度。"
        default:
          self.canConfirm = true
          self.recoveryText =
            result == "inProgress" ? "已连接，上一轮尚无结束记录。将自动核对。" : "已连接，未找到上一轮的确切结果。将自动核对。"
        }
      } else {
        if !self.project.isMac { self.link = "未连接" }
        self.recoveryText = "将自动重连，不重发。 " + (r.error ?? "读取 Windows 历史失败")
      }
      self.refresh(true)
    }
  }
  func acceptUnverified() {
    guard canConfirm, !recovering, let j = lostJob, j.job_id == observing else { return }
    if j.instance != nil {
      recovering = true
      request(project, ip, "release", ["id": j.job_id]) { r in
        guard self.latest?.job_id == j.job_id else { return }
        self.recovering = false
        if let error = r.error { self.notice = error; return }
        self.acknowledged = j.job_id
        self.refresh(true)
      }
      return
    }
    acknowledged = j.job_id
    notice = "已保留原对话。上轮结果未确认，只会发送你新输入的消息。"
    focus += 1
  }
  func newChat() {
    if selected.isEmpty && !draft.isEmpty { draft = "" }
    choose(project)
  }
  func useChoice(_ label: String, among choices: [String]) {
    guard !sending else { return }
    if draft.isEmpty || choices.contains(draft) {
      draft = label
    } else if !draft.hasSuffix("\n" + label) {
      draft += "\n" + label
    }
    focus += 1
  }
  func live(_ question: Question? = nil, answers: [String: String] = [:]) {
    guard !sending, busy, let job = latest, let turn = job.turn_id, job.live_input == true,
      question?.token == prompt?.token
    else { return }
    var fields = ["id": job.job_id, "thread": job.thread_id, "turn": turn]
    let previous = draft
    if let q = question {
      fields["token"] = q.token
      fields["answers"] = String(decoding: try! JSONEncoder().encode(answers), as: UTF8.self)
    } else {
      guard canSteer, canSend else { return }
      fields["text"] = previous
    }
    sending = true
    notice = ""
    follow = true
    request(project, ip, question == nil ? "steer" : "answer", fields) { response in
      self.sending = false
      if response.ok == true {
        if question == nil && self.draft == previous { self.draft = "" }
      } else {
        self.notice = response.error ?? "未确认收到，请先查看会话。"
      }
      self.refresh(true)
      self.focus += 1
    }
  }
  func send() {
    let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
    guard canSend else { return }
    if busy {
      live()
      return
    }
    let p = project
    var thread = selected
    if let j = latest { thread = j.thread_id }
    if !selected.isEmpty && current == nil {
      notice = "未找到当前对话，请打开新对话。"
      return
    }
    if let j = latest, j.uncertain && j.job_id != acknowledged {
      notice = "上次执行结果未知，请先同步历史并核实。确认后可新建对话。"
      return
    }
    let k = project.id + selected
    sending = true
    notice = ""
    follow = true
    request(
      p, ip, "start",
      ["task": text, "mode": writable ? "write" : "read", "thread": thread, "effort": effort,
       "resident": p.supportsResident && resident ? "yes" : "no"]
    ) { r in
      self.sending = false
      if let jid = r.id {
        self.resetRecovery()
        self.drafts[k] = nil
        self.draft = ""
        self.selected = jid
        self.refresh(true)
        self.focus += 1
        if let e = self.current?.local, e.status == "failed" { self.notice = e.stage }
      } else {
        self.notice = r.error ?? "未收到任务编号，请先核对执行情况。"
      }
    }
  }
  func stop() {
    guard let j = latest, j.busy else { return }
    stopID = j.job_id
    request(project, ip, "stop", ["id": j.job_id]) { r in
      if let e = r.error {
        self.notice = e
        self.stopID = ""
      }
    }
  }
  func sync(_ p: Project, more: Bool = false) {
    if syncing { return }
    syncing = true
    notice = ""
    request(p, ip, "history", ["cursor": more ? moreRows[p.id] ?? "" : ""]) { r in
      self.syncing = false
      if let rows = r.rows {
        if !p.isMac { self.link = "已连接" }
        self.remotes[p.id] = (more ? self.remotes[p.id] ?? [] : []) + rows
        self.moreRows[p.id] = r.cursor ?? ""
        self.refresh(true)
        if p == self.project && self.lostJob != nil {
          self.reconnect()
          return
        }
        if rows.isEmpty && !more { self.notice = "这个目录暂时没有可加载的历史。" }
        if p == self.project && !self.selected.isEmpty && !self.busy
          && rows.contains(where: { $0.id == self.selected })
        {
          self.fetchTurns()
        }
      } else {
        self.notice = r.error ?? "历史读取失败"
      }
    }
  }
  func fetchTurns(more: Bool = false) {
    let k = selected
    if k.isEmpty || loading || recovering || (latest?.thread_id.isEmpty ?? false) { return }
    let token = UUID().uuidString
    currentLoad = token
    loading = true
    request(project, ip, "turns", ["thread": k, "cursor": more ? moreTurns : ""]) { r in
      if self.currentLoad != token { return }
      self.loading = false
      if let items = r.turns {
        let old = more ? self.archive[k] ?? [] : []
        let ids = Set(old.map { $0.id })
        self.archive[k] = items.filter { !ids.contains($0.id) } + old
        self.moreTurns = r.cursor ?? ""
        self.fetched[k] = self.moreTurns
        if more { self.follow = false }
        self.refresh(true)
      } else {
        self.notice = r.error ?? "对话读取失败"
      }
    }
  }
  func pickMac() {
    let dialog = NSOpenPanel()
    dialog.canChooseFiles = false
    dialog.canChooseDirectories = true
    dialog.allowsMultipleSelection = false
    dialog.prompt = "添加到 WinDesk"
    dialog.message = "选择 Mac 项目。发送任务时，相关内容会经 Windows 路由发给 API 供应商。"
    guard dialog.runModal() == .OK, let url = dialog.url else { return }
    addMac(url)
  }
  func addMac(_ url: URL) {
    guard !checkingMac && !sending else { return }
    let p = Project.mac(url)
    checkingMac = true
    request(p, ip, "isolation", [:]) { r in
      self.checkingMac = false
      guard r.ok == true else {
        self.notice = r.error ?? "Mac 独立环境启动失败"
        return
      }
      if !self.prefs.projects.contains(where: { $0.id == p.id }) {
        self.prefs.projects.append(p)
        self.savePrefs()
      }
      if !self.sending {
        self.choose(self.prefs.projects.first(where: { $0.id == p.id }) ?? p)
        self.macStatus = "本地隔离已验证"
      }
    }
  }
  func checkMacRoute() {
    guard project.isMac && !checkingMac else { return }
    let p = project
    let address = ip
    checkingMac = true
    notice = ""
    request(p, address, "ping", [:]) { r in
      self.checkingMac = false
      guard self.project == p && self.ip == address else { return }
      self.macStatus = r.ok == true ? "路由检查通过" : "路由未就绪"
      if let error = r.error { self.notice = error }
    }
  }
  func add(_ path: String, _ name: String) {
    if let existing = prefs.projects.first(where: { $0.path.lowercased() == path.lowercased() }) {
      choose(existing)
      modal = ""
      return
    }
    let stable = SHA256.hash(data: Data(path.lowercased().utf8)).prefix(18).map {
      String(format: "%02x", $0)
    }.joined()
    let p = Project(id: stable, name: name.isEmpty ? path : name, path: path)
    prefs.projects.append(p)
    savePrefs()
    choose(p)
    modal = ""
    sync(p)
  }
}
