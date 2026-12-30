// Agentes do Claude na barra de menus: mostra quem espera você e abre a conversa no Claude.
// Só conversa com o painel local (localhost:4777).
import AppKit
import SwiftUI
import UserNotifications

enum Desenho {
    /// Cabeça do robô só no contorno. Como modelo, o sistema pinta de branco ou preto conforme a barra.
    static func contorno(_ lado: CGFloat) -> NSImage {
        let i = NSImage(size: NSSize(width: lado, height: lado), flipped: true) { _ in
            let u = lado / 32; NSColor.black.setFill()
            func r(_ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ h: CGFloat, _ c: CGFloat) -> NSBezierPath { NSBezierPath(roundedRect: NSRect(x: x * u, y: y * u, width: w * u, height: h * u), xRadius: c * u, yRadius: c * u) }
            let p = r(4, 8, 24, 21, 9); p.append(r(7.5, 12, 17, 12.5, 5.5)); p.windingRule = .evenOdd; p.fill()
            for q in [r(11, 15, 3.6, 6.4, 1.8), r(17.4, 15, 3.6, 6.4, 1.8), r(15, 4, 2, 5, 0), r(13.4, 1, 5.2, 5.2, 2.6), r(1, 14, 2.4, 8, 1.2), r(28.6, 14, 2.4, 8, 1.2)] { q.fill() }
            return true
        }
        i.isTemplate = true; return i
    }
    static func colorido(_ n: Int, _ lado: CGFloat) -> NSImage { let i = foto("robo-\(n)").copy() as! NSImage; i.size = NSSize(width: lado, height: lado); return i }
}

final class Painelzinho: NSPanel { override var canBecomeKey: Bool { true } }

