import UIKit
import WebKit

final class ViewController: UIViewController, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {

    private var webView: WKWebView!
    private let activity = UIActivityIndicatorView(style: .large)
    private let statusLabel = UILabel()
    private let retryButton = UIButton(type: .system)

    private let port = 18423
    private var homeURL: URL { URL(string: "http://127.0.0.1:\(port)/")! }

    private var serverRequested = false
    private var webShown = false
    private var pollTimer: Timer?
    private var pollCount = 0

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = UIColor(red: 1.0, green: 0.973, blue: 0.953, alpha: 1.0)

        let config = WKWebViewConfiguration()
        config.allowsInlineMediaPlayback = true
        config.defaultWebpagePreferences.allowsContentJavaScript = true
        let wrapperScript = WKUserScript(source: "document.documentElement.classList.add('tnm-ios');",
                                         injectionTime: .atDocumentEnd,
                                         forMainFrameOnly: true)
        config.userContentController.addUserScript(wrapperScript)

        webView = WKWebView(frame: view.bounds, configuration: config)
        webView.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.isHidden = true
        webView.backgroundColor = .white
        webView.allowsBackForwardNavigationGestures = true
        webView.scrollView.keyboardDismissMode = .interactive
        webView.scrollView.contentInsetAdjustmentBehavior = .automatic
        view.addSubview(webView)

        activity.translatesAutoresizingMaskIntoConstraints = false
        activity.startAnimating()
        view.addSubview(activity)

        statusLabel.text = "正在启动本地服务…"
        statusLabel.textColor = .darkGray
        statusLabel.font = UIFont.systemFont(ofSize: 15, weight: .medium)
        statusLabel.textAlignment = .center
        statusLabel.numberOfLines = 0
        statusLabel.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(statusLabel)

        retryButton.setTitle("重试", for: .normal)
        retryButton.isHidden = true
        retryButton.addTarget(self, action: #selector(retryTapped), for: .touchUpInside)
        retryButton.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(retryButton)

        NSLayoutConstraint.activate([
            activity.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            activity.centerYAnchor.constraint(equalTo: view.centerYAnchor, constant: -30),
            statusLabel.topAnchor.constraint(equalTo: activity.bottomAnchor, constant: 16),
            statusLabel.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 24),
            statusLabel.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -24),
            retryButton.topAnchor.constraint(equalTo: statusLabel.bottomAnchor, constant: 12),
            retryButton.centerXAnchor.constraint(equalTo: view.centerXAnchor)
        ])

        startServerAndWait()
    }

    deinit {
        pollTimer?.invalidate()
    }

    private func documentsPath() -> String {
        let url = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        return url.path
    }

    @objc private func retryTapped() {
        retryButton.isHidden = true
        activity.startAnimating()
        statusLabel.isHidden = false
        statusLabel.text = "正在启动本地服务…"
        startServerAndWait()
    }

    private func startServerAndWait() {
        if !serverRequested {
            serverRequested = true
            let dir = documentsPath()
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                let rc = tomato_ios_start(dir)
                if rc != 0 {
                    DispatchQueue.main.async {
                        self?.showError("本地服务启动失败（错误码 \(rc)）")
                    }
                }
            }
        }
        pollCount = 0
        pollTimer?.invalidate()
        pollTimer = Timer.scheduledTimer(timeInterval: 0.5,
                                         target: self,
                                         selector: #selector(pollOnce),
                                         userInfo: nil,
                                         repeats: true)
    }

    @objc private func pollOnce() {
        if webShown {
            pollTimer?.invalidate()
            return
        }
        pollCount += 1
        if pollCount > 240 {
            pollTimer?.invalidate()
            showError("等待本地服务启动超时，请重试。")
            return
        }
        var request = URLRequest(url: homeURL)
        request.timeoutInterval = 1.0
        request.cachePolicy = .reloadIgnoringLocalCacheData
        URLSession.shared.dataTask(with: request) { [weak self] _, response, _ in
            guard let self = self else { return }
            if let http = response as? HTTPURLResponse, http.statusCode > 0 {
                DispatchQueue.main.async {
                    self.showWeb()
                }
            }
        }.resume()
    }

    private func showWeb() {
        if webShown { return }
        webShown = true
        pollTimer?.invalidate()
        activity.stopAnimating()
        statusLabel.isHidden = true
        retryButton.isHidden = true
        webView.isHidden = false
        webView.load(URLRequest(url: homeURL))
    }

    private func showError(_ message: String) {
        DispatchQueue.main.async {
            self.activity.stopAnimating()
            self.statusLabel.isHidden = false
            self.statusLabel.text = message
            self.retryButton.isHidden = false
        }
    }

    // MARK: - WKNavigationDelegate

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if let url = navigationAction.request.url, let host = url.host,
           host != "127.0.0.1" && host != "localhost" {
            if navigationAction.navigationType == .linkActivated, UIApplication.shared.canOpenURL(url) {
                UIApplication.shared.open(url, options: [:], completionHandler: nil)
            }
            decisionHandler(.cancel)
            return
        }
        if navigationAction.shouldPerformDownload {
            decisionHandler(.download)
        } else {
            decisionHandler(.allow)
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationResponse: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        if let http = navigationResponse.response as? HTTPURLResponse,
           let cd = http.value(forHTTPHeaderField: "Content-Disposition"),
           cd.lowercased().contains("attachment") {
            decisionHandler(.download)
            return
        }
        if !navigationResponse.canShowMIMEType {
            decisionHandler(.download)
        } else {
            decisionHandler(.allow)
        }
    }

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }

    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        download.delegate = self
    }

    // MARK: - WKDownloadDelegate

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                  suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
        let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        let name = suggestedFilename.isEmpty ? "download" : suggestedFilename
        let dest = docs.appendingPathComponent(name)
        try? FileManager.default.removeItem(at: dest)
        completionHandler(dest)
    }

    func downloadDidFinish(_ download: WKDownload) {
        showToast("下载完成，已保存到「文件」App → 我的 iPhone → Tomato Novel Downloader Mobile")
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        showToast("下载失败：\(error.localizedDescription)")
    }

    private func showToast(_ text: String) {
        DispatchQueue.main.async {
            let alert = UIAlertController(title: nil, message: text, preferredStyle: .alert)
            self.present(alert, animated: true)
            DispatchQueue.main.asyncAfter(deadline: .now() + 2.0) {
                alert.dismiss(animated: true)
            }
        }
    }

    // MARK: - WKUIDelegate

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let alert = UIAlertController(title: "提示", message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "确定", style: .default) { _ in completionHandler() })
        present(alert, animated: true)
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let alert = UIAlertController(title: "请确认", message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "取消", style: .cancel) { _ in completionHandler(false) })
        alert.addAction(UIAlertAction(title: "确定", style: .default) { _ in completionHandler(true) })
        present(alert, animated: true)
    }
}