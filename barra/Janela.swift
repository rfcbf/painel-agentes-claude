// A janela que abre ao clicar no ícone.
import SwiftUI

@MainActor final class Estado: ObservableObject {
    @Published var quadro: Quadro?
    @Published var falhas = 0
    @Published var permissao = "pendente"
    @Published var pausaAte: Date?
}

/// O que as janelas podem pedir ao app.
@MainActor struct Acoes {
    var conversa: (String) -> Void = { _ in }, resolvi: (String) -> Void = { _ in }
    var painel: () -> Void = {}, ajustes: () -> Void = {}, encerraFoco: () -> Void = {}, religa: () -> Void = {}, permite: () -> Void = {}, pinta: () -> Void = {}
    var pausa: (Bool) -> Void = { _ in }
}

extension Color {
    static let folha = Color(red: 0.40, green: 0.72, blue: 0.13)
    static let chama = Color(nsColor: NSColor(name: nil) { $0.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
        ? NSColor(red: 1, green: 0.62, blue: 0.40, alpha: 1) : NSColor(red: 0.74, green: 0.26, blue: 0.03, alpha: 1) })
}

struct Robo: View {
    let n: Int, acena: Bool, alto: CGFloat
    var vivo = false
    @Environment(\.accessibilityReduceMotion) private var parado
    @AppStorage("anima") private var anima = true
    @State private var sobe = false
    var body: some View {
        Image(nsImage: foto((acena ? "a-" : "g-") + "\(n)")).resizable().interpolation(.high).scaledToFit().frame(height: alto)
            .offset(y: sobe ? -3 : 0).accessibilityHidden(true)
            .onAppear { if vivo, anima, !parado { withAnimation(.easeInOut(duration: 1.5).repeatForever(autoreverses: true)) { sobe = true } } }
    }
}

struct Barrinha: View {
    let parte: Double
    var cor = Color.folha
    var body: some View {
        GeometryReader { g in
            Capsule().fill(.quaternary).overlay(alignment: .leading) { Capsule().fill(cor).frame(width: max(5, g.size.width * min(1, max(0, parte)))) }
        }.frame(height: 5).accessibilityHidden(true)
    }
}

struct Cartao: View {
    let l: Quadro.Linha, acoes: Acoes
    @State private var dentro = false
    private var espera: Bool { l.alerta && l.feito == nil && !l.texto.hasPrefix("Sem novidade") }
    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Robo(n: l.robo, acena: espera, alto: 50).frame(width: 40)
            VStack(alignment: .leading, spacing: 2) {
                Text(l.titulo).font(.body.weight(.semibold)).lineLimit(1).padding(.trailing, dentro && l.livre ? 28 : 0)
                Text("\(l.onde) · \(l.quando)").font(.callout).foregroundStyle(.secondary).lineLimit(1)
                if !l.texto.isEmpty {
                    Text(l.texto.replacingOccurrences(of: "\n", with: " ")).font(.callout).lineLimit(espera ? 2 : 1)
                        .foregroundStyle(l.alerta && !espera ? Color.chama : .primary).padding(.top, 1)
                }
                if let f = l.feito { Barrinha(parte: f).padding(.top, 5) }
            }
            Spacer(minLength: 0)
        }
        .padding(8).contentShape(.rect(cornerRadius: 12))
        .background(dentro ? AnyShapeStyle(.quaternary.opacity(0.7)) : AnyShapeStyle(.clear), in: .rect(cornerRadius: 12))
        .overlay {
            Button { acoes.conversa(l.id) } label: { Color.clear.contentShape(.rect) }.buttonStyle(.plain)
                .accessibilityLabel("\(l.titulo), \(l.onde), \(l.texto)").accessibilityHint("Abre a conversa no Claude")
        }
        .overlay(alignment: .topTrailing) {
            if l.livre {
                Button("Já resolvi", systemImage: "checkmark") { acoes.resolvi(l.id) }.labelStyle(.iconOnly).buttonStyle(.borderedProminent)
                    .buttonBorderShape(.circle).controlSize(.small).help("Já resolvi").padding(8).opacity(dentro ? 1 : 0)
            }
        }
        .onHover { dentro = $0 }
        .contextMenu {
            Button("Abrir no Claude") { acoes.conversa(l.id) }
            if l.livre { Button("Já resolvi") { acoes.resolvi(l.id) } }
        }
    }
}

