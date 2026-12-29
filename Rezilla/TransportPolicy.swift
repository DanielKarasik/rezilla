import Foundation

enum RezillaTransportPolicy {
    static func acceptsHostedEndpoint(_ url: URL) -> Bool {
        url.scheme?.lowercased() == "https" &&
        url.host?.lowercased() == "rezilla-api.onrender.com" &&
        (url.port == nil || url.port == 443)
    }

    static func shouldFollowRedirect(from: URL?, to: URL?) -> Bool { false }

    static func scanError(status: Int, betaKeyUIAvailable: Bool) -> String {
        switch status {
        case 401:
            return betaKeyUIAvailable
                ? "Beta access key is missing or invalid. Check Settings."
                : "Rezilla access is unavailable. Try again later."
        case 429: return "Beta scan limit reached. Try again later."
        case 502, 503, 504: return "Rezilla is waking up or eBay is unavailable. Wait a moment and retry."
        default: return "Rezilla scan failed (HTTP \(status)). Try again."
        }
    }
}
