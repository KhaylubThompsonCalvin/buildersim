// Server address + device credential, stored in the Keychain only.
// The bsd_ secret is never hardcoded, logged, or written to defaults.
import Foundation
import Security

struct CredentialStore {
    private static let service = "ai.manors.buildersim-capture"

    static func save(_ value: String, key: String) {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: key,
        ]
        SecItemDelete(query as CFDictionary)
        var attributes = query
        attributes[kSecValueData as String] = Data(value.utf8)
        SecItemAdd(attributes as CFDictionary, nil)
    }

    static func load(key: String) -> String? {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: key,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne,
        ]
        var out: AnyObject?
        guard SecItemCopyMatching(query as CFDictionary, &out) == errSecSuccess,
              let data = out as? Data else { return nil }
        return String(data: data, encoding: .utf8)
    }

    static var baseURL: URL? {
        load(key: "base_url").flatMap(URL.init(string:))
    }
    static var credential: String? { load(key: "device_credential") }

    static func client() -> APIClient? {
        guard let url = baseURL, let token = credential,
              token.hasPrefix("bsd_") else { return nil }
        return APIClient(baseURL: url, credential: token)
    }
}
