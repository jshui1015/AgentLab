import AppKit

@main
@MainActor
final class Launcher: NSObject, NSApplicationDelegate {
    static func main() {
        umask(0o077)
        let app = NSApplication.shared
        let launcher = Launcher()
        app.delegate = launcher
        withExtendedLifetime(launcher) { app.run() }
    }

    private let root = Bundle.main.bundleURL.deletingLastPathComponent()
    private var logURL: URL { root.appendingPathComponent("runs/launcher.log") }
    private let status = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    private let openItem = NSMenuItem(
        title: "打开网页", action: #selector(openPage), keyEquivalent: "o"
    )
    private var server: Process?
    private var page: URL?

    // MARK: - Menu bar

    func applicationDidFinishLaunching(_ notification: Notification) {
        let menu = NSMenu()
        menu.autoenablesItems = false
        openItem.target = self
        menu.addItem(openItem)
        menu.addItem(
            withTitle: "配置 DeepSeek…", action: #selector(configure), keyEquivalent: ","
        ).target = self
        menu.addItem(.separator())
        menu.addItem(
            withTitle: "停止服务并退出", action: #selector(quit), keyEquivalent: "q"
        ).target = self
        status.menu = menu
        startServer()
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        openPage()
        return true
    }

    @objc private func openPage() {
        if let page { NSWorkspace.shared.open(page) }
    }

    @objc private func quit() { NSApp.terminate(nil) }

    func applicationWillTerminate(_ notification: Notification) { stopServer() }

    // MARK: - Local Gradio service

    private func startServer(settings: [String: String] = [:]) {
        status.button?.title = "AgentLab 启动中…"
        openItem.isEnabled = false
        page = nil

        let python = root.appendingPathComponent(".venv/bin/python")
        let entryPoint = root.appendingPathComponent("src/ui/gradio_app.py")
        guard FileManager.default.isExecutableFile(atPath: python.path),
              FileManager.default.fileExists(atPath: entryPoint.path) else {
            fail("请将 AgentLab.app 放在项目根目录，并确认 .venv 中已安装 Python 和 Gradio。")
            return
        }

        let process = Process()
        process.currentDirectoryURL = root
        process.executableURL = python
        process.arguments = ["-u", "-B", "-m", "src.ui.gradio_app", "--desktop"]
        process.environment = serverEnvironment(overrides: settings)
        let output = Pipe()
        process.standardOutput = output

        process.terminationHandler = { [weak self] child in
            DispatchQueue.main.async {
                guard let self, self.server === child else { return }
                self.fail("网页服务已停止。请检查依赖和项目配置。\n启动日志位于 \(self.logURL.path)")
            }
        }
        do {
            try FileManager.default.createDirectory(
                at: logURL.deletingLastPathComponent(), withIntermediateDirectories: true
            )
            try Data().write(to: logURL, options: .atomic)
            process.standardError = try FileHandle(forWritingTo: logURL)
            try process.run()
            server = process
            observeStartup(process, output: output.fileHandleForReading)
        } catch {
            fail("无法启动 AgentLab。\n\(error.localizedDescription)")
        }
    }

    private func serverEnvironment(overrides: [String: String]) -> [String: String] {
        // Finder launches do not inherit the user's interactive shell PATH.
        var env = ProcessInfo.processInfo.environment
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        env["PATH"] = [
            "\(home)/.docker/bin",
            "/Applications/Docker.app/Contents/Resources/bin",
            "/opt/homebrew/bin",
            "/usr/local/bin",
            env["PATH"] ?? "/usr/bin:/bin",
        ].joined(separator: ":")
        env["GRADIO_ANALYTICS_ENABLED"] = "False"
        env["GRADIO_DEBUG"] = "0"
        return env.merging(overrides) { _, value in value }
    }

    private func observeStartup(_ process: Process, output: FileHandle) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 90) { [weak self, weak process] in
            guard let self, let process, self.server === process, self.page == nil else { return }
            self.fail("启动超时。请检查启动日志。\n\(self.logURL.path)")
        }

        // Keep draining stdout after startup so later output cannot block the server.
        Task {
            do {
                for try await line in output.bytes.lines {
                    guard server === process, page == nil, let url = localURL(from: line) else {
                        continue
                    }
                    page = url
                    status.button?.title = "AgentLab"
                    openItem.isEnabled = true
                    openPage()
                }
            } catch {
                if server === process { fail("无法读取网页服务地址。\n\(error.localizedDescription)") }
            }
        }
    }

    private func localURL(from line: String) -> URL? {
        let prefix = "AGENTLAB_READY "
        guard line.hasPrefix(prefix),
              let url = URL(string: String(line.dropFirst(prefix.count))),
              url.scheme == "http", url.host == "127.0.0.1", url.port != nil else {
            return nil
        }
        return url
    }

    private func stopServer() {
        // Ignore the old process's exit notification during an intentional restart.
        let child = server
        server = nil
        if let child, child.isRunning { child.terminate() }
    }

    private func fail(_ message: String) {
        stopServer()
        let alert = NSAlert()
        alert.messageText = "AgentLab 无法运行"
        alert.informativeText = message
        NSApp.activate(ignoringOtherApps: true)
        alert.runModal()
        quit()
    }

    // MARK: - Session settings

    @objc private func configure() {
        guard let settings = requestDeepSeekSettings() else { return }
        stopServer()
        startServer(settings: settings)
    }

    private func requestDeepSeekSettings() -> [String: String]? {
        let dialog = NSAlert()
        dialog.messageText = "配置 DeepSeek"
        dialog.informativeText = """
            输入模型名称和 API Key。密钥仅供本次运行使用。
            重启会中断进行中的任务，发送请求将消耗 API 额度。
            """

        let model = NSTextField(string: "deepseek-flash")
        model.placeholderString = "模型名称"
        let key = NSSecureTextField()
        key.placeholderString = "DeepSeek API Key"
        let stack = NSStackView(views: [model, key])
        stack.orientation = .vertical
        stack.alignment = .width
        stack.frame = NSRect(x: 0, y: 0, width: 320, height: 60)
        dialog.accessoryView = stack
        dialog.addButton(withTitle: "应用并重启")
        dialog.addButton(withTitle: "取消")
        dialog.window.initialFirstResponder = key
        NSApp.activate(ignoringOtherApps: true)

        while dialog.runModal() == .alertFirstButtonReturn {
            let name = model.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
            let secret = key.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !name.isEmpty, !secret.isEmpty, !secret.contains(where: { $0.isWhitespace }) else {
                dialog.messageText = "请填写模型名称和有效的 API Key"
                continue
            }
            return [
                "LLM_PROVIDER": "deepseek",
                "LLM_MODEL": name,
                "LLM_BASE_URL": "https://api.deepseek.com",
                "LLM_API_KEY": secret,
            ]
        }
        return nil
    }
}
