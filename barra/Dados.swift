// O que o painel local (localhost:4777) entrega, já no formato em que as janelas mostram.
import AppKit

struct Tarefa: Decodable { let t: String; let s: String }
struct Plano: Decodable { let itens: [Tarefa] }
struct Passo: Decodable { let txt: String }
struct Sessao: Decodable {
    let id, titulo, projeto, estado: String
    let motivo: String?
    let pede, detalhe: String
    let desde, sinal, falta: Double?
    let plano: Plano?
    let passos: [Passo]
}
struct Foco: Decodable { let projeto: String; let ate: Double; let ativo: Bool }
struct Aviso: Decodable { let id: Int; let sessao, tipo, projeto, titulo, texto: String }
struct Avisos: Decodable { let ultimo: Int; let avisos: [Aviso]; let na_tela: String? }
struct Dolar: Decodable { let venda: Double }
struct Config: Decodable { let moeda, cotacao: String?; let taxa, travado, velhas: Double?; let mac, macTer: Bool? }
struct Uso: Decodable { let pct, zera: Double?; let virou: Bool? }
struct Usos: Decodable { let cinco, semana: Uso? }
struct Dados: Decodable {
    let itens: [Sessao]
    let gasto_dias: [Double]
    let cfg: Config
    let dolar: Dolar?
    let foco: Foco?
    let limites: Usos?
    let robos, avulsas: [String: Int]
}

let base = URL(string: "http://localhost:4777")!
let servico = "net.renatoferraz.painel-agentes"

struct Quadro {
    struct Linha: Identifiable { let id, titulo, onde, texto, quando: String; let robo: Int; let alerta, livre: Bool; let feito: Double? }
    struct Limite: Identifiable { let id: String; let pct: Int; let zera: String }
    var esperando: [Linha] = [], trabalhando: [Linha] = [], gasto = "", projetos: [String] = [], foco: String?
    var robos: [String: Int] = [:], limites: [Limite] = [], avisaMac = true, avisaFim = true

    static func ha(_ ms: Double) -> String {
        let m = Int(max(0, ms) / 60_000)
        return m < 1 ? "agora" : m < 60 ? "\(m) min" : m < 1440 ? "\(m / 60) h" : m < 2880 ? "1 dia" : "\(m / 1440) dias"
    }

