import UIKit
import WebKit

final class ViewController: UIViewController, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate, WKScriptMessageHandler {

    private var webView: WKWebView!
    private var downloadScriptHandler: WeakScriptMessageHandler?
    private var deleteScriptHandler: WeakScriptMessageHandler?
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
        let wrapperScript = WKUserScript(source: """
            (function () {
              function mark() { try { document.documentElement.classList.add('tnm-ios'); } catch (e) {} }
              mark();
              document.addEventListener('DOMContentLoaded', mark);
            })();
            """,
                                         injectionTime: .atDocumentStart,
                                         forMainFrameOnly: true)
        config.userContentController.addUserScript(wrapperScript)
        config.userContentController.addUserScript(WKUserScript(
            source: ViewController.downloadBridgeScript,
            injectionTime: .atDocumentEnd,
            forMainFrameOnly: true))
        let downloadHandler = WeakScriptMessageHandler(self)
        downloadScriptHandler = downloadHandler
        config.userContentController.add(downloadHandler, name: "tnmDownload")
        let deleteHandler = WeakScriptMessageHandler(self)
        deleteScriptHandler = deleteHandler
        config.userContentController.add(deleteHandler, name: "tnmDelete")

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
        webView?.configuration.userContentController.removeScriptMessageHandler(forName: "tnmDownload")
        webView?.configuration.userContentController.removeScriptMessageHandler(forName: "tnmDelete")
    }

    private static let downloadBridgeScript = """
    (function () {
      if (window.__tnmDownloadBridgeInstalled) return;
      window.__tnmDownloadBridgeInstalled = true;
      document.addEventListener('click', function (e) {
        var target = e.target;
        var link = target && target.closest ? target.closest('a[href]') : null;
        if (!link) return;
        var url;
        try {
          url = new URL(link.getAttribute('href') || '', window.location.href);
        } catch (err) {
          return;
        }
        var sameHost = (url.hostname === '127.0.0.1' || url.hostname === 'localhost' || url.host === window.location.host);
        var isDownload = url.pathname.indexOf('/download/') !== -1 || url.pathname.indexOf('/download-zip/') !== -1;
        if (!sameHost || !isDownload) return;
        e.preventDefault();
        e.stopPropagation();
        try {
          window.webkit.messageHandlers.tnmDownload.postMessage({ url: url.href });
        } catch (err) {}
      }, true);
    })();
    """

    func userContentController(_ userContentController: WKUserContentController,
                               didReceive message: WKScriptMessage) {
        if message.name == "tnmDelete" {
            handleDeleteMessage(message.body)
            return
        }
        guard message.name == "tnmDownload",
              let body = message.body as? [String: Any],
              let raw = body["url"] as? String,
              let url = URL(string: raw),
              let host = url.host,
              host == "127.0.0.1" || host == "localhost" else {
            return
        }
        startNativeDownload(url: url)
    }

    // MARK: - Native library deletion

    private func handleDeleteMessage(_ body: Any) {
        guard let dict = body as? [String: Any],
              let id = dict["id"] as? String,
              let root = dict["root"] as? String,
              let rel = dict["rel"] as? String else {
            return
        }
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let result = ViewController.performSandboxDelete(root: root, rel: rel)
            DispatchQueue.main.async {
                guard let self = self, let webView = self.webView else { return }
                let idJson = ViewController.jsonString(id)
                let messageJson = ViewController.jsonString(result.message)
                let okText = result.ok ? "true" : "false"
                let js = "window.__tnmNativeDeleteResult && window.__tnmNativeDeleteResult(\(idJson), \(okText), \(messageJson));"
                webView.evaluateJavaScript(js, completionHandler: nil)
            }
        }
    }

    private static func performSandboxDelete(root: String, rel: String) -> (ok: Bool, message: String) {
        let fm = FileManager.default
        let trimmedRel = rel.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmedRel.isEmpty {
            return (false, "路径为空")
        }
        let home = URL(fileURLWithPath: NSHomeDirectory(), isDirectory: true).standardizedFileURL
        let rootURL = URL(fileURLWithPath: root, isDirectory: true).standardizedFileURL
        let rootPath = rootURL.path
        if rootPath != home.path && !rootPath.hasPrefix(home.path + "/") {
            return (false, "拒绝删除应用目录之外的文件")
        }
        let target = rootURL.appendingPathComponent(trimmedRel).standardizedFileURL
        let targetPath = target.path
        let prefix = rootPath.hasSuffix("/") ? rootPath : rootPath + "/"
        if targetPath == rootPath || !targetPath.hasPrefix(prefix) {
            return (false, "路径无效")
        }
        if !fm.fileExists(atPath: targetPath) {
            return (false, "文件不存在或已被删除")
        }
        do {
            try fm.removeItem(at: target)
            return (true, "")
        } catch {
            return (false, error.localizedDescription)
        }
    }

    private static func jsonString(_ value: String) -> String {
        if let data = try? JSONSerialization.data(withJSONObject: [value], options: []),
           let arrayText = String(data: data, encoding: .utf8),
           arrayText.count >= 2 {
            return String(arrayText.dropFirst().dropLast())
        }
        return "\"\""
    }

    private func startNativeDownload(url: URL) {
        if url.path.hasPrefix("/download/") {
            let rel = String(url.path.dropFirst("/download/".count))
            let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
            let fileURL = docs.appendingPathComponent(rel).standardizedFileURL
            let docsPrefix = docs.standardizedFileURL.path.hasSuffix("/")
                ? docs.standardizedFileURL.path
                : docs.standardizedFileURL.path + "/"
            if fileURL.path.hasPrefix(docsPrefix),
               FileManager.default.fileExists(atPath: fileURL.path) {
                presentExportSheet(for: fileURL, displayPath: rel)
                return
            }
        }
        var request = URLRequest(url: url)
        request.timeoutInterval = 600
        request.cachePolicy = .reloadIgnoringLocalCacheData

        URLSession.shared.downloadTask(with: request) { [weak self] tempURL, response, error in
            guard let self = self else { return }
            if let error = error {
                self.showToast("下载失败：\(error.localizedDescription)")
                return
            }
            guard let http = response as? HTTPURLResponse,
                  (200...299).contains(http.statusCode),
                  let tempURL = tempURL else {
                let code = (response as? HTTPURLResponse)?.statusCode ?? -1
                self.showToast("下载失败：服务器返回异常（\(code)）")
                return
            }
            let name = self.resolvedDownloadFilename(response: response, url: url)
            let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
            let dest = self.destinationReplacingExisting(in: docs, filename: name)
            do {
                try FileManager.default.moveItem(at: tempURL, to: dest)
                self.showToast("下载完成，已保存到「文件」App → 我的 iPhone → 番茄小说下载器")
            } catch {
                self.showToast("保存文件失败：\(error.localizedDescription)")
            }
        }.resume()
    }

    private func resolvedDownloadFilename(response: URLResponse?, url: URL) -> String {
        var name = ""
        if let http = response as? HTTPURLResponse,
           let cd = http.value(forHTTPHeaderField: "Content-Disposition") {
            let source = cd as NSString
            let starPattern = "filename\\*\\s*=\\s*UTF-8''([^;]+)"
            if let regex = try? NSRegularExpression(pattern: starPattern, options: [.caseInsensitive]),
               let match = regex.firstMatch(in: cd, range: NSRange(location: 0, length: source.length)),
               match.numberOfRanges > 1 {
                let raw = source.substring(with: match.range(at: 1))
                name = raw.removingPercentEncoding ?? raw
            }
            if name.isEmpty,
               let regex = try? NSRegularExpression(pattern: "filename\\s*=\\s*\"?([^\";]+)\"?", options: [.caseInsensitive]),
               let match = regex.firstMatch(in: cd, range: NSRange(location: 0, length: source.length)),
               match.numberOfRanges > 1 {
                let raw = source.substring(with: match.range(at: 1))
                name = raw.removingPercentEncoding ?? raw
            }
        }
        if name.isEmpty {
            name = url.lastPathComponent.removingPercentEncoding ?? url.lastPathComponent
        }
        if name.isEmpty ||
            ["/", "download", "download-zip"].contains(name.lowercased()) {
            name = "download"
        }
        // Strip path separators and control characters so the file always lands
        // directly inside the app's Documents directory.
        name = name
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "\\", with: "_")
            .replacingOccurrences(of: ":", with: "_")
            .trimmingCharacters(in: .whitespacesAndNewlines)
        if name.isEmpty || name == "." || name == ".." {
            name = "download"
        }
        if name.lowercased() == "download" && url.path.contains("/download-zip/") {
            name = "download.zip"
        }
        if url.path.contains("/download-zip/") && (name as NSString).pathExtension.isEmpty {
            name += ".zip"
        }
        return name
    }

    private func presentExportSheet(for fileURL: URL, displayPath: String) {
        DispatchQueue.main.async { [weak self] in
            guard let self = self else { return }
            if let presented = self.presentedViewController {
                presented.dismiss(animated: false) { [weak self] in
                    self?.showExportAlert(for: fileURL, displayPath: displayPath)
                }
            } else {
                self.showExportAlert(for: fileURL, displayPath: displayPath)
            }
        }
    }

    private func showExportAlert(for fileURL: URL, displayPath: String) {
        let alert = UIAlertController(
            title: "文件已保存",
            message: "该文件已在「文件」App → 我的 iPhone → 番茄小说下载器 → \(displayPath)\n无需重复下载。",
            preferredStyle: .alert
        )
        alert.addAction(UIAlertAction(title: "知道了", style: .cancel))
        alert.addAction(UIAlertAction(title: "分享/导出", style: .default) { [weak self] _ in
            guard let self = self else { return }
            let sheet = UIActivityViewController(activityItems: [fileURL], applicationActivities: nil)
            if let popover = sheet.popoverPresentationController {
                popover.sourceView = self.view
                popover.sourceRect = CGRect(x: self.view.bounds.midX, y: self.view.bounds.maxY, width: 1, height: 1)
            }
            self.present(sheet, animated: true)
        })
        self.present(alert, animated: true)
    }

    private func destinationReplacingExisting(in directory: URL, filename: String) -> URL {
        let dest = directory.appendingPathComponent(filename)
        if FileManager.default.fileExists(atPath: dest.path) {
            try? FileManager.default.removeItem(at: dest)
        }
        return dest
    }

    private func uniqueDestination(in directory: URL, filename: String) -> URL {
        let fm = FileManager.default
        var candidate = directory.appendingPathComponent(filename)
        if !fm.fileExists(atPath: candidate.path) {
            return candidate
        }
        let ns = filename as NSString
        let ext = ns.pathExtension
        let base = ns.deletingPathExtension
        var index = 1
        while true {
            let nextName = ext.isEmpty ? "\(base) (\(index))" : "\(base) (\(index)).\(ext)"
            candidate = directory.appendingPathComponent(nextName)
            if !fm.fileExists(atPath: candidate.path) {
                return candidate
            }
            index += 1
        }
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
        var name = suggestedFilename.trimmingCharacters(in: .whitespacesAndNewlines)
        name = name
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "\\", with: "_")
            .replacingOccurrences(of: ":", with: "_")
        if name.isEmpty || name == "." || name == ".." {
            name = "download"
        }
        let dest = uniqueDestination(in: docs, filename: name)
        completionHandler(dest)
    }

    func downloadDidFinish(_ download: WKDownload) {
        showToast("下载完成，已保存到「文件」App → 我的 iPhone → 番茄小说下载器")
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

private final class WeakScriptMessageHandler: NSObject, WKScriptMessageHandler {
    weak var delegate: WKScriptMessageHandler?

    init(_ delegate: WKScriptMessageHandler) {
        self.delegate = delegate
    }

    func userContentController(_ userContentController: WKUserContentController,
                               didReceive message: WKScriptMessage) {
        delegate?.userContentController(userContentController, didReceive: message)
    }
}
