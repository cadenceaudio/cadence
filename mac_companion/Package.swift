// swift-tools-version:5.7
import PackageDescription

let package = Package(
    name: "Cadence",
    platforms: [
        .macOS(.v13)
    ],
    products: [
        .executable(name: "Cadence", targets: ["Cadence"])
    ],
    targets: [
        .executableTarget(
            name: "Cadence",
            path: "Sources/Cadence"
        )
    ]
)
