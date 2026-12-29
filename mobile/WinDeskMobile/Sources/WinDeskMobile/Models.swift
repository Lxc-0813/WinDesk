import Foundation

public struct MobileTask: Codable, Identifiable {
  public var id: String { job_id }
  public let job_id: String
  public let host_id: String
  public let project_id: String
  public let task: String
  public let status: String
  public let stage: String
}

public struct MobileTaskList: Codable {
  public let tasks: [MobileTask]
}

public struct PairResponse: Codable {
  public let token: String
  public let device_id: String
}