struct Janela: View {
    @ObservedObject var e: Estado
    let acoes: Acoes
    var tetoLista: CGFloat = 400
    @AppStorage("mostraLimites") private var mostraLimites = true
    @AppStorage("mostraGasto") private var mostraGasto = true
    @AppStorage("mostraTrabalhando") private var mostraTrabalhando = true
    @AppStorage("mostraNota") private var mostraNota = true
    @State private var todos = false
    @State private var alto: CGFloat = 10

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            topo
            if let q = e.quadro {
                if let f = q.foco {
                    faixa(f, "scope", "Encerrar", acoes.encerraFoco)
                } else if let p = e.pausaAte {
                    faixa("Avisos pausados até \(p.formatted(.dateTime.hour().minute()))", "bell.slash", "Voltar") { acoes.pausa(false) }
                } else if e.permissao == "negado" { faixa("Os avisos estão bloqueados", "bell.slash", "Permitir", acoes.permite) }
                if mostraLimites, !q.limites.isEmpty { limites(q.limites) }
                lista(q)
                if mostraNota { Rapida(projetos: q.projetos).padding(.horizontal, 14).padding(.top, 8) }
                Button(action: acoes.painel) { Text("Abrir o painel").fontWeight(.semibold).frame(maxWidth: .infinity) }
                    .controlSize(.large).buttonStyle(.bordered).padding(14)
            }
        }
        .frame(width: 380).tint(.folha)
    }

    private var topo: some View {
        let q = e.quadro, primeiro = q?.esperando.first ?? q?.trabalhando.first
        return HStack(alignment: .center, spacing: 12) {
            Robo(n: primeiro?.robo ?? 4, acena: !(q?.esperando.isEmpty ?? true), alto: 88, vivo: true)
            VStack(alignment: .leading, spacing: 3) {
                if let q {
                    Text(q.frase).font(.title2.bold()).fixedSize(horizontal: false, vertical: true)
                    Text(q.subfrase).foregroundStyle(.secondary)
                    if mostraGasto { Text("\(q.gasto) hoje").monospacedDigit() }
                } else {
                    Text(e.falhas > 0 ? "O painel está desligado" : "Abrindo…").font(.title2.bold())
                    if e.falhas > 0 { Button("Ligar o painel", action: acoes.religa).padding(.top, 4) }
                }
            }
            Spacer(minLength: 0)
            Button("Ajustes", systemImage: "gearshape", action: acoes.ajustes).labelStyle(.iconOnly).buttonStyle(.borderless)
                .imageScale(.large).tint(.secondary).foregroundStyle(.secondary).help("Ajustes").frame(maxHeight: .infinity, alignment: .top)
        }
        .fixedSize(horizontal: false, vertical: true).padding(.init(top: 16, leading: 16, bottom: 12, trailing: 14))
    }

    private func faixa(_ texto: String, _ icone: String, _ botao: String, _ faz: @escaping () -> Void) -> some View {
        HStack { Label(texto, systemImage: icone).lineLimit(1); Spacer(); Button(botao, action: faz).controlSize(.small) }
            .padding(.horizontal, 12).padding(.vertical, 8).background(.quaternary.opacity(0.6), in: .rect(cornerRadius: 12)).padding(.horizontal, 14).padding(.bottom, 8)
    }

    private func limites(_ ls: [Quadro.Limite]) -> some View {
        HStack(spacing: 18) {
            ForEach(ls) { l in
                VStack(alignment: .leading, spacing: 5) {
                    HStack { Text(l.id).foregroundStyle(.secondary); Spacer(); Text("\(l.pct)%").fontWeight(.semibold).monospacedDigit() }
                    Barrinha(parte: Double(l.pct) / 100, cor: l.pct >= 80 ? .chama : .folha)
                    Text(l.zera).font(.caption).foregroundStyle(.secondary)
                }.accessibilityElement(children: .combine)
            }
        }
        .font(.callout).padding(12).background(.quaternary.opacity(0.45), in: .rect(cornerRadius: 14)).padding(.horizontal, 14)
    }

    @ViewBuilder private func lista(_ q: Quadro) -> some View {
        let max = todos ? 60 : 4, sobra = Swift.max(0, q.esperando.count - max) + (mostraTrabalhando ? Swift.max(0, q.trabalhando.count - max) : 0)
        if !q.esperando.isEmpty || mostraTrabalhando && !q.trabalhando.isEmpty {
            ScrollView {
                VStack(alignment: .leading, spacing: 2) {
                    secao("Esperando você", q.esperando, max)
                    if mostraTrabalhando { secao("Trabalhando", q.trabalhando, max) }
                    if sobra > 0 { Button("Mostrar mais \(sobra)") { todos = true }.buttonStyle(.borderless).padding(.leading, 60).padding(.vertical, 6) }
                }
                .padding(.horizontal, 8).onGeometryChange(for: CGFloat.self) { $0.size.height } action: { alto = $0 }
            }
            .scrollBounceBehavior(.basedOnSize).frame(height: min(alto, tetoLista))
        }
    }

    @ViewBuilder private func secao(_ nome: String, _ linhas: [Quadro.Linha], _ max: Int) -> some View {
        if !linhas.isEmpty {
            HStack { Text(nome).fontWeight(.semibold); Text("\(linhas.count)").foregroundStyle(.secondary).monospacedDigit() }
                .padding(.leading, 8).padding(.top, 12).padding(.bottom, 2).accessibilityAddTraits(.isHeader)
            ForEach(linhas.prefix(max)) { Cartao(l: $0, acoes: acoes) }
        }
    }
}