@MainActor final class Barra: NSObject, NSApplicationDelegate, NSWindowDelegate, UNUserNotificationCenterDelegate {
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    let e = Estado(), teclas = Teclas(), balao = NSPopover()
    var nota: Painelzinho?, ajustes: NSWindow?, ultimoAviso: Int?, pintado = ""
    var acoes: Acoes {
        Acoes(conversa: { [weak self] id in self?.balao.performClose(nil); self?.manda("api/abrir", ["id": id]) },
              resolvi: { [weak self] id in self?.manda("api/dispensar", ["id": id, "ativo": true]) },
              painel: { [weak self] in self?.painel() }, ajustes: { [weak self] in self?.abreAjustes() },
              encerraFoco: { [weak self] in self?.manda("api/foco", ["acao": "encerrar"]) }, religa: { [weak self] in self?.religa() },
              permite: { NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.Notifications-Settings.extension")!) },
              pinta: { [weak self] in self?.pinta() },
              pausa: { [weak self] v in self?.e.pausaAte = v ? Date().addingTimeInterval(3600) : nil })
    }

    static let chama = Notification.Name("net.renatoferraz.agentes-barra.ajustes")
    /// Só uma cópia aberta. Outra versão dá lugar a esta; a mesma versão mostra os ajustes e esta sai.
    func jaAberto() -> Bool {
        guard let eu = Bundle.main.bundleIdentifier else { return false }
        let versao = Bundle.main.infoDictionary?["CFBundleVersion"] as? String
        for o in NSRunningApplication.runningApplications(withBundleIdentifier: eu) where o.processIdentifier != getpid() {
            let dela = o.bundleURL.flatMap { NSDictionary(contentsOf: $0.appending(path: "Contents/Info.plist")) }?["CFBundleVersion"] as? String
            if dela == versao, o.bundleURL == Bundle.main.bundleURL, !Troca.acabouDeTrocar {
                DistributedNotificationCenter.default().postNotificationName(Self.chama, object: nil, userInfo: nil, deliverImmediately: true); return true
            }
            o.terminate()
        }
        return false
    }

    func applicationDidFinishLaunching(_ n: Notification) {
        if jaAberto() { exit(0) }
        DistributedNotificationCenter.default().addObserver(self, selector: #selector(reabre), name: Self.chama, object: nil)
        guard Instalador(casa: NSHomeDirectory()).prepara() else { NSApp.terminate(nil); return }
        NSApp.mainMenu = menuPrincipal()
        item.button?.imagePosition = .imageLeading; item.button?.target = self; item.button?.action = #selector(clicou)
        item.button?.sendAction(on: [.leftMouseUp, .rightMouseUp])
        balao.behavior = .transient; balao.animates = true
        teclas.faz = { [weak self] nome in nome == "nota" ? self?.anota() : self?.abreJanela() }
        teclas.liga(); pinta()
        Atualizador.um.livre = { [weak self] in self.map { !$0.balao.isShown && $0.ajustes == nil && !($0.nota?.isVisible ?? false) } ?? false }
        Atualizador.um.liga()
        if UserDefaults.standard.bool(forKey: "voltaAosAjustes") { UserDefaults.standard.removeObject(forKey: "voltaAosAjustes"); abreAjustes() }
        let central = UNUserNotificationCenter.current(); central.delegate = self
        Task { _ = try? await central.requestAuthorization(options: [.alert, .sound]) }
        Task { while true { await atualiza(); await avisa(); try? await Task.sleep(for: .seconds(5)) } }
    }

    /// Sem menu, copiar e colar não funcionam nos campos de texto.
    func menuPrincipal() -> NSMenu {
        let m = NSMenu()
        func sub(_ nome: String, _ itens: [(String, Selector, String)]) {
            let i = NSMenuItem(), s = NSMenu(title: nome); itens.forEach { s.addItem(withTitle: $0.0, action: $0.1, keyEquivalent: $0.2) }; i.submenu = s; m.addItem(i)
        }
        sub("Agentes do Claude", [("Ajustes…", #selector(abreAjustes), ","), ("Fechar o app", #selector(NSApplication.terminate(_:)), "q")])
        sub("Editar", [("Desfazer", Selector(("undo:")), "z"), ("Recortar", #selector(NSText.cut(_:)), "x"), ("Copiar", #selector(NSText.copy(_:)), "c"), ("Colar", #selector(NSText.paste(_:)), "v"), ("Selecionar tudo", #selector(NSText.selectAll(_:)), "a")])
        sub("Janela", [("Fechar", #selector(NSWindow.performClose(_:)), "w")])
        return m
    }

    @objc func clicou() {
        guard let ev = NSApp.currentEvent, ev.type == .rightMouseUp || ev.modifierFlags.contains(.control) else { abreJanela(); return }
        balao.performClose(nil)
        let m = NSMenu()
        for (nome, faz) in [("Abrir o painel", #selector(painel)), ("Anotar para depois…", #selector(anota)), ("Ajustes…", #selector(abreAjustes))] { m.addItem(withTitle: nome, action: faz, keyEquivalent: "").target = self }
        m.addItem(.separator()); m.addItem(withTitle: "Fechar o app", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "")
        item.menu = m; item.button?.performClick(nil); item.menu = nil
    }

    func abreJanela() {
        if balao.isShown { balao.performClose(nil); return }
        guard let b = item.button else { return }
        let teto = max(180, (b.window?.screen?.visibleFrame.height ?? 800) - 440)
        let h = NSHostingController(rootView: Janela(e: e, acoes: acoes, tetoLista: teto)); h.sizingOptions = .preferredContentSize
        balao.contentViewController = h
        balao.show(relativeTo: b.bounds, of: b, preferredEdge: .minY)
        balao.contentViewController?.view.window?.makeKey()
        Task { await atualiza() }
    }

    @objc func abreAjustes() {
        balao.performClose(nil)
        if ajustes == nil {
            let w = NSWindow(contentViewController: Abas.faz(e, acoes, teclas))
            w.styleMask = [.titled, .closable, .miniaturizable]; w.toolbarStyle = .preference; w.isReleasedWhenClosed = false; w.delegate = self; w.center(); ajustes = w
        }
        NSApp.activate(ignoringOtherApps: true); ajustes?.makeKeyAndOrderFront(nil)
    }
    func windowWillClose(_ n: Notification) { ajustes = nil }
    /// Abrir o app de novo mostra os ajustes: serve quando o ícone não coube na barra.
    func applicationShouldHandleReopen(_ a: NSApplication, hasVisibleWindows v: Bool) -> Bool { reabre(); return false }
    /// O macOS também manda "abrir de novo" quando se clica em uma notificação, antes ou depois do clique em si.
    /// Por isso espera um instante e só mostra os ajustes se nenhum clique em notificação chegou.
    private var cliqueNoAviso = Date.distantPast
    @objc func reabre() {
        Task {
            try? await Task.sleep(for: .milliseconds(700))
            if Date().timeIntervalSince(cliqueNoAviso) > 3 { abreAjustes() }
        }
    }

    @objc func anota() {
        balao.performClose(nil)
        if let nota, nota.isVisible { fechaNota(); return }
        let p = Painelzinho(contentRect: .zero, styleMask: [.titled, .fullSizeContentView, .nonactivatingPanel], backing: .buffered, defer: false)
        p.titleVisibility = .hidden; p.titlebarAppearsTransparent = true; p.isMovableByWindowBackground = true
        p.level = .floating; p.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]; p.isReleasedWhenClosed = false
        p.contentViewController = NSHostingController(rootView: Nota(projetos: e.quadro?.projetos ?? []) { [weak self] in self?.fechaNota() })
        p.setContentSize(p.contentViewController!.view.fittingSize)
        let tela = NSScreen.screens.first { $0.frame.contains(NSEvent.mouseLocation) } ?? NSScreen.main
        if let v = tela?.visibleFrame { p.setFrameOrigin(NSPoint(x: v.midX - p.frame.width / 2, y: v.minY + v.height * 0.62)) }
        nota = p; p.makeKeyAndOrderFront(nil)
    }
    func fechaNota() { nota?.orderOut(nil); nota = nil }

    func manda(_ caminho: String, _ corpo: [String: Any]) { Task { if !(await enviar(caminho, corpo)) { NSSound.beep() }; await atualiza() } }
    @objc func painel() { balao.performClose(nil); NSWorkspace.shared.open(base) }
    func religa() {
        let p = Process(); p.executableURL = URL(filePath: "/bin/launchctl")
        p.arguments = ["kickstart", "gui/\(getuid())/\(servico)"]; try? p.run()
    }

    func atualiza() async {
        do { e.quadro = try await buscar().0; e.falhas = 0 } catch { e.falhas += 1; if e.falhas >= 3 { e.quadro = nil } }
        if let p = e.pausaAte, p < Date() { e.pausaAte = nil }
        pinta()
    }

    func pinta() {
        let q = e.quadro, n = q?.esperando.count ?? 0, t = q?.travados ?? 0, u = UserDefaults.standard
        let fixo = u.object(forKey: "robo") as? Int ?? -1, n9 = fixo >= 0 ? fixo : q?.esperando.first?.robo ?? 4, branco = u.string(forKey: "cor") == "branco"
        var texto = ""
        switch Conta(rawValue: u.string(forKey: "conta") ?? "") ?? .esperando {
        case .esperando: texto = n > 0 ? "\(n)" : t > 0 ? "?" : ""
        case .trabalhando: if let c = q?.trabalhando.count, c > 0 { texto = "\(c)" }
        case .cinco: if let l = q?.limites.first(where: { $0.id == "5 horas" }) { texto = "\(l.pct)%" }
        case .nada: break
        }
        let fala = q == nil ? "Painel desligado" : n > 0 ? "\(n) esperando você" : t > 0 ? "\(t) pode estar travado" : "Nada espera você"
        let chave = "\(branco)|\(n9)|\(texto)|\(q == nil)|\(fala)"
        guard chave != pintado, let b = item.button else { return }
        pintado = chave
        b.image = branco ? Desenho.contorno(18) : Desenho.colorido(n9, 20); b.title = texto.isEmpty ? "" : " " + texto
        b.alphaValue = q == nil ? 0.45 : 1; b.toolTip = "Agentes do Claude: \(fala)"; b.setAccessibilityLabel("Agentes do Claude, \(fala)")
    }

    /// Mostra os avisos que o painel registrou desde a última leitura. Quem decide o que é aviso é o servidor.
    func avisa() async {
        let central = UNUserNotificationCenter.current()
        switch await central.notificationSettings().authorizationStatus {
        case .authorized, .provisional: e.permissao = "ok"
        case .denied: e.permissao = "negado"
        default: e.permissao = "pendente"
        }
        var busca = [URLQueryItem(name: "permissao", value: e.permissao)]
        if let ultimoAviso { busca.append(.init(name: "depois", value: String(ultimoAviso))) }
        var r = URLRequest(url: base.appending(path: "api/avisos").appending(queryItems: busca)); r.timeoutInterval = 8
        r.cachePolicy = .reloadIgnoringLocalCacheData
        guard let (dados, _) = try? await URLSession.shared.data(for: r),
              let resposta = try? JSONDecoder().decode(Avisos.self, from: dados) else { return }
        ultimoAviso = resposta.ultimo
        let naFrente = NSWorkspace.shared.frontmostApplication?.bundleIdentifier == "com.anthropic.claudefordesktop"
        let som = UserDefaults.standard.object(forKey: "som") as? Bool ?? true
        for a in resposta.avisos where e.pausaAte == nil && !(naFrente && a.sessao == resposta.na_tela) {  // já está olhando para ela
            let c = UNMutableNotificationContent()
            c.title = a.titulo; c.body = a.texto; c.userInfo = ["sessao": a.sessao, "tipo": a.tipo]
            if !a.sessao.isEmpty { c.subtitle = a.projeto == "Sem projeto" ? "Avulsa" : a.projeto }
            if som, a.tipo != "terminou" { c.sound = .default }
            if let imagem = anexo(e.quadro?.robos[a.sessao] ?? 4) { c.attachments = [imagem] }
            try? await central.add(UNNotificationRequest(identifier: a.sessao.isEmpty ? "painel-\(a.id)" : a.sessao, content: c, trigger: nil))
        }
        guard let quadro = e.quadro else { return }
        let pendentes = Set(quadro.esperando.map(\.id))  // resolveu: o aviso sai da Central
        let velhos = await central.deliveredNotifications().map(\.request)
            .filter { $0.content.userInfo["tipo"] as? String == "precisa" && !pendentes.contains($0.identifier) }
        central.removeDeliveredNotifications(withIdentifiers: velhos.map(\.identifier))
    }

    /// O sistema move o arquivo do anexo, por isso vai uma cópia.
    func anexo(_ n: Int) -> UNNotificationAttachment? {
        guard let origem = Bundle.main.url(forResource: "robo-\(n)", withExtension: "png") else { return nil }
        let copia = FileManager.default.temporaryDirectory.appending(path: "robo-\(UUID().uuidString).png")
        try? FileManager.default.copyItem(at: origem, to: copia)
        return try? UNNotificationAttachment(identifier: "robo", url: copia)
    }

    nonisolated func userNotificationCenter(_ c: UNUserNotificationCenter, willPresent n: UNNotification) async -> UNNotificationPresentationOptions {
        [.banner, .list, .sound]
    }
    nonisolated func userNotificationCenter(_ c: UNUserNotificationCenter, didReceive r: UNNotificationResponse) async {
        let sessao = r.notification.request.content.userInfo["sessao"] as? String ?? ""
        await MainActor.run { cliqueNoAviso = Date() }
        if sessao.isEmpty { await MainActor.run { painel() } } else { _ = await enviar("api/abrir", ["id": sessao]) }
    }
}

/// Conferência: desenha as janelas fora da tela, com dados inventados.
@MainActor func fotografa(_ pasta: String) {
    try? FileManager.default.createDirectory(atPath: pasta, withIntermediateDirectories: true)
    let ms = Date().timeIntervalSince1970 * 1000
    func s(_ n: Int, _ pj: String, _ t: String, _ est: String, _ pede: String, _ motivo: String? = nil) -> [String: Any] {
        var d: [String: Any] = ["id": "local_\(n)", "titulo": t, "projeto": pj, "estado": est, "pede": pede, "detalhe": "", "desde": ms - Double(n) * 1_500_000, "sinal": ms, "passos": [["txt": "Rodando os testes"]]]
        if let motivo { d["motivo"] = motivo }
        if n == 4 { d["plano"] = ["itens": [["t": "Ler", "s": "feito"], ["t": "Montar a tela de ajustes e testar", "s": "agora"], ["t": "Publicar", "s": "falta"]]] }
        if n == 5 { d["sinal"] = ms - 1_500_000 }
        return d
    }
    let j: [String: Any] = ["itens": [s(1, "LojaVirtual", "Enviar a versão nova para a loja", "esperando", "Posso enviar a versão 2.4 para revisão da Apple?"), s(2, "Sem projeto", "Resumo das reuniões", "esperando", "O resumo ficou pronto. Quer que eu mande por e-mail para a equipe ainda hoje ou só na segunda-feira?"), s(4, "AppReceitas", "Corrigir o cálculo de calorias do almoço", "trabalhando", ""), s(5, "api-pagamentos", "Criar feriados para Android", "trabalhando", ""), s(6, "Blog", "Atualizar as dependências", "trabalhando", "")],
        "gasto_dias": [389.9], "cfg": ["moeda": "BRL", "cotacao": "oficial"], "dolar": ["venda": 5.6], "robos": ["LojaVirtual": 1, "AppReceitas": 2, "api-pagamentos": 5, "Blog": 7], "avulsas": [:] as [String: Int],
        "limites": ["cinco": ["pct": 42, "zera": ms + 7_200_000, "virou": false], "semana": ["pct": 86, "zera": ms + 259_200_000, "virou": false]]]
    let cheio = Estado(), vazio = Estado(), desligado = Estado(); desligado.falhas = 3
    cheio.quadro = Quadro(try! JSONDecoder().decode(Dados.self, from: JSONSerialization.data(withJSONObject: j)))
    var k = j; k["itens"] = [[String: Any]](); vazio.quadro = Quadro(try! JSONDecoder().decode(Dados.self, from: JSONSerialization.data(withJSONObject: k)))
    let t = Teclas(), a = Acoes()
    let telas: [(String, AnyView, CGFloat?)] = [("janela", AnyView(Janela(e: cheio, acoes: a)), nil), ("vazia", AnyView(Janela(e: vazio, acoes: a)), nil), ("desligada", AnyView(Janela(e: desligado, acoes: a)), nil), ("nota", AnyView(Nota(projetos: []) {}), nil),
        ("geral", AnyView(Geral(acoes: a)), 390), ("icone", AnyView(Aparencia(acoes: a)), 470), ("najanela", AnyView(NaJanela()), 240), ("avisos", AnyView(DosAvisos(e: cheio, acoes: a)), 260), ("atalhos", AnyView(DosAtalhos(teclas: t)), 180)]
    for escuro in [false, true] {
        for (nome, v, alto) in telas {
            let h = NSHostingView(rootView: AnyView(v.frame(width: alto == nil ? nil : 520, height: alto).tint(.folha).background(Color(nsColor: .windowBackgroundColor))))
            let w = NSWindow(contentRect: NSRect(x: -5000, y: -5000, width: 600, height: 800), styleMask: .borderless, backing: .buffered, defer: false)
            w.appearance = NSAppearance(named: escuro ? .darkAqua : .aqua); w.contentView = h; w.orderFrontRegardless()
            for _ in 0..<3 { RunLoop.main.run(until: Date().addingTimeInterval(0.1)); w.setContentSize(h.fittingSize) }
            RunLoop.main.run(until: Date().addingTimeInterval(0.1))
            if let r = h.bitmapImageRepForCachingDisplay(in: h.bounds) { h.cacheDisplay(in: h.bounds, to: r); try? r.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: "\(pasta)/\(escuro ? "escuro" : "claro")-\(nome).png")) }
            w.orderOut(nil)
        }
    }
}

let args = CommandLine.arguments
if args.contains("--teste") {
    let pronto = DispatchSemaphore(value: 0)
    Task.detached {
        do {
            let q = try await buscar().0
            for (n, l) in [("ESPERANDO", q.esperando), ("TRABALHANDO", q.trabalhando)] {
                print(n); l.forEach { print("  [\($0.robo)]", corta($0.titulo, 52), "|", corta($0.texto, 60), $0.alerta ? "(!)" : "") }
            }
            print("GASTO", q.gasto, "LIMITES", q.limites.map { "\($0.id) \($0.pct)% \($0.zera)" }); print("PROJETOS", q.projetos.prefix(6).joined(separator: ", "))
        } catch { print("ERRO", error) }
        pronto.signal()
    }
    pronto.wait(); exit(0)
}
if let k = args.firstIndex(of: "--instalar-em"), args.count > k + 1 { // teste: só copia os arquivos
    let i = Instalador(casa: args[k + 1])
    do { print("falta", i.falta); try i.copia(); print("depois", i.falta); exit(0) } catch { print("ERRO", error); exit(1) }
}
if args.contains("--atualizar") { // teste: procura, confere e troca, sem abrir nem reabrir
    let pronto = DispatchSemaphore(value: 0)
    Task.detached {
        do {
            let p = try await Troca.ultima()
            if Troca.maior(p.versao, que: Troca.minha) { try Troca.poe(try await Troca.baixa(p)); print("trocou por", p.versao) } else { print("já é a mais nova") }
        } catch { print("não trocou:", error.localizedDescription) }
        pronto.signal()
    }
    pronto.wait(); exit(0)
}
let app = NSApplication.shared
if let k = args.firstIndex(of: "--fotos"), args.count > k + 1 {
    app.setActivationPolicy(.accessory); MainActor.assumeIsolated { fotografa(args[k + 1]) }; exit(0)
}
let barra = MainActor.assumeIsolated { Barra() }
app.delegate = barra
app.setActivationPolicy(.accessory)
app.run()
