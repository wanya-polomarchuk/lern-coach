// Die Mac-App: ein Fenster um die Coach-Oberfläche.
// Sie startet den kleinen Server (Python), zeigt ihn an und holt sich nach vorn,
// wenn der Server "ZEIGEN" meldet. Alle Regeln stehen im Python-Code.
//
// Bewusst eine normale App mit Dock-Symbol: Bei reinen Menüleisten-Apps zeigt macOS keinen
// Sperrbildschirm der Bildschirmzeit, sondern blendet das Fenster ohne Hinweis aus.
import Cocoa
import WebKit

final class Coach: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate {
    private var window: NSWindow!
    private var web: WKWebView!
    private var statusItem: NSStatusItem!
    private var server: Process?
    private var serverInput: Pipe?  // schließt sich mit der App, dann beendet sich der Server
    private var buffer = Data()
    private var quitting = false
    private var awake: NSObjectProtocol?

    private let project = Bundle.main.object(forInfoDictionaryKey: "CoachProjekt") as? String ?? ""
    private let python = Bundle.main.object(forInfoDictionaryKey: "CoachPython") as? String ?? "/usr/bin/python3"

    func applicationDidFinishLaunching(_ notification: Notification) {
        // Ohne das legt macOS die unsichtbare App schlafen und die Erinnerung kommt zu spät.
        awake = ProcessInfo.processInfo.beginActivity(options: .userInitiatedAllowingIdleSystemSleep,
                                                      reason: "Erinnerung nach der Schule")
        buildMenus()
        buildWindow()
        page("Der Coach startet …", "Falls macOS fragt, ob „Coach“ auf den Ordner „Dokumente“ zugreifen darf: Erlauben.")
        startServer()
        if !CommandLine.arguments.contains("--hintergrund") { showWindow() }
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showWindow()
        return false
    }

    func applicationWillTerminate(_ notification: Notification) {
        quitting = true
        server?.terminate()
    }

    // MARK: - Fenster und Menüs

