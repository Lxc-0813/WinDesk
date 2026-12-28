import AppKit
import Combine
import CryptoKit
import SwiftUI

#if TESTING
  let home = URL(fileURLWithPath: ProcessInfo.processInfo.environment["HOME"]!)
#else
  let home = FileManager.default.homeDirectoryForCurrentUser
#endif
let cacheRoot = home.appendingPathComponent(".local/share/win-worker")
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
  var root: URL { cacheRoot.appendingPathComponent(id == "main" ? "activity" : "windesk/" + id) }
}
struct Prefs: Codable {
  var projects = [initial], ip = "", titles = [String: String](), pinned = Set<String>(),
    folded = Set<String>()
}
struct Event: Decodable, Identifiable {
  var id: Int, kind: String, label: String, text: String, state: String
}
struct Job: Decodable {
  var job_id: String, thread_id: String, task: String, client: String, status: String,
    stage: String, created: Double, updated: Double, model: String, mode: String
  var turn_id: String?, events: [Event]?, sent: Bool?
  var key: String { thread_id.isEmpty ? job_id : thread_id }
  var busy: Bool { status == "pending" && Date().timeIntervalSince1970 - updated < 60 }
}
struct Transcript: Decodable, Identifiable {
  var id: String, created: Double, events: [Event]
}
struct Remote: Decodable, Identifiable { var id: String, title: String, time: Double }
struct Response: Decodable {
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
  @Published var syncing = false
  @Published var loading = false
  @Published var moreTurns = ""
  @Published var moreRows = [String: String]()
  @Published var focus = 0
  @Published var redraw = 0
  @Published var stopID = ""
  @Published var confirmStop = false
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
  var canSend: Bool {
    !inFlight && !loading && !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
  }
  var ip: String {
    if !prefs.ip.isEmpty { return prefs.ip }
    return host.address
  }
  init() {
    if let cfg: Prefs = jsonFile(file), cfg.projects.first == initial { prefs = cfg }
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
    request(project, ip, "ping", [:]) { r in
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
        if let j = cached[k], j.status != "pending" { return j }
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
    let sig =
      project.id + selected
      + all.keys.sorted().flatMap { all[$0] ?? [] }.map {
        $0.job_id + String($0.updated) + String($0.busy)
      }.joined()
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
    let ids = Set(subset.compactMap { $0.turn_id })
    var out = (archive[selected] ?? []).filter { !ids.contains($0.id) }
    for j in subset {
      guard
        let item: Job = jsonFile(project.root.appendingPathComponent("runs/" + j.job_id + ".json"))
      else { continue }
      var ev = (item.events ?? []).filter { $0.kind != "status" }
      if ev.first?.kind != "prompt" {
        ev.insert(Event(id: -1, kind: "prompt", label: "我", text: item.task, state: ""), at: 0)
      }
      if item.status == "pending" && !item.busy {
        ev.append(
          Event(
            id: -2, kind: "error", label: "状态未知", text: "未收到新进度。请核对 Windows 上的执行情况，勿直接重复发送。",
            state: ""))
      }
      out.append(Transcript(id: item.turn_id ?? item.job_id, created: j.created, events: ev))
    }
    turns = out.sorted { $0.created < $1.created }
    redraw += 1
    if let j = latest {
      if j.busy && j.sent == true && !online { link = "已连接" }
      if (j.status == "failed" || j.status == "unknown") && (j.events == nil)
        && j.updated > lastCheck.timeIntervalSince1970 && j.stage.contains("连接")
      {
        link = "未连接"
      }
    }
  }
  func choose(_ p: Project, _ key: String = "") {
    guard !sending else { return }
    drafts[project.id + selected] = draft
    project = p
    selected = key
    draft = drafts[p.id + key] ?? ""
    writable = false
    notice = ""
    follow = true
    currentLoad = ""
    loading = false
    focus += 1
    moreTurns = fetched[key] ?? ""
    if prefs.folded.remove(p.id) != nil { savePrefs() }
    refresh(true)
    if !key.isEmpty && fetched[key] == nil
      && remotes[p.id]?.contains(where: { $0.id == key }) == true && !busy
    {
      fetchTurns()
    }
  }
  func newChat() {
    if selected.isEmpty && !draft.isEmpty { draft = "" }
    choose(project)
  }
  func send() {
    let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
    guard canSend else { return }
    let p = project
    var thread = selected
    if let j = latest { thread = j.thread_id }
    if !selected.isEmpty && current == nil {
      notice = "未找到当前对话，请打开新对话。"
      return
    }
    if latest?.status == "unknown" || (latest?.status == "pending" && !busy) {
      notice = "上次执行结果未知，请先同步历史并核实。确认后可新建对话。"
      return
    }
    let k = project.id + selected
    sending = true
    notice = ""
    follow = true
    request(
      p, ip, "start",
      ["task": text, "mode": writable ? "write" : "read", "thread": thread, "effort": effort]
    ) { r in
      self.sending = false
      if let jid = r.id {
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
        self.link = "已连接"
        self.remotes[p.id] = (more ? self.remotes[p.id] ?? [] : []) + rows
        self.moreRows[p.id] = r.cursor ?? ""
        self.refresh(true)
        if rows.isEmpty && !more { self.notice = "这个目录暂时没有可加载的 Windows 历史。" }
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
    if k.isEmpty || loading || (latest?.thread_id.isEmpty ?? false) { return }
    let token = UUID().uuidString
    currentLoad = token
    loading = true
    request(project, ip, "turns", ["thread": k, "cursor": more ? moreTurns : ""]) { r in
      if self.currentLoad != token { return }
      self.loading = false
      if let items = r.turns {
        let old = more ? self.archive[k] ?? [] : []
        self.archive[k] = items + old
        self.moreTurns = r.cursor ?? ""
        self.fetched[k] = self.moreTurns
        if more { self.follow = false }
        self.refresh(true)
      } else {
        self.notice = r.error ?? "对话读取失败"
      }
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
