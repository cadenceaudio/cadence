import Foundation

/// One-time migration of UserDefaults from the legacy `com.antigravity.cadence`
/// bundle identifier to the current bundle identifier (`com.evilkittens.cadence`).
public enum BundleIdentifierMigration {
    private static let legacyBundleId = "com.antigravity.cadence"
    private static let sentinelKey = "CadenceMigratedFromAntigravityBundleId"
    private static let systemPrefixes = ["NS", "Apple", "WebKit", "AK", "com.apple."]

    public static func migrateLegacyDefaultsIfNeeded() {
        let standard = UserDefaults.standard
        guard !standard.bool(forKey: sentinelKey) else { return }
        if Bundle.main.bundleIdentifier == legacyBundleId { return }

        if let legacyDomain = standard.persistentDomain(forName: legacyBundleId), !legacyDomain.isEmpty {
            for (key, value) in legacyDomain {
                if systemPrefixes.contains(where: { key.hasPrefix($0) }) { continue }
                if standard.object(forKey: key) == nil {
                    standard.set(value, forKey: key)
                }
            }
        }
        standard.set(true, forKey: sentinelKey)
        standard.synchronize()
    }
}
