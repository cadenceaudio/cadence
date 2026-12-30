import Foundation
import Security

/// Stores the remote Mac Companion bearer token strictly in macOS Keychain (never UserDefaults/files).
public enum CompanionKeychainStore {
    private static let service = "com.cadence.companion.token"
    private static let account = "remote_host_bearer"
    private static let lock = NSLock()
    private static var cachedToken: String?
    private static var hasLoadedCache = false

    public static func loadToken() -> String? {
        lock.lock()
        if hasLoadedCache {
            let tok = cachedToken
            lock.unlock()
            return tok
        }
        lock.unlock()

        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne,
        ]
        var result: AnyObject?
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        let token: String?
        if status == errSecSuccess, let data = result as? Data,
           let str = String(data: data, encoding: .utf8), !str.isEmpty {
            token = str
        } else {
            token = nil
        }

        lock.lock()
        cachedToken = token
        hasLoadedCache = true
        lock.unlock()
        return token
    }

    @discardableResult
    public static func saveToken(_ token: String) -> Bool {
        let data = Data(token.utf8)
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
        let attributes: [String: Any] = [
            kSecValueData as String: data,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlock,
        ]

        var status = SecItemUpdate(query as CFDictionary, attributes as CFDictionary)
        if status == errSecItemNotFound {
            var addQuery = query
            addQuery[kSecValueData as String] = data
            addQuery[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlock
            status = SecItemAdd(addQuery as CFDictionary, nil)
        }

        lock.lock()
        cachedToken = (status == errSecSuccess) ? token : nil
        hasLoadedCache = true
        lock.unlock()
        return status == errSecSuccess
    }

    public static func deleteToken() {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
        SecItemDelete(query as CFDictionary)
        lock.lock()
        cachedToken = nil
        hasLoadedCache = true
        lock.unlock()
    }
}
