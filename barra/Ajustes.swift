// A janela de ajustes do app. Os do painel (tema, moeda, robôs) continuam nele.
import SwiftUI

enum Conta: String, CaseIterable { case esperando, trabalhando, cinco, nada
    var nome: String { ["Quem espera você", "Quem trabalha", "Uso das 5 horas", "Nada"][Self.allCases.firstIndex(of: self)!] }
}

struct Geral: View {
    let acoes: Acoes
    @State private var liga = ComOMac.ligado
    @AppStorage("atualizaSozinho") private var sozinho = true
    @ObservedObject private var novo = Atualizador.um
    var body: some View {
        Form {
            Section {
                Toggle("Abrir ao iniciar o Mac", isOn: $liga).onChange(of: liga) { ComOMac.ligado = liga }
            } footer: { Text("O painel continua ligado em segundo plano nos dois casos.").foregroundStyle(.secondary) }
            Section {
                LabeledContent("Tema, moeda e robôs") { Button("Abrir no painel", action: acoes.painel) }
            }
            Section {
                Toggle("Atualizar sozinho", isOn: $sozinho)
                LabeledContent("Versão \(Troca.minha)") { Button("Procurar agora") { Task { await novo.procura(agora: true) } }.disabled(novo.ocupado) }
            } footer: { Text(novo.diz.isEmpty ? "Procura no GitHub a cada 6 horas e troca quando não há janela do app aberta." : novo.diz).foregroundStyle(.secondary) }
            Section { Button("Fechar o app", role: .destructive) { NSApp.terminate(nil) } }
        }.formStyle(.grouped)
    }
}

struct Aparencia: View {
    let acoes: Acoes
    @AppStorage("cor") private var cor = "colorido"
    @AppStorage("robo") private var robo = -1
    @AppStorage("conta") private var conta = Conta.esperando
    @AppStorage("anima") private var anima = true
    var body: some View {
        Form {
            Section("Cor") {
                HStack(spacing: 12) { opcao("colorido", "Colorido"); opcao("branco", "Branco") }.frame(maxWidth: .infinity).padding(.vertical, 4)
                if cor == "branco" { Text("Fica escuro quando a barra de menus é clara.").font(.callout).foregroundStyle(.secondary) }
            }
            if cor == "colorido" {
                Section {
                    LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 8), count: 6), spacing: 8) {
                        ForEach(-1..<10, id: \.self) { n in
                            Button { robo = n; acoes.pinta() } label: {
                                Group { if n < 0 { Image(systemName: "sparkles").font(.title2).frame(height: 38) } else { Image(nsImage: foto("robo-\(n)")).resizable().scaledToFit().frame(height: 38) } }
                                    .frame(maxWidth: .infinity).padding(6).background(robo == n ? Color.folha.opacity(0.28) : .clear, in: .rect(cornerRadius: 10))
                                    .overlay { RoundedRectangle(cornerRadius: 10).strokeBorder(robo == n ? Color.folha : .clear, lineWidth: 2) }.contentShape(.rect)
                            }.buttonStyle(.plain).help(n < 0 ? "Automático" : "Robô \(n + 1)").accessibilityLabel(n < 0 ? "Automático" : "Robô \(n + 1)").accessibilityAddTraits(robo == n ? .isSelected : [])
                        }
                    }
                } header: { Text("Robô") } footer: { Text(robo < 0 ? "Automático: aparece o robô de quem está esperando você." : "Sempre este robô.").foregroundStyle(.secondary) }
            }
            Section {
                Picker("Número ao lado", selection: $conta) { ForEach(Conta.allCases, id: \.self) { Text($0.nome).tag($0) } }.onChange(of: conta) { acoes.pinta() }
                Toggle("Robôs em movimento", isOn: $anima)
            }
        }.formStyle(.grouped)
    }
    private func opcao(_ v: String, _ nome: String) -> some View {
        Button { cor = v; acoes.pinta() } label: {
            VStack(spacing: 8) {
                HStack(spacing: 5) {
                    if v == "branco" { Image(nsImage: Desenho.contorno(22)).foregroundStyle(.white) } else { Image(nsImage: foto("robo-\(robo < 0 ? 1 : robo)")).resizable().frame(width: 24, height: 24) }
                    Text("3").font(.body.weight(.medium)).foregroundStyle(.white)
                }.frame(width: 130, height: 34).background(LinearGradient(colors: [.indigo, .teal], startPoint: .leading, endPoint: .trailing), in: .rect(cornerRadius: 8))
                Text(nome).fontWeight(cor == v ? .semibold : .regular)
            }.padding(10).background(cor == v ? Color.folha.opacity(0.2) : .clear, in: .rect(cornerRadius: 12))
                .overlay { RoundedRectangle(cornerRadius: 12).strokeBorder(cor == v ? Color.folha : .clear, lineWidth: 2) }.contentShape(.rect)
        }.buttonStyle(.plain).accessibilityLabel(nome).accessibilityAddTraits(cor == v ? .isSelected : [])
    }
}

