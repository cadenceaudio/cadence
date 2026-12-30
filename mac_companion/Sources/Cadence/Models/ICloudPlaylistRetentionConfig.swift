import Foundation

public struct ICloudPlaylistRetentionConfig: Equatable {
    public var scope: String = "all"
    public var maxCount: Int = 15
    public var maxAgeDays: Int = 14
    public var playlistCount: Int = 0
    public var fileCount: Int = 0

    public init() {}
}
