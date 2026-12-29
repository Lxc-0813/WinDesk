import SwiftUI

public struct WinDeskMobileRootView: View {
  @StateObject private var client = CompanionClient()
  @State private var code = ""

  public init() {}

  public var body: some View {
    NavigationStack {
      if client.token.isEmpty {
        Form {
          Section("连接到 Mac") {
            TextField("服务地址", text: $client.serverURL)
            TextField("6 位配对码", text: $code)
            Button("配对") {
              Task { await client.pair(code: code) }
            }
          }
          if !client.errorMessage.isEmpty {
            Section { Text(client.errorMessage).foregroundStyle(.red) }
          }
        }
        .navigationTitle("WinDesk")
      } else {
        List(client.tasks) { item in
          HStack {
            VStack(alignment: .leading) {
              Text(item.task.isEmpty ? item.job_id : item.task).font(.headline)
              Text("\(item.host_id) · \(item.status) · \(item.stage)").font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            if item.status == "pending" {
              Button("停止", role: .destructive) {
                Task { await client.stop(taskID: item.job_id) }
              }
            }
          }
        }
        .navigationTitle("任务")
        .toolbar {
          Button("刷新") { Task { await client.refreshTasks() } }
        }
      }
    }
  }
}
