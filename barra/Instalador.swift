import AppKit

/// Instala o painel que vem dentro do app. Só mexe quando não há painel ou quando o de dentro é mais novo.
struct Instalador {
    let casa: String
    var pasta: String { casa + "/Library/Application Support/PainelAgentes" }
    var agentes: String { casa + "/Library/LaunchAgents" }
    var dentro: String { (Bundle.main.resourcePath ?? "") + "/painel" }

    static func versao(_ pasta: String) -> String? {
        struct V: Decodable { let versao: String }
        guard let d = FileManager.default.contents(atPath: pasta + "/novidades.json") else { return nil }
        return try? JSONDecoder().decode([V].self, from: d).first?.versao
    }
    var falta: Bool {
        guard let nova = Self.versao(dentro) else { return false }
        guard let atual = Self.versao(pasta + "/app") else { return true }
        return atual.compare(nova, options: .numeric) == .orderedAscending
    }
    func plist(_ nome: String, _ args: [String], sempre: Bool) throws {
        var p: [String: Any] = ["Label": nome, "ProgramArguments": args, "RunAtLoad": true]
        if sempre {
            p["KeepAlive"] = true; p["ProcessType"] = "Interactive"; p["ThrottleInterval"] = 15
            p["StandardErrorPath"] = pasta + "/painel.log"; p["StandardOutPath"] = pasta + "/painel.log"
        } else { p["LimitLoadToSessionType"] = "Aqua"; p["KeepAlive"] = ["SuccessfulExit": false] }
        try PropertyListSerialization.data(fromPropertyList: p, format: .xml, options: 0)
            .write(to: URL(fileURLWithPath: "\(agentes)/\(nome).plist"), options: .atomic)
    }
    func copia() throws {
        let fm = FileManager.default, nova = pasta + "/app.nova", app = pasta + "/app"
        try fm.createDirectory(atPath: pasta, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        try fm.createDirectory(atPath: agentes, withIntermediateDirectories: true)
        try? fm.removeItem(atPath: nova)
        try fm.copyItem(atPath: dentro, toPath: nova)
        if fm.fileExists(atPath: app) { try fm.removeItem(atPath: app) }
        try fm.moveItem(atPath: nova, toPath: app)
        try plist(servico, ["/usr/bin/python3", app + "/servidor.py"], sempre: true)
    }
    @discardableResult static func roda(_ prog: String, _ args: String...) -> Int32 {
        let p = Process(); p.executableURL = URL(fileURLWithPath: prog); p.arguments = args
        p.standardOutput = FileHandle.nullDevice; p.standardError = FileHandle.nullDevice
        do { try p.run() } catch { return -1 }
        p.waitUntilExit(); return p.terminationStatus
    }
    @MainActor static func diz(_ titulo: String, _ texto: String) {
        let a = NSAlert(); a.messageText = titulo; a.informativeText = texto; NSApp.activate(ignoringOtherApps: true); a.runModal()
    }
    /// Falso quando o app não pode seguir.
    @MainActor func prepara() -> Bool {
        guard falta else { return true }
        guard Bundle.main.bundlePath.contains("/Applications/") else {
            Self.diz("Mova para Aplicativos", "Arraste o Agentes do Claude para a pasta Aplicativos e abra de novo."); return false
        }
        guard Self.roda("/usr/bin/xcode-select", "-p") == 0 else {
            Self.roda("/usr/bin/xcode-select", "--install")
            Self.diz("Falta um componente da Apple", "O macOS vai oferecer as ferramentas de linha de comando. Instale e abra o app de novo."); return false
        }
        do {
            try copia()
            let u = "gui/\(getuid())"
            Self.roda("/bin/launchctl", "bootout", "\(u)/\(servico)"); usleep(800_000)
            guard Self.roda("/bin/launchctl", "bootstrap", u, "\(agentes)/\(servico).plist") == 0 else { throw CocoaError(.executableLoad) }
            if UserDefaults.standard.object(forKey: "abrirComMac") == nil { ComOMac.ligado = true }
            return true
        } catch { Self.diz("Não deu para instalar", error.localizedDescription); return false }
    }
}

/// Abrir junto com o Mac: existe o arquivo em LaunchAgents, o sistema abre o app no próximo início.
enum ComOMac {
    static let nome = Bundle.main.bundleIdentifier ?? "net.renatoferraz.agentes-barra"
    static var arquivo: String { NSHomeDirectory() + "/Library/LaunchAgents/\(nome).plist" }
    static var ligado: Bool {
        get { FileManager.default.fileExists(atPath: arquivo) }
        set {
            UserDefaults.standard.set(newValue, forKey: "abrirComMac")
            if newValue {
                guard !ligado, let bin = Bundle.main.executablePath else { return }
                try? Instalador(casa: NSHomeDirectory()).plist(nome, [bin], sempre: false)
            } else { try? FileManager.default.removeItem(atPath: arquivo) }  // o app aberto agora continua aberto
        }
    }
}
