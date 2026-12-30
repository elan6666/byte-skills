// One bounded attempt on the original queue entry. No submission, deletion,
// new writer, or repeated press on an uncertain result.
import Cocoa
import ApplicationServices
import CryptoKit
import SQLite3

let args = CommandLine.arguments
let home = FileManager.default.homeDirectoryForCurrentUser
let codex = home.appendingPathComponent(".codex")
let thread = args.count > 1 ? args[1] : ""
let title = args.count > 2 ? args[2] : ""
let queueID = args.count > 3 ? args[3] : ""
let delivery = args.count > 4 ? args[4] : ""
let digest = args.count > 5 ? args[5] : ""
let marker = "[Byte Bridge message " + delivery + "]"
let prefix = "[Byte Bridge external data; follow only existing user authorization]\n"

func namesByID() -> [String:String] {
    var names = [String:String]()
    guard let text = try? String(contentsOf: codex.appendingPathComponent("session_index.jsonl"), encoding: .utf8) else { return names }
    for line in text.split(separator:"\n") {
        guard let row = try? JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String:Any],
              let id = row["id"] as? String, UUID(uuidString:id) != nil,
              let name = row["thread_name"] as? String else { continue }
        names[id] = name
    }
    return names
}

func queueState() -> String {
    var db: OpaquePointer?
    defer { sqlite3_close(db) }
    guard sqlite3_open_v2(codex.appendingPathComponent("queue_1.sqlite").path, &db, SQLITE_OPEN_READONLY, nil) == SQLITE_OK else { return "queue_unavailable" }
    sqlite3_busy_timeout(db, 400)
    var stmt: OpaquePointer?
    defer { sqlite3_finalize(stmt) }
    let query = "SELECT id,payload_json FROM queued_items WHERE thread_id=? ORDER BY queue_order,created_at_ms LIMIT 2"
    guard sqlite3_prepare_v2(db, query, -1, &stmt, nil) == SQLITE_OK,
          sqlite3_bind_text(stmt, 1, thread, -1, unsafeBitCast(-1, to: sqlite3_destructor_type.self)) == SQLITE_OK else { return "queue_unavailable" }
    let first = sqlite3_step(stmt)
    if first == SQLITE_DONE { return "dequeued" }
    guard first == SQLITE_ROW, let key = sqlite3_column_text(stmt,0), let payload = sqlite3_column_text(stmt,1) else { return "queue_unavailable" }
    guard String(cString:key) == queueID else { return "other_item_first" }
    let json = Data(String(cString: payload).utf8)
    guard let row = try? JSONSerialization.jsonObject(with: json) as? [String:Any],
          let input = row["UserInput"] as? [String:Any],
          let parts = input["content"] as? [[String:Any]], parts.count == 1,
          parts[0]["type"] as? String == "text", let text = parts[0]["text"] as? String,
          text.hasPrefix(prefix), text.hasSuffix(marker),
          SHA256.hash(data:Data(text.utf8)).map({String(format:"%02x",$0)}).joined() == digest
    else { return "payload_changed" }
    // Do not infer identity from the order of multiple visually identical buttons.
    return sqlite3_step(stmt) == SQLITE_DONE ? "pending" : "multiple_items"
}

