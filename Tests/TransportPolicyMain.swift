import Foundation
import Security

@main
struct TransportPolicyChecks {
    static func require(_ value: Bool, _ message: String) {
        guard value else { fatalError(message) }
    }

    static func main() {
        require(RezillaTransportPolicy.acceptsHostedEndpoint(URL(string: "https://rezilla-api.onrender.com")!), "default HTTPS port must be allowed")
        require(RezillaTransportPolicy.acceptsHostedEndpoint(URL(string: "https://rezilla-api.onrender.com:443")!), "explicit HTTPS port 443 must be allowed")
        for blocked in [
            "http://rezilla-api.onrender.com",
            "https://rezilla-api.onrender.com:444",
            "https://other.example",
            "https://rezilla-api.onrender.com.evil.example"
        ] {
            require(!RezillaTransportPolicy.acceptsHostedEndpoint(URL(string: blocked)!), "unapproved endpoint accepted: \(blocked)")
        }
        require(!RezillaTransportPolicy.shouldFollowRedirect(from: URL(string: "https://rezilla-api.onrender.com"), to: URL(string: "https://other.example")), "redirect must be refused")
        require(RezillaTransportPolicy.scanError(status: 401, betaKeyUIAvailable: true).contains("Check Settings"), "beta 401 should point to beta settings")
        require(!RezillaTransportPolicy.scanError(status: 401, betaKeyUIAvailable: false).contains("Settings"), "public 401 must not point to hidden settings")
        require(RezillaTransportPolicy.scanError(status: 429, betaKeyUIAvailable: true).contains("limit"), "429 should explain the scan limit")
        require(RezillaTransportPolicy.scanError(status: 503, betaKeyUIAvailable: true).contains("waking up"), "503 should explain hosted wake-up")

        let service = "Rezilla.TransportPolicyTests.\(UUID().uuidString)"
        let account = "keychain-lifecycle"
        require(RezillaAccessKey.load(service: service, account: account).isEmpty, "isolated Keychain test item must start empty")
        require(RezillaAccessKey.save("first-key", service: service, account: account) == errSecSuccess, "Keychain initial save failed")
        require(RezillaAccessKey.load(service: service, account: account) == "first-key", "Keychain load failed")
        require(RezillaAccessKey.save("replacement-key", service: service, account: account) == errSecSuccess, "Keychain replacement failed")
        require(RezillaAccessKey.load(service: service, account: account) == "replacement-key", "replacement value was not stored")
        require(RezillaAccessKey.save("", service: service, account: account) == errSecSuccess, "Keychain removal failed")
        require(RezillaAccessKey.load(service: service, account: account).isEmpty, "removed Keychain item still exists")
        print("Transport policy and Keychain lifecycle checks passed")
    }
}
