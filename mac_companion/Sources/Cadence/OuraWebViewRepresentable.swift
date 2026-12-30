import SwiftUI
import WebKit

/// A native WebKit view representable that handles Oura Cloud OAuth2 Authorization Code interception
/// (`http://localhost:8976/callback?code=...`) as well as Oura Developer App / legacy token pages.
struct OuraWebViewRepresentable: NSViewRepresentable {
    var targetURL: URL
    var onLoadingChanged: (Bool) -> Void
    var onOAuthCodeReceived: ((String) -> Void)? = nil
    var onTokenCaptured: ((String) -> Void)? = nil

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
        var parent: OuraWebViewRepresentable
        var lastLoadedURL: URL?
        private var checkTimer: Timer?
        private var hasCaptured = false

        init(_ parent: OuraWebViewRepresentable) {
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
                if (host == "localhost" || host == "127.0.0.1") && (port == 8976 || url.path.hasPrefix("/callback")) {
                    decisionHandler(.cancel)
                    if let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
                       let code = components.queryItems?.first(where: { $0.name == "code" })?.value,
                       !code.isEmpty {
                        hasCaptured = true
                        checkTimer?.invalidate()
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
            startPolling(webView: webView)
        }

        private func startPolling(webView: WKWebView) {
            checkTimer?.invalidate()
            checkTimer = Timer.scheduledTimer(withTimeInterval: 1.5, repeats: true) { [weak self, weak webView] _ in
                guard let self = self, let webView = webView, !self.hasCaptured else { return }

                // Check DOM for legacy token display inputs if user visits legacy PAT page
                let jsScript = """
                (function() {
                    try {
                        if (!window.location.pathname.includes('personal-access-tokens')) return null;
                        let inputs = document.querySelectorAll('input, code, pre, span');
                        for (let el of inputs) {
                            let text = (el.value || el.innerText || '').trim();
                            if (text.length >= 28 && text.length <= 80 && /^[A-Za-z0-9_-]+$/.test(text)) {
                                if (!text.includes(' ') && !text.includes('/') && !text.includes(':')) {
                                    return text;
                                }
                            }
                        }
                    } catch(e) {}
                    return null;
                })();
                """

                webView.evaluateJavaScript(jsScript) { [weak self] (result, _) in
                    guard let self = self, !self.hasCaptured else { return }
                    if let token = result as? String, token.count >= 28 {
                        if !token.lowercased().contains("token") && !token.lowercased().contains("login") {
                            self.hasCaptured = true
                            self.checkTimer?.invalidate()
                            self.checkTimer = nil
                            DispatchQueue.main.async {
                                self.parent.onTokenCaptured?(token)
                            }
                        }
                    }
                }
            }
        }

        deinit {
            checkTimer?.invalidate()
        }
    }
}
