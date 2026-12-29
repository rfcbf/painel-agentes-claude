// O app se atualiza sozinho: procura no GitHub, baixa, confere e troca de lugar com a versão nova.
import AppKit
import CryptoKit
import Security

struct Pacote: Decodable, Sendable {
    struct Arquivo: Decodable, Sendable { let name: String, browser_download_url: URL, digest: String? }
    let tag_name: String, assets: [Arquivo]
    var versao: String { tag_name.hasPrefix("v") ? String(tag_name.dropFirst()) : tag_name }
}

enum Troca {
    enum Falha: LocalizedError {
        case semPacote, naoConfere, assinatura, versao, sistema, pasta, propria
        var errorDescription: String? {
            switch self {
            case .semPacote: "O GitHub não respondeu. Tente de novo mais tarde."
            case .naoConfere: "O arquivo baixado não confere. Nada mudou."
            case .assinatura: "A assinatura da versão nova não confere. Nada mudou."
            case .versao: "O arquivo baixado não é a versão esperada. Nada mudou."
            case .sistema: "A versão nova pede um macOS mais recente."
            case .pasta: "Sem permissão para trocar o app. Baixe a versão nova pela página de versões."
            case .propria: "Esta cópia foi compilada neste Mac e não se atualiza sozinha."
            }
        }
    }
    static let github = "https://github.com/rfcbf/painel-agentes-claude/releases/download/"
    static var minha: String { Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "0" }
    /// Outro endereço, só para testar. A assinatura é exigida do mesmo jeito.
    static var teste: URL? { UserDefaults.standard.string(forKey: "versoes").flatMap(URL.init(string:)) }
    static func maior(_ a: String, que b: String) -> Bool { b.compare(a, options: .numeric) == .orderedAscending }

    static func estatico(_ url: URL) -> SecStaticCode? {
        var c: SecStaticCode?
        return SecStaticCodeCreateWithPath(url as CFURL, [], &c) == errSecSuccess ? c : nil
    }
    /// Quem assinou este app. Sem equipe, não há como conferir a versão nova.
    static var equipe: String? {
        guard let c = estatico(Bundle.main.bundleURL) else { return nil }
        var i: CFDictionary?
        guard SecCodeCopySigningInformation(c, SecCSFlags(rawValue: kSecCSSigningInformation), &i) == errSecSuccess else { return nil }
        return (i as? [String: Any])?[kSecCodeInfoTeamIdentifier as String] as? String
    }
    static func assinado(_ app: URL, _ equipe: String) -> Bool {
        let regra = "anchor apple generic and identifier \"\(ComOMac.nome)\" and certificate leaf[field.1.2.840.113635.100.6.1.13] and certificate leaf[subject.OU] = \"\(equipe)\" and notarized"
        var r: SecRequirement?
        guard SecRequirementCreateWithString(regra as CFString, [], &r) == errSecSuccess, let c = estatico(app) else { return false }
        return SecStaticCodeCheckValidity(c, SecCSFlags(rawValue: kSecCSCheckAllArchitectures | kSecCSCheckNestedCode | kSecCSStrictValidate), r) == errSecSuccess
    }

    static func ultima() async throws -> Pacote {
        var r = URLRequest(url: teste ?? URL(string: "https://api.github.com/repos/rfcbf/painel-agentes-claude/releases/latest")!)
        r.timeoutInterval = 20; r.cachePolicy = .reloadIgnoringLocalCacheData; r.setValue("application/vnd.github+json", forHTTPHeaderField: "Accept")
        guard let (d, h) = try? await URLSession.shared.data(for: r), (h as? HTTPURLResponse)?.statusCode == 200,
              let p = try? JSONDecoder().decode(Pacote.self, from: d) else { throw Falha.semPacote }
        return p
    }