/// Anotar para depois sem sair da janela.
struct Rapida: View {
    let projetos: [String]
    @AppStorage("rascunhoRapido") private var texto = ""
    @AppStorage("projeto") private var projeto = "Sem projeto"
    @State private var enviando = false
    @State private var fala = ""
    private var vazio: Bool { texto.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            TextField(fala.isEmpty ? "Anotar para depois…" : fala, text: $texto, axis: .vertical).textFieldStyle(.plain).lineLimit(1...4).onSubmit(guarda)
                .accessibilityLabel("Anotar para depois")
            if !vazio {
                HStack {
                    EscolheProjeto(projetos: projetos, projeto: $projeto)
                    Spacer()
                    Button("Pôr na fila", action: guarda).buttonStyle(.borderedProminent).disabled(enviando)
                }
            }
        }.padding(11).background(.quaternary.opacity(0.45), in: .rect(cornerRadius: 12))
    }
    private func guarda() {
        guard !vazio, !enviando else { return }
        enviando = true
        Task {
            let ok = await enviar("api/fila", ["acao": "nova", "projeto": projetos.contains(projeto) ? projeto : "Sem projeto", "texto": texto])
            enviando = false
            if ok { texto = ""; fala = "Anotado na fila" } else { NSSound.beep() }
        }
    }
}

/// Lista com busca: os projetos vêm do painel e podem ser muitos.
struct EscolheProjeto: View {
    let projetos: [String]
    @Binding var projeto: String
    @State private var aberto = false
    @State private var busca = ""
    private var atual: String { projetos.contains(projeto) ? projeto : "Sem projeto" }
    private var achados: [String] { (["Sem projeto"] + projetos).filter { busca.isEmpty || $0.localizedStandardContains(busca) } }
    var body: some View {
        Button { busca = ""; aberto = true } label: { HStack(spacing: 5) { Text(atual).lineLimit(1); Image(systemName: "chevron.up.chevron.down").imageScale(.small) } }
            .accessibilityLabel("Projeto: \(atual)")
            .popover(isPresented: $aberto, arrowEdge: .bottom) {
                VStack(spacing: 0) {
                    TextField("Buscar projeto", text: $busca).textFieldStyle(.roundedBorder).padding(10)
                        .onSubmit { if let p = achados.first { projeto = p; aberto = false } }
                    List(achados, id: \.self) { p in
                        Button { projeto = p; aberto = false } label: {
                            HStack { Text(p); Spacer(); if p == atual { Image(systemName: "checkmark") } }.contentShape(.rect)
                        }.buttonStyle(.plain).accessibilityAddTraits(p == atual ? .isSelected : [])
                    }.listStyle(.plain).scrollContentBackground(.hidden)
                }.frame(width: 240, height: 280)
            }
    }
}

/// A nota do atalho: abre por cima de qualquer programa.
struct Nota: View {
    let projetos: [String]
    let fechar: () -> Void
    @AppStorage("rascunho") private var texto = ""
    @AppStorage("projeto") private var projeto = "Sem projeto"
    @State private var estado = Passo.escrevendo
    @FocusState private var foco: Bool
    enum Passo { case escrevendo, enviando, pronto, falhou }
    var body: some View {
        HStack(alignment: .top, spacing: 14) {
            Robo(n: 4, acena: estado == .pronto, alto: 84, vivo: true)
            VStack(alignment: .leading, spacing: 12) {
                TextField("O que você quer mandar depois?", text: $texto, axis: .vertical).textFieldStyle(.plain).font(.title3).lineLimit(3...8).focused($foco).onSubmit(guarda)
                HStack(spacing: 10) {
                    EscolheProjeto(projetos: projetos, projeto: $projeto)
                    Spacer()
                    if estado == .falhou { Text("O painel não respondeu").font(.callout).foregroundStyle(Color.chama) }
                    if estado == .pronto { Label("Na fila", systemImage: "checkmark.circle.fill").foregroundStyle(Color.folha) }
                    Button("Pôr na fila", action: guarda).keyboardShortcut(.return, modifiers: .command).buttonStyle(.borderedProminent)
                        .disabled(vazio || estado == .enviando || estado == .pronto)
                }
            }
        }
        .padding(20).frame(width: 540).tint(.folha).onExitCommand(perform: fechar).onAppear { foco = true }
    }
    private var vazio: Bool { texto.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
    private func guarda() {
        guard !vazio, estado != .enviando, estado != .pronto else { return }
        estado = .enviando
        Task {
            guard await enviar("api/fila", ["acao": "nova", "projeto": projetos.contains(projeto) ? projeto : "Sem projeto", "texto": texto]) else { estado = .falhou; return }
            texto = ""; estado = .pronto
            try? await Task.sleep(for: .seconds(0.8)); fechar()
        }
    }
}
