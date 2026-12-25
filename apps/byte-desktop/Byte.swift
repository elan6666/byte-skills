import AppKit
import WebKit

struct Ready: Decodable {
    let number: Int, secret: String, project: String, key: String, config: String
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
    var compute = ""
    var config = ""
    let bundle = Bundle.main
    static func main() {
        let app = NSApplication.shared
        let delegate = Byte()
        app.setActivationPolicy(.regular)
        app.delegate = delegate
        withExtendedLifetime(delegate) { app.run() }
    }
    func applicationDidFinishLaunching(_ notification: Notification) {
        let bar = NSMenu()
        let app = NSMenu(title:"Byte")
        let file = NSMenu(title:"项目")
        let edit = NSMenu(title:"编辑")
        for m in [app,file,edit] { let item = NSMenuItem(); item.submenu = m; bar.addItem(item) }
        app.addItem(withTitle:"关于 Byte", action:#selector(NSApplication.orderFrontStandardAboutPanel(_:)),keyEquivalent:"")
        app.addItem(withTitle:"隐藏 Byte",action:#selector(NSApplication.hide(_:)),keyEquivalent:"h")
        app.addItem(withTitle:"退出 Byte",action:#selector(NSApplication.terminate(_:)),keyEquivalent:"q")
        for (label,key,action) in [("打开项目…","o",#selector(openProject)),("工作流","k",#selector(library)),("示例工作台","0",#selector(demo)),("加载算力配置…","",#selector(loadCompute)),("关闭窗口","w",#selector(closeWindow))] {
            file.addItem(withTitle:label,action:action,keyEquivalent:key).target = self
        }
        for (label,key,action) in [("撤销","z","undo:"),("剪切","x","cut:"),("复制","c","copy:"),("粘贴","v","paste:"),("全选","a","selectAll:")] {
            edit.addItem(withTitle:label,action:Selector(action),keyEquivalent:key)
        }
        NSApp.mainMenu = bar
        window = NSWindow(contentRect:NSRect(x:0,y:0,width:1300,height:820),styleMask:[.titled,.closable,.miniaturizable,.resizable],backing:.buffered,defer:false)
        window.title = "Byte"
        window.minSize = NSSize(width:940,height:600)
        window.isReleasedWhenClosed = false
        window.center()
        window.setFrameAutosaveName("ByteMain")
        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .nonPersistent()
        cfg.userContentController.add(self,name:"byte")
        view = WKWebView(frame:window.contentView!.bounds,configuration:cfg)
        view.navigationDelegate = self
        view.uiDelegate = self
        window.contentView = view
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        demo()
    }
    func stop() {
        pipe?.fileHandleForWriting.closeFile()
        pipe = nil
        if let proc=child, proc.isRunning { proc.terminate() }
        child = nil
    }
    func applicationWillTerminate(_ n:Notification) { stop() }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool { true }
    @objc func closeWindow(){window.close()}
    @objc func demo(){ compute=""; start("",rooms:false) }
    @objc func library(){view.evaluateJavaScript("document.querySelector('#byte-library')?.click()")}
    @objc func openProject(){
        let panel=NSOpenPanel()
        panel.canChooseDirectories=true
        panel.canChooseFiles=false
        panel.prompt="打开项目"
        if panel.runModal() == .OK, let root=panel.url?.resolvingSymlinksInPath().path {
            if root == "/" || root == NSHomeDirectory() { notice("请选择一个具体项目目录");return }
            compute=""
            start(root,rooms:false)
        }
    }
    @objc func loadCompute(){
        if folder.isEmpty {notice("请先打开项目，再选择此项目的私有算力配置。");return}
        let panel=NSOpenPanel()
        panel.prompt="加载只读监测配置"
        if panel.runModal() == .OK, let path=panel.url?.path {
            compute=path
            start(folder,rooms:!config.isEmpty)
        }
    }
    func notice(_ text:String){
        let a=NSAlert();a.messageText=text;a.runModal()
    }
    func start(_ root:String,rooms:Bool) {
        stop()
        port=0
        config=""
        folder=root
        window.title = folder.isEmpty ? "Byte  ·  示例空间" : "Byte  ·  "+(root as NSString).lastPathComponent
        let proc=Process(), out=Pipe(), lifetime=Pipe()
        proc.executableURL=bundle.executableURL!.deletingLastPathComponent().appendingPathComponent("node")
        proc.arguments=[bundle.resourceURL!.appendingPathComponent("apps/byte-desktop/host.mjs").path,root,rooms ? "rooms":"workbench",compute]
        var env = ProcessInfo.processInfo.environment
        for k in ["NODE_OPTIONS","NODE_PATH","NODE_INSPECT_RESUME_ON_START"] { env.removeValue(forKey:k) }
        proc.environment=env
        proc.currentDirectoryURL=bundle.resourceURL!
        proc.standardInput=lifetime
        proc.standardOutput=out
        pipe=lifetime
        child=proc
        proc.terminationHandler={ [weak self] task in
            DispatchQueue.main.async {
                guard let self, self.child === task else{return}
                self.child=nil
                self.notice("未能运行本地工作台。请检查目录权限、配置文件或端口占用。")
                if !self.folder.isEmpty {self.demo()}
            }
        }
        do { try proc.run() } catch { notice("未能启动内置运行环境。");return }
        let file=out.fileHandleForReading
        DispatchQueue.global().async {
            var bytes=Data()
            while bytes.count<32768 {
                let more=file.availableData
                if more.isEmpty {return}
                bytes.append(more)
                if bytes.contains(10) {break}
            }
            guard let r=try? JSONDecoder().decode(Ready.self,from:bytes) else {return}
            DispatchQueue.main.async { [weak self] in
                guard let self,self.child === proc else{return}
                self.port=r.number
                self.config=r.config
                let cookie=HTTPCookie(properties:[.name:"byteDesktop",.value:r.secret,.path:"/",.domain:"127.0.0.1",HTTPCookiePropertyKey("HttpOnly"):"TRUE"])!
                let base="http://127.0.0.1:\(r.number)/?project=\(r.project)"
                self.view.configuration.websiteDataStore.httpCookieStore.setCookie(cookie) {
                    guard self.child === proc else{return}
                    let suffix=rooms ? "#rooms="+r.key : (root.isEmpty ? "#rooms" : "")
                    self.view.load(URLRequest(url:URL(string:base+suffix)!))
                }
            }
        }
    }
    func known(_ url:URL?)->Bool {
        guard let u=url else{return false}
        return port>0 && u.scheme=="http" && u.host=="127.0.0.1" && u.port==port
    }
    func webView(_ webView:WKWebView,decidePolicyFor action:WKNavigationAction,decisionHandler:@escaping(WKNavigationActionPolicy)->Void){
        guard known(action.request.url) else{decisionHandler(.cancel);return}
        decisionHandler(.allow)
    }
    func webView(_ webView:WKWebView, runJavaScriptConfirmPanelWithMessage message:String, initiatedByFrame frame:WKFrameInfo, completionHandler:@escaping(Bool)->Void) {
        let a=NSAlert();a.messageText=message;a.addButton(withTitle:"确认");a.addButton(withTitle:"取消")
        completionHandler(a.runModal() == .alertFirstButtonReturn)
    }
    func userContentController(_ controller:WKUserContentController,didReceive message:WKScriptMessage){
        guard message.frameInfo.isMainFrame,known(message.frameInfo.request.url),let action=message.body as? String else{return}
        switch action {
        case "project":openProject()
        case "demo":demo()
        case "rooms" where !folder.isEmpty: start(folder,rooms:true)
        case "disconnect" where !folder.isEmpty: start(folder,rooms:false)
        case "config" where !config.isEmpty:NSWorkspace.shared.open(URL(fileURLWithPath:config))
        case "compute":loadCompute()
        default:break
        }
    }
}