struct NaJanela: View {
    @AppStorage("mostraLimites") private var limites = true
    @AppStorage("mostraGasto") private var gasto = true
    @AppStorage("mostraTrabalhando") private var trabalhando = true
    @AppStorage("mostraNota") private var nota = true
    var body: some View {
        Form {
            Section("Mostrar ao clicar no ícone") {
                Toggle("Limites do plano", isOn: $limites)
                Toggle("Gasto de hoje", isOn: $gasto)
                Toggle("Quem está trabalhando", isOn: $trabalhando)
                Toggle("Campo para anotar", isOn: $nota)
            }
        }.formStyle(.grouped)
    }
}

struct DosAvisos: View {
    @ObservedObject var e: Estado
    let acoes: Acoes
    @AppStorage("som") private var som = true
    @State private var precisa = true
    @State private var fim = true
    @State private var falhou = false
    var body: some View {
        Form {
            if e.permissao == "negado" {
                Section { LabeledContent("O Mac está bloqueando os avisos") { Button("Permitir", action: acoes.permite) } }
            }
            Section {
                Toggle("Avisar quando precisarem de você", isOn: Binding { precisa } set: { v in precisa = v; muda("mac", v) { precisa = !v } })
                Toggle("Avisar quando terminarem", isOn: Binding { fim } set: { v in fim = v; muda("macTer", v) { fim = !v } }).disabled(!precisa)
                Toggle("Tocar som", isOn: $som).disabled(!precisa)
                if falhou { Text("O painel não respondeu. Tente de novo.").foregroundStyle(Color.chama) }
            }
            Section {
                LabeledContent(e.pausaAte.map { "Pausados até \($0.formatted(.dateTime.hour().minute()))" } ?? "Silêncio por uma hora") {
                    Button(e.pausaAte == nil ? "Pausar" : "Voltar a avisar") { acoes.pausa(e.pausaAte == nil) }
                }
                LabeledContent("Ver como fica") { Button("Mandar um teste") { Task { falhou = !(await enviar("api/foco", ["acao": "teste"])) } }.disabled(!precisa || e.pausaAte != nil) }
            }
        }.formStyle(.grouped).onAppear { precisa = e.quadro?.avisaMac ?? true; fim = e.quadro?.avisaFim ?? true }
    }
    private func muda(_ chave: String, _ v: Bool, _ volta: @escaping () -> Void) {
        Task { falhou = !(await mudaNoPainel(chave, v)); if falhou { volta() } }
    }
}

struct DosAtalhos: View {
    let teclas: Teclas
    var body: some View {
        Form {
            Section {
                LabeledContent("Anotar para depois") { Gravador(nome: "nota", teclas: teclas) }
                LabeledContent("Abrir a janela") { Gravador(nome: "janela", teclas: teclas) }
            } footer: { Text("Funcionam em qualquer programa. Clique no botão e digite o atalho novo.").foregroundStyle(.secondary) }
        }.formStyle(.grouped)
    }
}

@MainActor enum Abas {
    static func faz(_ e: Estado, _ acoes: Acoes, _ teclas: Teclas) -> NSTabViewController {
        let abas = NSTabViewController(); abas.tabStyle = .toolbar
        func aba(_ nome: String, _ icone: String, _ alto: CGFloat, _ v: some View) {
            let h = NSHostingController(rootView: v.frame(width: 520, height: alto).tint(.folha)); h.sizingOptions = .preferredContentSize; h.title = nome
            let i = NSTabViewItem(viewController: h); i.label = nome; i.image = NSImage(systemSymbolName: icone, accessibilityDescription: nome); abas.addTabViewItem(i)
        }
        aba("Geral", "gearshape", 390, Geral(acoes: acoes)); aba("Ícone", "face.smiling", 500, Aparencia(acoes: acoes)); aba("Janela", "macwindow", 240, NaJanela())
        aba("Avisos", "bell", 260, DosAvisos(e: e, acoes: acoes)); aba("Atalhos", "keyboard", 180, DosAtalhos(teclas: teclas))
        return abas
    }
}
