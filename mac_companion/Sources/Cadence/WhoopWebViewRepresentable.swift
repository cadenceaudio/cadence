import SwiftUI
import WebKit

/// A native WebKit view representable that handles WHOOP 4.0 OAuth2 Authorization Code interception
/// (`https://localhost:8977/callback?code=...` or `http://localhost:8977/callback?code=...`).
struct WhoopWebViewRepresentable: NSViewRepresentable {
    var targetURL: URL
    var onLoadingChanged: (Bool) -> Void
    var onOAuthCodeReceived: ((String) -> Void)? = nil

    func makeNSView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        let webView = WKWebView(frame: .zero, configuration: config)
        webView.navigationDelegate = context.coordinator
        context.coordinator.lastLoadedURL = targetURL
        webView.load(URLRequest(url: targetURL))
        return webView
    }

    func updateNSView(_ nsView: WKWebView, context: Context) {
        if context.coordinator.lastLoadedURL != targetURL {
            context.coordinator.lastLoadedURL = targetURL
            nsView.load(URLRequest(url: targetURL))
        }
    }

    func makeCoordinator() -> Coordinator {
        Coordinator(self)
    }

    class Coordinator: NSObject, WKNavigationDelegate {
        var parent: WhoopWebViewRepresentable
        var lastLoadedURL: URL?

        init(_ parent: WhoopWebViewRepresentable) {
            self.parent = parent
            super.init()
        }

        func webView(
            _ webView: WKWebView,
            decidePolicyFor navigationAction: WKNavigationAction,
            decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
        ) {
            if let url = navigationAction.request.url {
                let host = url.host?.lowercased() ?? ""
                let port = url.port ?? 0
                if (host == "localhost" || host == "127.0.0.1") && (port == 8977 || url.path.hasPrefix("/callback")) {
                    decisionHandler(.cancel)
                    if let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
                       let code = components.queryItems?.first(where: { $0.name == "code" })?.value,
                       !code.isEmpty {
                        DispatchQueue.main.async {
                            self.parent.onOAuthCodeReceived?(code)
                        }
                    }
                    return
                }
            }
            decisionHandler(.allow)
        }

        func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
            parent.onLoadingChanged(true)
        }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            parent.onLoadingChanged(false)
        }

        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
            parent.onLoadingChanged(false)
        }
    }
}
