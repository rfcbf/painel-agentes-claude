// O programa se atualiza sozinho: procura no GitHub, baixa, confere e abre a versão nova, que se instala no lugar desta.
using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net;
using System.Reflection;
using System.Security.Cryptography;
using System.Threading.Tasks;

namespace AgentesDoClaude
{
    static class Atualizador
    {
        const string GitHub = "https://github.com/rfcbf/painel-agentes-claude/releases/download/";
        public static string Diz = "";
        static string pronto; static Version qual; static bool ocupado;
        static string Pasta { get { return Path.Combine(Pastas.Dados, "atualiza"); } }
        /// Outro endereço, só para testar.
        static string Teste { get { return Environment.GetEnvironmentVariable("PAINEL_VERSOES"); } }
        class Falha : Exception { public Falha(string m) : base(m) { } }

        static HttpWebRequest Pede(string url)
        {
            var r = (HttpWebRequest)WebRequest.Create(url); r.UserAgent = "AgentesDoClaude"; r.Timeout = 20000; r.ReadWriteTimeout = 60000; return r;
        }

        static Version Nova(out string url, out string soma)
        {
            string texto;
            using (var h = Pede(Teste ?? "https://api.github.com/repos/rfcbf/painel-agentes-claude/releases/latest").GetResponse())
            using (var l = new StreamReader(h.GetResponseStream())) texto = l.ReadToEnd();
            var d = J.Le(texto); Version v;
            var a = d.L("assets").FirstOrDefault(x => x.T("name") == "windows.exe"); url = a.T("browser_download_url"); soma = a.T("digest");
            if (!Version.TryParse(d.T("tag_name").TrimStart('v'), out v) || !soma.StartsWith("sha256:") || (Teste == null && !url.StartsWith(GitHub))) throw new Falha("O GitHub não respondeu. Tente de novo mais tarde.");
            return v;
        }

        static string Baixa(string url, string soma, Version v)
        {
            Limpa(); Directory.CreateDirectory(Pasta);
            var exe = Path.Combine(Pasta, "Agentes do Claude.exe");
            using (var h = Pede(url).GetResponse()) using (var de = h.GetResponseStream()) using (var para = File.Create(exe)) de.CopyTo(para);
            string conta;
            using (var f = File.OpenRead(exe)) using (var s = SHA256.Create()) conta = "sha256:" + BitConverter.ToString(s.ComputeHash(f)).Replace("-", "").ToLowerInvariant();
            if (conta != soma) { Limpa(); throw new Falha("O arquivo baixado não confere. Nada mudou."); }
            if (AssemblyName.GetAssemblyName(exe).Version.ToString(3) != v.ToString(3)) { Limpa(); throw new Falha("O arquivo baixado não é a versão esperada. Nada mudou."); }
            return exe;
        }

        public static void Limpa() { try { if (Directory.Exists(Pasta)) Directory.Delete(Pasta, true); } catch (IOException) { } catch (UnauthorizedAccessException) { } }

        /// Procura e, quando há versão nova, troca. Verdadeiro quando ela ficou à espera de as janelas fecharem.
        public static async Task<bool> Procura(bool agora, Func<bool> livre)
        {
            if (ocupado) return pronto != null;
            ocupado = true;
            try
            {
                if (pronto == null)
                {
                    string url = null, soma = null; var v = await Task.Run(() => Nova(out url, out soma));
                    if (v <= new Version(Instalador.Versao)) { Diz = "Você já tem a versão mais nova"; return false; }
                    pronto = await Task.Run(() => Baixa(url, soma, v)); qual = v;
                }
                if (!agora && !livre()) { Diz = "A versão " + qual + " entra quando você fechar as janelas"; return true; }
                var exe = pronto; pronto = null;
                Painelzinho.Anota("atualização: trocando pela " + qual); Diz = "Trocando pela versão " + qual;
                Process.Start(new ProcessStartInfo(exe, "--quieto") { UseShellExecute = false }); // ela pede para esta sair e se instala
            }
            catch (Exception e) when (e is Falha || e is WebException || e is IOException || e is UnauthorizedAccessException || e is BadImageFormatException || e is ArgumentException || e is System.ComponentModel.Win32Exception)
            { Diz = e is Falha ? e.Message : e is WebException ? "O GitHub não respondeu. Tente de novo mais tarde." : "Não deu para atualizar: " + e.Message; Painelzinho.Anota("atualização: " + e.Message); }
            finally { ocupado = false; }
            return false;
        }
    }
}
