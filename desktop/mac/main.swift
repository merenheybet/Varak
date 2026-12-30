// The window around the interface on a Mac. See desktop/README.md.
import AppKit
import WebKit

struct Problem: LocalizedError { let errorDescription: String? }

func setting(_ name: String, _ key: String) throws -> URL {
    guard let path = ProcessInfo.processInfo.environment[name] ?? Bundle.main.object(forInfoDictionaryKey: key) as? String
    else { throw Problem(errorDescription: "\(key) is not set.") }
    return URL(filePath: path)
}

/// Starts the Python backend and stops it again.
final class Backend {
    let port: UInt16
    let token = (0..<4).map { _ in String(UInt64.random(in: 0 ... .max), radix: 16) }.joined()
    private let process = Process()
    private let input = Pipe()

    private static func freePort() -> UInt16 {
        let handle = socket(AF_INET, SOCK_STREAM, 0)
        defer { close(handle) }
        var address = sockaddr_in()
        address.sin_family = sa_family_t(AF_INET)
        address.sin_addr.s_addr = inet_addr("127.0.0.1")
        var size = socklen_t(MemoryLayout<sockaddr_in>.size)
        return withUnsafeMutablePointer(to: &address) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                bind(handle, $0, size)
                getsockname(handle, $0, &size)
            }
            return UInt16(bigEndian: $0.pointee.sin_port)
        }
    }

    init() throws {
        port = Self.freePort()
        let folder = try setting("OCRLLM_BACKEND_FOLDER", "OCRLLMBackendFolder")
        process.executableURL = folder.appending(path: ".venv/bin/python")
        process.arguments = ["-m", "ocrllm", "--with-parent", "--port", "\(port)"]
        process.currentDirectoryURL = folder
        var environment = ProcessInfo.processInfo.environment
        environment["OCRLLM_TOKEN"] = token
        // Apps started from the Finder do not know where Homebrew keeps programs.
        environment["PATH"] = (environment["PATH"] ?? "/usr/bin:/bin") + ":/opt/homebrew/bin:/usr/local/bin"
        process.environment = environment
        // The backend stops when this pipe closes, even if the app crashes.
        process.standardInput = input
        try process.run()
    }

    func waitUntilReady() async throws {
        for _ in 0..<600 {
            var request = URLRequest(url: URL(string: "http://127.0.0.1:\(port)/api/v1/queue")!)
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
            request.timeoutInterval = 1
            if let (_, answer) = try? await URLSession.shared.data(for: request), (answer as? HTTPURLResponse)?.statusCode == 200 { return }
            guard process.isRunning else { throw Problem(errorDescription: "The backend stopped with status \(process.terminationStatus).") }
            try await Task.sleep(for: .milliseconds(50))
        }
        throw Problem(errorDescription: "The backend did not start in time.")
    }

    func stop() {
        try? input.fileHandleForWriting.close()
        let limit = Date.now + 10
        while process.isRunning, .now < limit { usleep(50_000) }
        if process.isRunning { process.terminate() }
    }
}

/// Serves the built interface to the page as app://ocrllm/.
final class Files: NSObject, WKURLSchemeHandler {
    private let folder: URL
    init(_ folder: URL) { self.folder = folder.standardizedFileURL }

    func webView(_ view: WKWebView, start task: WKURLSchemeTask) {
        let url = task.request.url!
        let file = folder.appending(path: url.path == "/" ? "index.html" : url.path).standardizedFileURL
        guard file.path.hasPrefix(folder.path + "/"), let data = try? Data(contentsOf: file) else {
            return task.didFailWithError(URLError(.fileDoesNotExist))
        }
        let types = ["html": "text/html", "js": "text/javascript", "css": "text/css", "svg": "image/svg+xml"]
        let head = ["Content-Type": types[file.pathExtension] ?? "application/octet-stream", "Content-Length": "\(data.count)"]
        task.didReceive(HTTPURLResponse(url: url, statusCode: 200, httpVersion: nil, headerFields: head)!)
        task.didReceive(data)
        task.didFinish()
    }
    func webView(_ view: WKWebView, stop task: WKURLSchemeTask) {}
}