    private func buildWindow() {
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 900, height: 760),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Coach"
        window.minSize = NSSize(width: 440, height: 500)
        window.isReleasedWhenClosed = false
        // Auf dem Schreibtisch erscheinen, auf dem du gerade bist - auch neben Vollbild-Apps.
        window.collectionBehavior = [.moveToActiveSpace, .fullScreenAuxiliary]
        window.delegate = self
        window.center()
        window.setFrameAutosaveName("CoachFenster")
        web = WKWebView(frame: window.contentView!.bounds)
        web.autoresizingMask = [.width, .height]
        web.navigationDelegate = self
        web.uiDelegate = self
        window.contentView!.addSubview(web)
    }

    private func buildMenus() {
        let main = NSMenu()

        let appItem = NSMenuItem()
        let appMenu = NSMenu()
        // ⌘Q schließt nur das Fenster: sonst könnte sich der Coach nach der Schule nicht melden.
        appMenu.addItem(withTitle: "Fenster schließen", action: #selector(closeWindow), keyEquivalent: "q").target = self
        appItem.submenu = appMenu
        main.addItem(appItem)

        let editItem = NSMenuItem()
        let edit = NSMenu(title: "Bearbeiten")
        edit.addItem(withTitle: "Widerrufen", action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: "Ausschneiden", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Kopieren", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Einsetzen", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Alles auswählen", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = edit
        main.addItem(editItem)

        let windowItem = NSMenuItem()
        let windowMenu = NSMenu(title: "Fenster")
        windowMenu.addItem(withTitle: "Schließen", action: #selector(closeWindow), keyEquivalent: "w").target = self
        windowMenu.addItem(withTitle: "Minimieren", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windowItem.submenu = windowMenu
        main.addItem(windowItem)
        NSApp.mainMenu = main

        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        statusItem.button?.title = "∑"
        statusItem.button?.toolTip = "Coach"
        let menu = NSMenu()
        menu.addItem(withTitle: "Coach öffnen", action: #selector(showWindow), keyEquivalent: "").target = self
        menu.addItem(.separator())
        menu.addItem(withTitle: "Coach beenden", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "")
        statusItem.menu = menu
    }

    @objc private func showWindow() {
        window.makeKeyAndOrderFront(nil)
        window.orderFrontRegardless()
        NSApp.activate(ignoringOtherApps: true)
        web.evaluateJavaScript("window.neuLaden && window.neuLaden()", completionHandler: nil)
    }

    @objc private func closeWindow() {
        window.orderOut(nil)
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        closeWindow()
        return false
    }

    private func page(_ title: String, _ text: String) {
        web.loadHTMLString("""
            <meta charset="utf-8">
            <body style="font: 15px/1.6 -apple-system; padding: 48px; color-scheme: light dark">
            <h2>\(title)</h2><p>\(text)</p></body>
            """, baseURL: nil)
    }

    // MARK: - Server

    private func startServer() {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: python)
        process.arguments = ["-m", "coachlib", "web", "--app"]
        process.currentDirectoryURL = URL(fileURLWithPath: project)
        var environment = ProcessInfo.processInfo.environment
        environment["PYTHONUTF8"] = "1"
        environment["PYTHONUNBUFFERED"] = "1"
        process.environment = environment

        let output = Pipe(), input = Pipe()
        process.standardOutput = output
        process.standardInput = input
        serverInput = input
        let log = NSHomeDirectory() + "/Library/Logs/lern-coach.log"
        if !FileManager.default.fileExists(atPath: log) {
            FileManager.default.createFile(atPath: log, contents: nil)
        }
        if let handle = FileHandle(forWritingAtPath: log) {
            handle.seekToEndOfFile()
            process.standardError = handle
        }
        output.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            if data.isEmpty {  // Ende: nicht weiter lauschen
                handle.readabilityHandler = nil
                return
            }
            DispatchQueue.main.async { self?.receive(data) }
        }
        process.terminationHandler = { [weak self] _ in
            DispatchQueue.main.async { self?.serverEnded() }
        }
        do {
            try process.run()
            server = process
        } catch {
            serverEnded()
        }
    }

    private func receive(_ data: Data) {
        buffer.append(data)
        while let end = buffer.firstIndex(of: 10) {
            let line = String(decoding: buffer[buffer.startIndex..<end], as: UTF8.self)
            buffer.removeSubrange(buffer.startIndex...end)
            if line.hasPrefix("URL "), let url = URL(string: String(line.dropFirst(4))) {
                web.load(URLRequest(url: url))
            } else if line == "ZEIGEN" {
                web.evaluateJavaScript("window.nachHause && window.nachHause()", completionHandler: nil)
                showWindow()
            }
        }
    }

    private func serverEnded() {
        if quitting { return }
        page("Der Coach konnte nicht starten",
             "Falls du den Zugriff abgelehnt hast: Systemeinstellungen → Datenschutz &amp; Sicherheit → "
             + "Dateien &amp; Ordner → Coach → „Dokumente“ einschalten. Danach oben in der Menüleiste "
             + "∑ → „Coach beenden“ und die App neu öffnen.<br><br>Einzelheiten: <code>~/Library/Logs/lern-coach.log</code>")
        showWindow()
    }

    // MARK: - Links nach draußen (LeetCode) gehören in den Browser

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void) {
        if let url = navigationAction.request.url, url.scheme?.hasPrefix("http") == true,
           url.host != "127.0.0.1" {
            if url.scheme == "https" { NSWorkspace.shared.open(url) }
            decisionHandler(.cancel)
        } else {
            decisionHandler(.allow)
        }
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = navigationAction.request.url, url.scheme == "https" { NSWorkspace.shared.open(url) }
        return nil
    }
}

let app = NSApplication.shared
let coach = Coach()
app.delegate = coach
app.setActivationPolicy(.regular)
app.run()
