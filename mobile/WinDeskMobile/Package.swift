// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "WinDeskMobile",
    platforms: [.iOS(.v17)],
    products: [.library(name: "WinDeskMobile", targets: ["WinDeskMobile"])],
    targets: [.target(name: "WinDeskMobile")]
)
