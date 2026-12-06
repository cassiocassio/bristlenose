import Foundation

/// Adds the server's one-time report-entry credential to a top-level load.
///
/// The server exchanges it for an HttpOnly cookie, then redirects to this URL
/// without the credential.  Keep this URL construction here so every report
/// WebView takes the same path through that exchange.
enum ReportEntryURL {
    static func make(_ url: URL, token: String?) -> URL {
        guard let token,
              token.range(of: "^[A-Za-z0-9_-]+$", options: .regularExpression) != nil,
              var components = URLComponents(url: url, resolvingAgainstBaseURL: false) else {
            return url
        }
        var items = components.queryItems ?? []
        items.append(URLQueryItem(name: "t", value: token))
        components.queryItems = items
        return components.url ?? url
    }
}