    /// Baixa e confere. Devolve o app novo, ainda fora do lugar, numa pasta do mesmo disco.
    static func baixa(_ p: Pacote) async throws -> URL {
        let fm = FileManager.default, eu = Bundle.main.bundleURL
        guard let equipe else { throw Falha.propria }
        guard fm.isWritableFile(atPath: eu.deletingLastPathComponent().path) else { throw Falha.pasta }
        guard let a = p.assets.first(where: { $0.name == "mac.zip" }), let soma = a.digest, soma.hasPrefix("sha256:"),
              teste != nil || a.browser_download_url.absoluteString.hasPrefix(github) else { throw Falha.semPacote }
        guard let (zip, h) = try? await URLSession.shared.download(from: a.browser_download_url), (h as? HTTPURLResponse)?.statusCode == 200 else { throw Falha.semPacote }
        defer { try? fm.removeItem(at: zip) }
        let conta = SHA256.hash(data: try Data(contentsOf: zip, options: .mappedIfSafe)).map { String(format: "%02x", $0) }.joined()
        guard "sha256:" + conta == soma else { throw Falha.naoConfere }
        let pasta = try fm.url(for: .itemReplacementDirectory, in: .userDomainMask, appropriateFor: eu, create: true)
        do {
            guard Instalador.roda("/usr/bin/ditto", "-x", "-k", zip.path, pasta.path) == 0 else { throw Falha.naoConfere }
            let novo = pasta.appending(path: "Agentes do Claude.app")
            guard assinado(novo, equipe) else { throw Falha.assinatura }
            let info = NSDictionary(contentsOf: novo.appending(path: "Contents/Info.plist"))
            guard let v = info?["CFBundleVersion"] as? String, v == p.versao, maior(v, que: minha) else { throw Falha.versao }
            let s = ProcessInfo.processInfo.operatingSystemVersion
            if let pede = info?["LSMinimumSystemVersion"] as? String, maior(pede, que: "\(s.majorVersion).\(s.minorVersion).\(s.patchVersion)") { throw Falha.sistema }
            return novo
        } catch { try? fm.removeItem(at: pasta); throw error }
    }

    static func poe(_ novo: URL) throws {
        defer { try? FileManager.default.removeItem(at: novo.deletingLastPathComponent()) }
        do { _ = try FileManager.default.replaceItemAt(Bundle.main.bundleURL, withItemAt: novo) } catch { throw Falha.pasta }
    }

    /// Abre a versão que ficou no lugar desta e sai. A marca avisa a nova que a antiga ainda pode aparecer aberta.
    @MainActor static func reabre() async throws {
        UserDefaults.standard.set(Date().timeIntervalSince1970, forKey: "trocouEm")
        if ProcessInfo.processInfo.environment["XPC_SERVICE_NAME"] == ComOMac.nome {  // foi o sistema que abriu: ele mesmo reabre
            let p = Process(); p.executableURL = URL(filePath: "/bin/launchctl")
            p.arguments = ["kickstart", "-k", "gui/\(getuid())/\(ComOMac.nome)"]; try p.run()
        } else {
            let c = NSWorkspace.OpenConfiguration(); c.createsNewApplicationInstance = true; c.activates = false
            _ = try await NSWorkspace.shared.openApplication(at: Bundle.main.bundleURL, configuration: c)
            NSApp.terminate(nil)
        }
    }
    static var acabouDeTrocar: Bool { abs(Date().timeIntervalSince1970 - UserDefaults.standard.double(forKey: "trocouEm")) < 60 }
}

@MainActor final class Atualizador: ObservableObject {
    static let um = Atualizador()
    @Published var diz = ""
    @Published var ocupado = false
    /// Falso enquanto há uma janela do app aberta: a troca espera.
    var livre: () -> Bool = { true }
    private var pronto: (URL, String)?

    func liga() {
        Task {
            try? await Task.sleep(for: .seconds(30))
            while true {
                if UserDefaults.standard.object(forKey: "atualizaSozinho") as? Bool ?? true { await procura(agora: false) }
                try? await Task.sleep(for: pronto == nil ? .seconds(6 * 3600) : .seconds(60))
            }
        }
    }

    func procura(agora: Bool) async {
        guard !ocupado else { return }
        ocupado = true; defer { ocupado = false }
        do {
            if pronto == nil {
                diz = "Procurando…"
                let p = try await Troca.ultima()
                guard Troca.maior(p.versao, que: Troca.minha) else { diz = "Você já tem a versão mais nova."; return }
                diz = "Baixando a versão \(p.versao)…"
                pronto = (try await Task.detached { try await Troca.baixa(p) }.value, p.versao)
            }
            guard let (novo, v) = pronto else { return }
            guard agora || livre() else { diz = "A versão \(v) entra quando você fechar as janelas do app."; return }
            pronto = nil; try Troca.poe(novo)
            UserDefaults.standard.set(agora, forKey: "voltaAosAjustes")
            try await Troca.reabre()
        } catch { diz = error.localizedDescription }
    }
}
