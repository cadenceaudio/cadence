import Foundation

extension PlaylistStagingService {
    /// Includes or excludes sonic bridge tracks in the staged playlist (the candidate in `slot`, or the active one).
    public func setStagedBridges(include: Bool, slot: String? = nil, completion: (() -> Void)? = nil) {
        var args = ["cli_actions.py", "--set-staged-bridges", include ? "on" : "off"]
        if let s = slot { args.append(contentsOf: ["--slot", s]) }
        logSlots("bridges \(include ? "on" : "off") slot=\(slot ?? "active")", pendingPlaylist)
        runStagedMutation(args) { [weak self] in
            self?.fetchPendingPlaylist()
            completion?()
        }
    }
}