    init(_ d: Dados, agora: Date = Date()) {
        let ms = agora.timeIntervalSince1970 * 1000
        let limiteTravado = (d.cfg.travado ?? 10) * 60_000, velha = (d.cfg.velhas ?? 7) * 86_400_000
        avisaMac = d.cfg.mac ?? true; avisaFim = d.cfg.macTer ?? true
        func robo(_ s: Sessao) -> Int {
            let n = s.projeto == "Sem projeto" ? d.avulsas["#" + s.id] ?? 3 : d.robos[s.projeto] ?? 4
            return ((n % 10) + 10) % 10
        }
        func onde(_ s: Sessao) -> String { s.projeto == "Sem projeto" ? "Avulsa" : s.projeto }
        let hora = DateFormatter(); hora.locale = Locale(identifier: "pt_BR"); hora.dateFormat = "HH:mm"
        let dia = DateFormatter(); dia.locale = hora.locale; dia.dateFormat = "EEE"
        func data(_ v: Double) -> Date { Date(timeIntervalSince1970: v / 1000) }
        if let f = d.foco, f.ativo { foco = "Foco em \(f.projeto) até \(hora.string(from: data(f.ate)))" }
        for s in d.itens { robos[s.id] = robo(s) }
        for s in d.itens where s.estado == "esperando" && ms - (s.desde ?? 0) <= velha {
            let texto = s.pede.isEmpty ? s.detalhe : s.pede, motivo = s.motivo ?? ""
            esperando.append(.init(id: s.id, titulo: s.titulo, onde: onde(s), texto: texto.isEmpty ? motivo : texto, quando: Self.ha(ms - (s.desde ?? ms)),
                                   robo: robo(s), alerta: true, livre: !["Pergunta aberta", "Pede autorização"].contains(motivo), feito: nil))
        }
        for s in d.itens where s.estado == "trabalhando" {
            let parado = s.sinal.map { ms - $0 } ?? 0, travado = limiteTravado > 0 && parado > limiteTravado
            var texto = s.passos.first?.txt ?? "Começando…", feito: Double?
            if let p = s.plano, !p.itens.isEmpty {
                let n = p.itens.filter { $0.s == "feito" }.count
                feito = Double(n) / Double(p.itens.count)
                texto = "\(n) de \(p.itens.count)" + (p.itens.first { $0.s == "agora" }.map { " · " + $0.t } ?? "")
            }
            if travado { texto = "Sem novidade há \(Int(parado / 60_000)) min" }
            trabalhando.append(.init(id: s.id, titulo: s.titulo, onde: onde(s), texto: texto, quando: Self.ha(ms - (s.desde ?? ms)),
                                     robo: robo(s), alerta: travado, livre: false, feito: feito))
        }
        for (nome, u) in [("5 horas", d.limites?.cinco), ("Semana", d.limites?.semana)] {
            guard let u, let pct = u.pct else { continue }
            var zera = ""
            if let z = u.zera, u.virou != true {
                let q = data(z), hoje = Calendar.current.isDate(q, inSameDayAs: agora)
                zera = "Zera " + (hoje ? "" : dia.string(from: q).replacingOccurrences(of: ".", with: "") + " ") + "às " + hora.string(from: q)
            }
            limites.append(.init(id: nome, pct: Int(pct.rounded()), zera: zera))
        }
        var vistos = Set<String>()  // do mais recente para o mais antigo, como a API entrega
        projetos = d.itens.map(\.projeto).filter { $0 != "Sem projeto" && vistos.insert($0).inserted }
        var valor = d.gasto_dias.last ?? 0, simbolo = "US$ "
        let taxa = d.cfg.cotacao == "manual" ? d.cfg.taxa ?? 0 : d.dolar?.venda ?? 0
        if d.cfg.moeda == "BRL", taxa > 0 { valor *= taxa; simbolo = "R$ " }
        let f = NumberFormatter(); f.locale = Locale(identifier: "pt_BR"); f.numberStyle = .decimal
        f.minimumFractionDigits = 2; f.maximumFractionDigits = 2
        gasto = simbolo + (f.string(from: valor as NSNumber) ?? "")
    }
    var travados: Int { trabalhando.filter(\.alerta).count }
    var frase: String {
        let n = esperando.count
        return n == 1 ? "1 agente espera você" : n > 1 ? "\(n) agentes esperam você" : trabalhando.isEmpty ? "Tudo em dia" : "Tudo andando"
    }
    var subfrase: String {
        let n = trabalhando.count
        return (n == 0 ? "Ninguém trabalhando agora" : "\(n) trabalhando agora") + (travados > 0 ? ", \(travados) sem novidade" : "")
    }
}

func corta(_ s: String, _ n: Int) -> String { s.count > n ? s.prefix(n - 1).trimmingCharacters(in: .whitespaces) + "…" : s }

func buscar() async throws -> (Quadro, Data) {
    var r = URLRequest(url: base.appending(path: "api/agora")); r.timeoutInterval = 8; r.cachePolicy = .reloadIgnoringLocalCacheData
    let (dados, _) = try await URLSession.shared.data(for: r)
    return (Quadro(try JSONDecoder().decode(Dados.self, from: dados)), dados)
}

func enviar(_ caminho: String, _ corpo: [String: Any]) async -> Bool {
    var r = URLRequest(url: base.appending(path: caminho)); r.httpMethod = "POST"; r.timeoutInterval = 10
    r.setValue("1", forHTTPHeaderField: "X-Painel"); r.httpBody = try? JSONSerialization.data(withJSONObject: corpo)
    return (try? await URLSession.shared.data(for: r).1 as? HTTPURLResponse)?.statusCode == 200
}

/// Muda um ajuste que mora no painel, sem tocar nos outros.
func mudaNoPainel(_ chave: String, _ valor: Bool) async -> Bool {
    guard let (_, cru) = try? await buscar(), let tudo = try? JSONSerialization.jsonObject(with: cru) as? [String: Any],
          var cfg = tudo["cfg"] as? [String: Any] else { return false }
    cfg[chave] = valor
    guard let d = try? JSONSerialization.data(withJSONObject: cfg), let texto = String(data: d, encoding: .utf8) else { return false }
    return await enviar("api/ajustes", ["chave": "cfg", "valor": texto])
}

func foto(_ nome: String) -> NSImage {
    NSImage(named: nome) ?? NSImage(systemSymbolName: "face.smiling", accessibilityDescription: nil)!
}