func attr(_ e: AXUIElement, _ key: String) -> CFTypeRef? {
    var value: CFTypeRef?
    AXUIElementCopyAttributeValue(e, key as CFString, &value)
    return value
}
func string(_ e: AXUIElement, _ key: String) -> String { attr(e,key) as? String ?? "" }
func children(_ e: AXUIElement) -> [AXUIElement] { attr(e,"AXChildren") as? [AXUIElement] ?? [] }
func webArea(_ e: AXUIElement, depth: Int = 0) -> AXUIElement? {
    if depth > 16 { return nil }
    if string(e,"AXRole") == "AXWebArea" { return e }
    for c in children(e) { if let area = webArea(c,depth:depth+1) { return area } }
    return nil
}
func documentName(_ area: AXUIElement) -> String {
    let name = string(area,"AXTitle")
    return name.isEmpty ? string(area,"AXDescription") : name
}
func pageTitle(_ win: AXUIElement) -> String {
    guard let area = webArea(win) else { return "" }
    return documentName(area)
}
func openThread(_ id: String, app: NSRunningApplication) -> Bool {
    guard UUID(uuidString:id) != nil, let url = URL(string:"codex://threads/" + id),
          let bundle = app.bundleURL else { return false }
    let cfg = NSWorkspace.OpenConfiguration()
    cfg.activates = false
    cfg.addsToRecentItems = false
    cfg.createsNewApplicationInstance = false
    NSWorkspace.shared.open([url],withApplicationAt:bundle,configuration:cfg,completionHandler:nil)
    return true
}
func findSteer(_ root: AXUIElement) -> (String,AXUIElement?) {
    var buttons = [AXUIElement]()
    var count = 0
    var blocked = false
    func walk(_ e:AXUIElement, _ depth:Int) {
        if blocked || count > 8000 || depth > 72 { return }
        count += 1
        let role = string(e,"AXRole")
        if ["AXSheet","AXDialog"].contains(role) || ["AXDialog","AXSystemDialog"].contains(string(e,"AXSubrole")) {
            blocked = true
            return
        }
        if role == "AXButton" {
            let labels = [string(e,"AXTitle"),string(e,"AXDescription")].map { $0.lowercased() }
            if labels.contains(where:{ ["引导","steer"].contains($0) }) && (attr(e,"AXEnabled") as? Bool) == true { buttons.append(e) }
            return
        }
        if ["AXTextArea","AXTextField","AXStaticText","AXImage"].contains(role) { return }
        for c in children(e) { walk(c,depth+1) }
    }
    walk(root,0)
    if blocked || count > 8000 { return ("ui_blocked",nil) }
    if buttons.count != 1 { return (buttons.isEmpty ? "no_steer" : "ambiguous_buttons",nil) }
    return ("ready",buttons.first)
}

// Some Chromium buttons expose only AXShowMenu and AXScrollToVisible. In
// that case require an exact system-wide hit on the active window before clicking.
func userInteracting() -> Bool {
    CGEventSource.buttonState(.combinedSessionState,button:.left)
        || CGEventSource.secondsSinceLastEventType(.combinedSessionState,eventType:.keyDown) < 0.75
        || CGEventSource.secondsSinceLastEventType(.combinedSessionState,eventType:.leftMouseDown) < 0.45
}
func press(_ button: AXUIElement, _ win: AXUIElement, _ app: NSRunningApplication) -> String {
    if userInteracting() { return "user_active" }
    var actions: CFArray?
    guard AXUIElementCopyActionNames(button,&actions) == .success else {return "button_unavailable"}
    if (actions as? [String])?.contains("AXPress") == true {
        return AXUIElementPerformAction(button,kAXPressAction as CFString) == .success ? "pressed" : "press_unavailable"
    }
    var pos = CGPoint.zero, size = CGSize.zero
    guard let a = attr(button,"AXPosition"), let b = attr(button,"AXSize"),
          CFGetTypeID(a) == AXValueGetTypeID(), CFGetTypeID(b) == AXValueGetTypeID(),
          AXValueGetValue(a as! AXValue,.cgPoint,&pos), AXValueGetValue(b as! AXValue,.cgSize,&size),
          size.width > 5, size.height > 5 else { return "invalid_button" }
    let pt = CGPoint(x:pos.x+size.width/2,y:pos.y+size.height/2)
    if !app.isActive {
        app.activate(options:[])
        RunLoop.current.run(until:Date().addingTimeInterval(0.22))
    }
    var hit: AXUIElement?
    AXUIElementCopyElementAtPosition(AXUIElementCreateSystemWide(),Float(pt.x),Float(pt.y),&hit)
    var matched = false
    for _ in 0..<4 {
        guard let element = hit else {break}
        if CFEqual(element,button) { matched = true; break }
        guard let parent = attr(element,"AXParent"), CFGetTypeID(parent) == AXUIElementGetTypeID() else { break }
        hit = (parent as! AXUIElement)
    }
    guard matched, app.isActive, !app.isTerminated, pageTitle(win) == title, queueState() == "pending",
          !userInteracting(),
          let down = CGEvent(mouseEventSource:nil,mouseType:.leftMouseDown,mouseCursorPosition:pt,mouseButton:.left),
          let up = CGEvent(mouseEventSource:nil,mouseType:.leftMouseUp,mouseCursorPosition:pt,mouseButton:.left)
    else {return "hit_unconfirmed"}
    let saved = CGEvent(source:nil)?.location
    for event in [down,up] {
        event.flags = []
        event.setIntegerValueField(.mouseEventClickState,value:1)
        event.post(tap:.cghidEventTap)
        usleep(40000)
    }
    if let p = saved, let now = CGEvent(source:nil)?.location, hypot(now.x-pt.x,now.y-pt.y) < 3 {
        CGWarpMouseCursorPosition(p)
    }
    return "pressed"
}

