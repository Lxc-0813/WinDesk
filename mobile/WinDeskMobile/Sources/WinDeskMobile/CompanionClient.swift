import Combine
import Foundation

@MainActor
public final class CompanionClient: ObservableObject {
  @Published public var serverURL: String = "http://127.0.0.1:8787"
  @Published public var token: String = ""
  @Published public var tasks: [MobileTask] = []
  @Published public var errorMessage: String = ""

  public init() {}

  public func pair(code: String, deviceName: String = "iPhone") async {
    guard let url = URL(string: serverURL + "/api/v1/pair") else { return }
    var req = URLRequest(url: url)
    req.httpMethod = "POST"
    req.setValue("application/json", forHTTPHeaderField: "Content-Type")
    req.httpBody = try? JSONSerialization.data(withJSONObject: ["code": code, "device_name": deviceName])
    do {
      let (data, _) = try await URLSession.shared.data(for: req)
      let res = try JSONDecoder().decode(PairResponse.self, from: data)
      self.token = res.token
      self.errorMessage = ""
      await refreshTasks()
    } catch {
      self.errorMessage = error.localizedDescription
    }
  }

  public func refreshTasks() async {
    guard !token.isEmpty, let url = URL(string: serverURL + "/api/v1/tasks") else { return }
    var req = URLRequest(url: url)
    req.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
    do {
      let (data, _) = try await URLSession.shared.data(for: req)
      let res = try JSONDecoder().decode(MobileTaskList.self, from: data)
      self.tasks = res.tasks
    } catch {
      self.errorMessage = error.localizedDescription
    }
  }

  public func stop(taskID: String) async {
    guard !token.isEmpty, let url = URL(string: serverURL + "/api/v1/tasks/\(taskID)/stop") else { return }
    var req = URLRequest(url: url)
    req.httpMethod = "POST"
    req.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
    _ = try? await URLSession.shared.data(for: req)
    await refreshTasks()
  }
}