@MainActor
final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandlerWithReply {
    private var backend: Backend?
    private var window: NSWindow!
    private var page: WKWebView!
    private var menus: [[String: Any]] = []
    private var waiting: [URL] = []

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.mainMenu = mainMenu()
        Task {
            do {
                let started = try Backend()
                backend = started
                try await started.waitUntilReady()
                try show(started)
            } catch {
                let alert = NSAlert()
                alert.messageText = "OCRLLM cannot start"
                alert.informativeText = error.localizedDescription
                alert.runModal()
                NSApp.terminate(nil)
            }
        }
    }

    private func show(_ backend: Backend) throws {
        let setup = WKWebViewConfiguration()
        setup.setURLSchemeHandler(Files(try setting("OCRLLM_INTERFACE_FOLDER", "OCRLLMInterfaceFolder")), forURLScheme: "app")
        // Pages usually cannot see the accent colour of the user. This one is our own. If a
        // later macOS no longer knows the setting, the interface uses its own colour.
        if setup.preferences.responds(to: Selector(("_setUseSystemAppearance:"))) { setup.preferences.setValue(true, forKey: "useSystemAppearance") }
        let start = """
        window.OCRLLM = { url: "http://127.0.0.1:\(backend.port)", token: "\(backend.token)",
          menu: (menus) => webkit.messageHandlers.app.postMessage({ do: "menu", menus: JSON.stringify(menus) }),
          save: async (name, data) => {
            const text = await new Promise((done) => {
              const reader = new FileReader();
              reader.onload = () => done(reader.result.slice(reader.result.indexOf(",") + 1));
              reader.readAsDataURL(new Blob([data]));
            });
            return webkit.messageHandlers.app.postMessage({ do: "save", name, data: text });
          } };
        document.documentElement.classList.add("on-mac");
        addEventListener("mousedown", (event) => {
          if (event.button || !event.target.closest?.("[data-drag]") || event.target.closest("button, input, select, .tab")) return;
          webkit.messageHandlers.app.postMessage({ do: event.detail === 2 ? "zoom" : "drag" });
        });
        """
        setup.userContentController.addUserScript(WKUserScript(source: start, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        setup.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "app")
        page = WKWebView(frame: .zero, configuration: setup)
        page.navigationDelegate = self
        page.uiDelegate = self
        page.allowsMagnification = false
        page.isInspectable = ProcessInfo.processInfo.environment["OCRLLM_DEBUG"] != nil

        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1440, height: 900),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView], backing: .buffered, defer: false)
        window.title = "OCRLLM"
        window.titleVisibility = .hidden
        window.titlebarAppearsTransparent = true
        // An empty toolbar puts the buttons of the window in line with ours.
        window.toolbar = NSToolbar(identifier: "main")
        window.toolbarStyle = .unified
        window.minSize = NSSize(width: 760, height: 480)
        window.isReleasedWhenClosed = false
        window.contentView = page
        window.delegate = self
        window.center()
        window.setFrameAutosaveName("main")
        page.load(URLRequest(url: URL(string: "app://ocrllm/")!))
        window.makeKeyAndOrderFront(nil)
        NSApp.activate()
    }

    private func run(_ script: String) { page?.evaluateJavaScript(script) }

    // MARK: What the page asks for

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) async -> (Any?, String?) {
        guard let body = message.body as? [String: Any] else { return (nil, "not understood") }
        switch body["do"] as? String {
        case "drag": if let event = NSApp.currentEvent { window.performDrag(with: event) }
        case "zoom": window.performZoom(nil)
        case "menu":
            if let text = body["menus"] as? String, let found = try? JSONSerialization.jsonObject(with: Data(text.utf8)) as? [[String: Any]] {
                menus = found
                NSApp.mainMenu = mainMenu()
            }
        case "save":
            guard let name = body["name"] as? String, let text = body["data"] as? String, let data = Data(base64Encoded: text) else { return (nil, "no data") }
            let panel = NSSavePanel()
            panel.nameFieldStringValue = name
            guard await panel.beginSheetModal(for: window) == .OK, let url = panel.url else { return (nil, nil) }
            do { try data.write(to: url, options: .atomic) } catch { return (nil, error.localizedDescription) }
            return (url.lastPathComponent, nil)
        default: return (nil, "not understood")
        }
        return (nil, nil)
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo) async -> [URL]? {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.pdf, .png, .jpeg, .tiff, .webP]
        return await panel.beginSheetModal(for: window) == .OK ? panel.urls : nil
    }

    /// The window only ever shows the interface.
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction) async -> WKNavigationActionPolicy {
        action.request.url?.scheme == "app" ? .allow : .cancel
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { webView.reload() }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if !waiting.isEmpty { let files = waiting; waiting = []; files.forEach(give) }
        guard let folder = ProcessInfo.processInfo.environment["OCRLLM_CHECK"] else { return }
        // For testing: tells what the page can use, draws the page into a file, and quits.
        Task {
            try? await Task.sleep(for: .seconds(4))
            let seen = try? await page.callAsyncJavaScript("""
                const box = document.createElement("i"); box.style.background = "var(--accent)"; document.body.append(box);
                const accent = getComputedStyle(box).backgroundColor; box.remove();
                return JSON.stringify({ accent, documents: document.querySelectorAll(".book").length, tabs: document.querySelectorAll(".tab").length, lines: document.querySelectorAll(".row").length })
                """, contentWorld: .page)
            print("page \(seen ?? "nothing")")
            print("menus \(NSApp.mainMenu!.items.map { "\($0.submenu?.title ?? "") \($0.submenu?.items.count ?? 0)" })")
            if let picture = try? await page.takeSnapshot(configuration: nil), let data = picture.tiffRepresentation {
                try? NSBitmapImageRep(data: data)?.representation(using: .png, properties: [:])?.write(to: URL(filePath: folder).appending(path: "app.png"))
            }
            RunLoop.main.perform { MainActor.assumeIsolated { NSApp.terminate(nil) } }
        }
    }

    // MARK: Files from the Finder

    func application(_ application: NSApplication, open urls: [URL]) {
        if page == nil { waiting += urls } else { urls.forEach(give) }
    }
    private func give(_ url: URL) {
        guard let data = try? Data(contentsOf: url) else { return }
        page.callAsyncJavaScript("""
            const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
            dispatchEvent(new CustomEvent("ocrllm-file", { detail: new File([bytes], name) }));
            """, arguments: ["data": data.base64EncodedString(), "name": url.lastPathComponent], in: nil, in: .page)
    }

    // MARK: Menu bar

    @objc private func choose(_ item: NSMenuItem) {
        guard let id = item.representedObject as? String else { return }
        run("dispatchEvent(new CustomEvent('ocrllm-command', { detail: '\(id)' }))")
    }

    /// The menus of the page, together with those that every Mac app has.
    private func mainMenu() -> NSMenu {
        let main = NSMenu()
        func add(_ title: String, _ items: [NSMenuItem]) {
            let holder = NSMenuItem()
            holder.submenu = NSMenu(title: title)
            holder.submenu!.autoenablesItems = true
            items.forEach { holder.submenu!.addItem($0) }
            main.addItem(holder)
        }
        func item(_ title: String, _ action: Selector, _ key: String = "", _ keys: NSEvent.ModifierFlags = .command) -> NSMenuItem {
            let item = NSMenuItem(title: title, action: action, keyEquivalent: key)
            item.keyEquivalentModifierMask = keys
            return item
        }
        func own(_ name: String) -> [NSMenuItem] {
            let menu = menus.first { $0["title"] as? String == name }
            return (menu?["items"] as? [Any] ?? []).map { entry in
                guard let entry = entry as? [String: Any], let title = entry["title"] as? String else { return .separator() }
                var parts = (entry["keys"] as? String ?? "").split(separator: "+").map(String.init)
                let last = parts.popLast() ?? ""
                let key = ["plus": "+", "minus": "-", "enter": "\r"][last] ?? last
                var keys: NSEvent.ModifierFlags = []
                for (part, flag) in [("mod", NSEvent.ModifierFlags.command), ("shift", .shift), ("ctrl", .control), ("alt", .option)] where parts.contains(part) { keys.insert(flag) }
                let made = item(title, #selector(choose), key, keys)
                made.target = entry["enabled"] as? Bool == true ? self : nil
                if made.target == nil { made.action = nil }
                made.representedObject = entry["id"]
                return made
            }
        }
        add("OCRLLM", [item("About OCRLLM", #selector(NSApplication.orderFrontStandardAboutPanel(_:))), .separator()] + own("App") + [
            .separator(), item("Hide OCRLLM", #selector(NSApplication.hide(_:)), "h"),
            item("Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option]),
            item("Show All", #selector(NSApplication.unhideAllApplications(_:))), .separator(),
            item("Quit OCRLLM", #selector(NSApplication.terminate(_:)), "q"),
        ])
        add("File", own("File"))
        add("Edit", own("Edit") + [.separator(), item("Cut", #selector(NSText.cut(_:)), "x"), item("Copy", #selector(NSText.copy(_:)), "c"),
                                   item("Paste", #selector(NSText.paste(_:)), "v"), item("Select All", #selector(NSText.selectAll(_:)), "a")])
        add("View", own("View") + [.separator(), item("Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control])])
        add("Document", own("Document"))
        add("Window", [item("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"), item("Zoom", #selector(NSWindow.performZoom(_:)))])
        NSApp.windowsMenu = main.items.last?.submenu
        return main
    }

    // MARK: Window

    func windowWillEnterFullScreen(_ notification: Notification) {
        // The empty toolbar would cover ours there.
        window.toolbar?.isVisible = false
        run("document.documentElement.classList.add('full-screen')")
    }
    func windowWillExitFullScreen(_ notification: Notification) {
        window.toolbar?.isVisible = true
        run("document.documentElement.classList.remove('full-screen')")
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { true }

    /// Saves a line that is still being typed in, and waits for that.
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard let page else { return .terminateNow }
        page.callAsyncJavaScript("await Promise.race([window.OCRLLM.finish?.(), new Promise((r) => setTimeout(r, 5000))])", arguments: [:], in: nil, in: .page) { _ in
            NSApp.reply(toApplicationShouldTerminate: true)
        }
        return .terminateLater
    }
    func applicationWillTerminate(_ notification: Notification) { backend?.stop() }
}

let app = NSApplication.shared
let delegate = MainActor.assumeIsolated { App() }
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