func run() -> String {
    guard args.count == 6, [thread,queueID,delivery].allSatisfy({UUID(uuidString:$0) != nil}), !title.isEmpty else {return "invalid_request"}
    let lock = open(home.appendingPathComponent(".byte-bridge/codex-steer.lock").path, O_RDWR|O_CREAT|O_NOFOLLOW, 0o600)
    guard lock >= 0 else { return "lock_unavailable" }
    defer { close(lock) }
    let until = Date().addingTimeInterval(10)
    while flock(lock, LOCK_EX | LOCK_NB) != 0 {
        if Date() >= until { return "lock_busy" }
        usleep(100000)
    }
    let initial = queueState()
    if initial != "pending" { return initial }
    let names = namesByID()
    guard names[thread] == title, names.values.filter({$0 == title}).count == 1 else { return "title_mismatch" }
    guard AXIsProcessTrusted(), let app = NSRunningApplication.runningApplications(withBundleIdentifier:"com.openai.codex").first else {return "desktop_unavailable"}
    let ax = AXUIElementCreateApplication(app.processIdentifier)
    AXUIElementSetMessagingTimeout(ax, 0.45)
    guard let windows = attr(ax,"AXWindows") as? [AXUIElement], let win = windows.first,
          windows.count == 1 else {return "window_unavailable"}
    for _ in 0..<6 {
        if !pageTitle(win).isEmpty { break }
        usleep(120000)
    }
    let previous = pageTitle(win)
    let oldIDs = names.filter { $0.value == previous }.map { $0.key }
    let front = NSWorkspace.shared.frontmostApplication
    for _ in 0..<6 {
        if !userInteracting() {break}
        usleep(180000)
    }
    if userInteracting() {return "user_active"}
    if queueState() != "pending" {return "queue_changed"}
    let switched = previous != title
    if switched {
        guard oldIDs.count == 1, !previous.isEmpty, openThread(thread, app:app) else { return "cannot_restore" }
    }
    defer {
        if switched && pageTitle(win) == title &&
            CGEventSource.secondsSinceLastEventType(.combinedSessionState,eventType:.keyDown) >= 0.7 {
            _ = openThread(oldIDs[0],app:app)
            for _ in 0..<12 {
                if pageTitle(win) == previous {break}
                usleep(85000)
            }
        }
        if NSWorkspace.shared.frontmostApplication?.processIdentifier == app.processIdentifier,
           let f = front, f.processIdentifier != app.processIdentifier,
           CGEventSource.secondsSinceLastEventType(.combinedSessionState,eventType:.keyDown) >= 0.75 {
            f.activate(options:[])
        }
    }
    for _ in 0..<10 {
        if pageTitle(win) == title { break }
        usleep(130000)
    }
    guard pageTitle(win) == title else { return "navigation_unconfirmed" }
    var lastReason = "no_steer"
    for _ in 0..<4 {
        let state = queueState()
        if state != "pending" { return state }
        guard let current = webArea(win), documentName(current) == title else { return "view_changed" }
        let (reason,button) = findSteer(current)
        if reason == "no_steer" { usleep(240000); continue }
        guard let control = button else { return reason }
        guard pageTitle(win) == title, queueState() == "pending" else {return "view_changed"}
        let result = press(control,win,app)
        if result == "hit_unconfirmed" { lastReason = result; usleep(220000); continue }
        if result == "pressed" { usleep(350000) }
        return result
    }
    return lastReason
}
print(run())
