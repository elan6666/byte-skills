import AppKit
import WebKit

struct Ready: Decodable {
    let number: Int, secret: String, project: String, config: String
}

@main
@MainActor
final class Byte: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKNavigationDelegate, WKUIDelegate {
    var window: NSWindow!
    var view: WKWebView!
    var child: Process?
    var pipe: Pipe?
    var port = 0
    var folder = ""
    var config = ""
    var fallbackTried = false
    let bundle = Bundle.main
    let lastProjectKey = "lastProject"

    static func main() {
        let app = NSApplication.shared
        let delegate = Byte()
        app.setActivationPolicy(.regular)
        app.delegate = delegate
        withExtendedLifetime(delegate) { app.run() }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let bar = NSMenu()
        let appMenu = NSMenu(title: "Byte")
        let fileMenu = NSMenu(title: "文件")
        let editMenu = NSMenu(title: "编辑")
        let viewMenu = NSMenu(title: "显示")
        for m in [appMenu, fileMenu, editMenu, viewMenu] {
            let item = NSMenuItem()
            item.submenu = m
            bar.addItem(item)
        }

        appMenu.addItem(withTitle: "关于 Byte", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(withTitle: "隐藏 Byte", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "退出 Byte", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")

        fileMenu.addItem(withTitle: "打开项目…", action: #selector(openProject), keyEquivalent: "o").target = self
        fileMenu.addItem(withTitle: "显示 MCP 配置", action: #selector(showConfig), keyEquivalent: "").target = self
        fileMenu.addItem(NSMenuItem.separator())
        fileMenu.addItem(withTitle: "关闭窗口", action: #selector(closeWindow), keyEquivalent: "w").target = self

        for (label, key, action) in [
            ("撤销", "z", "undo:"),
            ("剪切", "x", "cut:"),
            ("复制", "c", "copy:"),
            ("粘贴", "v", "paste:"),
            ("全选", "a", "selectAll:"),
        ] {
            editMenu.addItem(withTitle: label, action: Selector(action), keyEquivalent: key)
        }

        let overviewItem = fileMenuItem("概览", "1", #selector(showOverview))
        viewMenu.addItem(overviewItem)
        let roomsItem = fileMenuItem("研讨", "2", #selector(showRooms))
        viewMenu.addItem(roomsItem)
        let todosItem = fileMenuItem("待办", "3", #selector(showTodos))
        viewMenu.addItem(todosItem)

        NSApp.mainMenu = bar

        window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 1200, height: 800),
            styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
            backing: .buffered,
            defer: false
        )
        window.title = "Byte"
        window.titleVisibility = .hidden
        window.titlebarAppearsTransparent = true
        window.backgroundColor = .windowBackgroundColor
        window.minSize = NSSize(width: 900, height: 600)
        window.isReleasedWhenClosed = false
        window.center()
        window.setFrameAutosaveName("ByteMain")

        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .nonPersistent()
        cfg.userContentController.add(self, name: "byte")
        view = WKWebView(frame: window.contentView!.bounds, configuration: cfg)
        view.autoresizingMask = [.width, .height]
        view.setValue(false, forKey: "drawsBackground")
        view.navigationDelegate = self
        view.uiDelegate = self
        window.contentView = view
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)

        if let saved = UserDefaults.standard.string(forKey: lastProjectKey),
           !saved.isEmpty,
           saved != "/",
           saved != NSHomeDirectory(),
           FileManager.default.fileExists(atPath: saved) {
            fallbackTried = false
            start(saved)
        } else {
            fallbackTried = true
            start("")
        }
    }

    func fileMenuItem(_ title: String, _ key: String, _ action: Selector) -> NSMenuItem {
        let item = NSMenuItem(title: title, action: action, keyEquivalent: key)
        item.target = self
        return item
    }

    func stop() {
        pipe?.fileHandleForWriting.closeFile()
        pipe = nil
        if let proc = child, proc.isRunning { proc.terminate() }
        child = nil
    }

    func applicationWillTerminate(_ n: Notification) { stop() }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    @objc func closeWindow() { window.close() }
    @objc func showOverview() { view.evaluateJavaScript("window.byte?.tab('overview')") }
    @objc func showRooms() { view.evaluateJavaScript("window.byte?.tab('rooms')") }
    @objc func showTodos() { view.evaluateJavaScript("window.byte?.tab('todos')") }

    @objc func showConfig() {
        if config.isEmpty {
            notice("请先打开一个项目，再查看本机 MCP 配置目录。")
            return
        }
        NSWorkspace.shared.open(URL(fileURLWithPath: config))
    }

    @objc func openProject() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.prompt = "打开项目"
        if panel.runModal() == .OK, let root = panel.url?.resolvingSymlinksInPath().path {
            if root == "/" || root == NSHomeDirectory() {
                notice("请选择一个具体项目目录")
                return
            }
            UserDefaults.standard.set(root, forKey: lastProjectKey)
            fallbackTried = false
            start(root)
        }
    }

    func notice(_ text: String) {
        let a = NSAlert()
        a.messageText = text
        a.runModal()
    }

    func start(_ root: String) {
        stop()
        port = 0
        config = ""
        folder = root
        window.title = folder.isEmpty ? "Byte" : "Byte · " + (root as NSString).lastPathComponent

        let proc = Process(), out = Pipe(), lifetime = Pipe()
        proc.executableURL = bundle.executableURL!.deletingLastPathComponent().appendingPathComponent("node")
        var args = [bundle.resourceURL!.appendingPathComponent("apps/byte-desktop/host.mjs").path]
        if !root.isEmpty { args.append(root) }
        proc.arguments = args
        var env = ProcessInfo.processInfo.environment
        for k in ["NODE_OPTIONS", "NODE_PATH", "NODE_INSPECT_RESUME_ON_START"] {
            env.removeValue(forKey: k)
        }
        proc.environment = env
        proc.currentDirectoryURL = bundle.resourceURL!
        proc.standardInput = lifetime
        proc.standardOutput = out
        pipe = lifetime
        child = proc

        proc.terminationHandler = { [weak self] task in
            DispatchQueue.main.async {
                guard let self, self.child === task else { return }
                self.child = nil
                if !self.folder.isEmpty && !self.fallbackTried {
                    self.fallbackTried = true
                    self.notice("未能打开该项目，请检查目录权限、配置文件或端口占用。")
                    self.start("")
                } else {
                    self.notice("本地服务已退出，请重新打开 Byte。")
                }
            }
        }

        do {
            try proc.run()
        } catch {
            notice("未能启动内置运行环境。")
            return
        }

        let file = out.fileHandleForReading
        DispatchQueue.global().async {
            var bytes = Data()
            while bytes.count < 32768 {
                let more = file.availableData
                if more.isEmpty { return }
                bytes.append(more)
                if bytes.contains(10) { break }
            }
            guard let r = try? JSONDecoder().decode(Ready.self, from: bytes) else { return }
            DispatchQueue.main.async { [weak self] in
                guard let self, self.child === proc else { return }
                self.port = r.number
                self.config = r.config
                let cookie = HTTPCookie(properties: [
                    .name: "byteDesktop",
                    .value: r.secret,
                    .path: "/",
                    .domain: "127.0.0.1",
                    HTTPCookiePropertyKey("HttpOnly"): "TRUE",
                ])!
                let base = "http://127.0.0.1:\(r.number)/"
                self.view.configuration.websiteDataStore.httpCookieStore.setCookie(cookie) {
                    guard self.child === proc else { return }
                    self.view.load(URLRequest(url: URL(string: base)!))
                }
            }
        }
    }

    func known(_ url: URL?) -> Bool {
        guard let u = url else { return false }
        return port > 0 && u.scheme == "http" && u.host == "127.0.0.1" && u.port == port
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard known(action.request.url) else {
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let a = NSAlert()
        a.messageText = message
        a.addButton(withTitle: "确认")
        a.addButton(withTitle: "取消")
        completionHandler(a.runModal() == .alertFirstButtonReturn)
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame,
              known(message.frameInfo.request.url),
              let action = message.body as? String else { return }
        switch action {
        case "project":
            openProject()
        case "config":
            showConfig()
        default:
            break
        }
    }
}
