// Atalhos que funcionam em qualquer programa. Não exigem permissão de Acessibilidade.
import AppKit
import Carbon.HIToolbox
import SwiftUI

struct Atalho: Codable, Equatable {
    var tecla: UInt32, mod: UInt32, texto: String
    static let padrao = ["nota": Atalho(tecla: UInt32(kVK_ANSI_N), mod: UInt32(controlKey | optionKey), texto: "⌃⌥N")]
    static func le(_ nome: String) -> Atalho? {
        guard let d = UserDefaults.standard.data(forKey: "atalho." + nome) else { return padrao[nome] }
        return try? JSONDecoder().decode(Atalho.self, from: d)  // vazio: a pessoa tirou o atalho
    }
    static func guarda(_ nome: String, _ a: Atalho?) {
        UserDefaults.standard.set(a.flatMap { try? JSONEncoder().encode($0) } ?? Data(), forKey: "atalho." + nome)
    }
    init(tecla: UInt32, mod: UInt32, texto: String) { self.tecla = tecla; self.mod = mod; self.texto = texto }
    init?(_ e: NSEvent) {
        let f = e.modifierFlags; var m = 0, t = ""
        if f.contains(.control) { m |= controlKey; t += "⌃" }
        if f.contains(.option) { m |= optionKey; t += "⌥" }
        if f.contains(.shift) { m |= shiftKey; t += "⇧" }
        if f.contains(.command) { m |= cmdKey; t += "⌘" }
        guard !f.intersection([.control, .option, .command]).isEmpty,
              let c = e.characters(byApplyingModifiers: [])?.uppercased(), let u = c.unicodeScalars.first else { return nil }
        let nome = e.keyCode == UInt16(kVK_Space) ? "Espaço" : (0xF704...0xF70F).contains(u.value) ? "F\(u.value - 0xF703)" : c
        guard nome != c || (33...0xF6FF).contains(u.value) && u.value != 127 else { return nil }  // setas, Tab e Return ficam de fora
        self.init(tecla: UInt32(e.keyCode), mod: UInt32(m), texto: t + nome)
    }
}

@MainActor final class Teclas {
    static let nomes = ["nota", "janela"]
    private var refs: [String: EventHotKeyRef] = [:]
    var faz: (String) -> Void = { _ in }
    private(set) var ocupado = Set<String>()

    func liga() {
        var tipo = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        InstallEventHandler(GetApplicationEventTarget(), { _, e, eu in
            guard let eu, let e else { return noErr }
            var id = EventHotKeyID()
            GetEventParameter(e, EventParamName(kEventParamDirectObject), EventParamType(typeEventHotKeyID), nil, MemoryLayout<EventHotKeyID>.size, nil, &id)
            let teclas = Unmanaged<Teclas>.fromOpaque(eu).takeUnretainedValue(), n = Int(id.id)
            DispatchQueue.main.async { MainActor.assumeIsolated { if Teclas.nomes.indices.contains(n) { teclas.faz(Teclas.nomes[n]) } } }
            return noErr
        }, 1, &tipo, Unmanaged.passUnretained(self).toOpaque(), nil)
        registra()
    }
    func solta() { refs.values.forEach { UnregisterEventHotKey($0) }; refs = [:] }
    func registra() {
        solta(); ocupado = []
        for (n, nome) in Self.nomes.enumerated() {
            guard let a = Atalho.le(nome) else { continue }
            var r: EventHotKeyRef?
            let id = EventHotKeyID(signature: OSType(0x4147_4E54), id: UInt32(n))
            if RegisterEventHotKey(a.tecla, a.mod, id, GetApplicationEventTarget(), 0, &r) == noErr, let r { refs[nome] = r } else { ocupado.insert(nome) }
        }
    }
}

/// Botão que grava o próximo atalho digitado. Esc cancela, Apagar tira.
struct Gravador: View {
    let nome: String
    let teclas: Teclas
    @State private var atual: Atalho?
    @State private var ouvinte: Any?
    @State private var ocupado = false
    var body: some View {
        HStack(spacing: 8) {
            if ocupado { Text("Já usado por outro app").font(.callout).foregroundStyle(.orange) }
            Button { ouvinte == nil ? grava() : para() } label: {
                Text(ouvinte != nil ? "Digite o atalho" : atual?.texto ?? "Nenhum").monospacedDigit().frame(minWidth: 104)
            }
            Button("Tirar atalho", systemImage: "xmark.circle.fill") { poe(nil) }.labelStyle(.iconOnly).buttonStyle(.plain)
                .foregroundStyle(.secondary).opacity(atual == nil ? 0 : 1).disabled(atual == nil)
        }
        .onAppear { atual = Atalho.le(nome); ocupado = teclas.ocupado.contains(nome) }
        .onDisappear { if ouvinte != nil { para() } }
    }
    private func grava() {
        teclas.solta()
        ouvinte = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { e in
            if e.keyCode == UInt16(kVK_Escape) { para() } else if e.keyCode == UInt16(kVK_Delete) { poe(nil) } else if let a = Atalho(e) { poe(a) } else { NSSound.beep() }
            return nil
        }
    }
    private func para() { if let ouvinte { NSEvent.removeMonitor(ouvinte) }; ouvinte = nil; teclas.registra() }
    private func poe(_ a: Atalho?) {
        Atalho.guarda(nome, a); atual = a; para(); ocupado = teclas.ocupado.contains(nome)
    }
}
