// Instalação, painel em segundo plano, abrir com o Windows e ajustes do app.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Threading;
using Microsoft.Win32;

namespace AgentesDoClaude
{
    static class Pastas
    {
        public static readonly string Local = Environment.GetEnvironmentVariable("LOCALAPPDATA") ?? Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        public static readonly string Dados = Path.Combine(Local, "PainelAgentes");
        public static readonly string Programa = Path.Combine(Local, "Programs", "Agentes do Claude");
        public static readonly string Exe = Path.Combine(Programa, "Agentes do Claude.exe");
        public static string Eu { get { return Assembly.GetExecutingAssembly().Location; } }
        public static Stream Recurso(string nome) { return Assembly.GetExecutingAssembly().GetManifestResourceStream(nome); }
    }

    /// Preferências deste app. As do painel (cores, moeda, avisos) continuam nele.
    static class Prefs
    {
        static readonly string Arquivo = Path.Combine(Pastas.Dados, "app.json");
        static Dictionary<string, object> d;
        static Dictionary<string, object> D
        {
            get
            {
                if (d != null) return d;
                try { d = J.Le(File.ReadAllText(Arquivo)) as Dictionary<string, object>; } catch (Exception e) when (e is IOException || e is ArgumentException || e is UnauthorizedAccessException) { }
                return d ?? (d = new Dictionary<string, object>());
            }
        }
        public static bool Liga(string k, bool falta = true) { object v; return D.TryGetValue(k, out v) && v is bool ? (bool)v : falta; }
        public static string Texto(string k, string falta) { object v; return D.TryGetValue(k, out v) && v is string ? (string)v : falta; }
        public static void Poe(string k, object v)
        {
            D[k] = v;
            try { Directory.CreateDirectory(Pastas.Dados); File.WriteAllText(Arquivo, J.Faz(D)); } catch (IOException) { }
        }
    }

    static class ComOWindows
    {
        const string Chave = @"Software\Microsoft\Windows\CurrentVersion\Run", Nome = "Agentes do Claude";
        public static bool Ligado
        {
            get { using (var k = Registry.CurrentUser.OpenSubKey(Chave)) return k != null && k.GetValue(Nome) != null; }
            set
            {
                using (var k = Registry.CurrentUser.CreateSubKey(Chave))
                    if (value) k.SetValue(Nome, "\"" + Pastas.Exe + "\" --quieto"); else k.DeleteValue(Nome, false);
            }
        }
    }

    static class Instalador
    {
        const string Desinstala = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\AgentesDoClaude";
        public static string Versao { get { return Assembly.GetExecutingAssembly().GetName().Version.ToString(3); } }

        /// Copia o programa para a pasta do usuário e abre de lá. Verdadeiro quando esta cópia deve sair.
        public static bool Muda(bool quieto)
        {
            if (string.Equals(Pastas.Eu, Pastas.Exe, StringComparison.OrdinalIgnoreCase)) return false;
            var nova = !File.Exists(Pastas.Exe);
            Directory.CreateDirectory(Pastas.Programa);
            for (var i = 0; ; i++)
            {
                try { File.Copy(Pastas.Eu, Pastas.Exe, true); break; }
                catch (Exception e) when (i < 20 && (e is IOException || e is UnauthorizedAccessException)) { if (i == 0) App.AvisaAberto("sair"); Thread.Sleep(500); } // a versão antiga ainda está aberta
            }
            Atalho();
            using (var k = Registry.CurrentUser.CreateSubKey(Desinstala))
            {
                k.SetValue("DisplayName", "Agentes do Claude"); k.SetValue("DisplayVersion", Versao); k.SetValue("DisplayIcon", Pastas.Exe);
                k.SetValue("Publisher", "Renato Ferraz"); k.SetValue("UninstallString", "\"" + Pastas.Exe + "\" --desinstalar"); k.SetValue("NoModify", 1); k.SetValue("NoRepair", 1);
            }
            if (nova) ComOWindows.Ligado = true;
            Process.Start(new ProcessStartInfo(Pastas.Exe, quieto ? "--quieto" : "") { UseShellExecute = false });
            return true;
        }

        static string Lnk { get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Agentes do Claude.lnk"); } }
        static void Atalho()
        {
            try
            {
                dynamic casca = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
                dynamic a = casca.CreateShortcut(Lnk); a.TargetPath = Pastas.Exe; a.Description = "Agentes do Claude"; a.Save();
            }
            catch (Exception e) { Painelzinho.Anota("atalho: " + e.Message); }
        }

        /// Tira o programa. O histórico fica em PainelAgentes, para o caso de instalar de novo.
        public static void Tira()
        {
            App.AvisaAberto("sair"); Thread.Sleep(2500);
            ComOWindows.Ligado = false;
            Registry.CurrentUser.DeleteSubKeyTree(Desinstala, false);
            if (File.Exists(Lnk)) File.Delete(Lnk);
            Process.Start(new ProcessStartInfo("cmd.exe", "/c ping -n 3 127.0.0.1 >nul & rmdir /s /q \"" + Pastas.Programa + "\"") { CreateNoWindow = true, UseShellExecute = false });
        }

        /// Abre o painel que vem dentro do programa quando a versão instalada é outra.
        public static void Desempacota()
        {
            var marca = Path.Combine(Pastas.Dados, "app", "versao.txt");
            using (var s = Pastas.Recurso("painel.zip"))
            {
                if (s == null) throw new InvalidOperationException("esta cópia veio sem o painel");
                var minha = Versao + " " + s.Length;
                if (File.Exists(marca) && File.ReadAllText(marca) == minha) return;
                Directory.CreateDirectory(Pastas.Dados);
                foreach (var p in new[] { "app", "python" })
                {
                    var alvo = Path.Combine(Pastas.Dados, p);
                    if (Directory.Exists(alvo)) Directory.Delete(alvo, true);
                }
                using (var z = new ZipArchive(s, ZipArchiveMode.Read)) z.ExtractToDirectory(Pastas.Dados); // só tem app\ e python\
                File.WriteAllText(marca, minha);
            }
        }
    }

    /// O servidor local, que lê as conversas. Vive enquanto o app estiver aberto.
    static class Painelzinho
    {
        static Process p;
        static bool parar;
        static int quedas;
        static readonly object trava = new object();
        public static string Registro { get { return Path.Combine(Pastas.Dados, "painel.log"); } }

        public static void Anota(string linha)
        {
            if (linha == null) return;
            lock (trava)
            {
                try
                {
                    var f = new FileInfo(Registro);
                    if (f.Exists && f.Length > 2000000) f.Delete();
                    File.AppendAllText(Registro, linha + "\r\n", Encoding.UTF8);
                }
                catch (IOException) { }
            }
        }

        public static void Liga()
        {
            var i = new ProcessStartInfo(Path.Combine(Pastas.Dados, "python", "python.exe"), "\"" + Path.Combine(Pastas.Dados, "app", "servidor.py") + "\"")
            { CreateNoWindow = true, UseShellExecute = false, RedirectStandardError = true, RedirectStandardOutput = true, WorkingDirectory = Pastas.Dados };
            i.EnvironmentVariables["PAINEL_PAI"] = Process.GetCurrentProcess().Id.ToString();
            i.EnvironmentVariables["PORT"] = Painel.Porta.ToString();
            i.EnvironmentVariables["PYTHONUTF8"] = "1";
            i.EnvironmentVariables["PYTHONDONTWRITEBYTECODE"] = "1";
            var q = new Process { StartInfo = i, EnableRaisingEvents = true };
            q.OutputDataReceived += (o, e) => Anota(e.Data); q.ErrorDataReceived += (o, e) => Anota(e.Data);
            var inicio = DateTime.Now;
            q.Exited += (o, e) =>
            {
                if (parar) return;
                quedas = DateTime.Now - inicio > TimeSpan.FromMinutes(2) ? 0 : quedas + 1;
                Anota("o painel fechou (" + q.ExitCode + "); ligando de novo");
                Thread.Sleep(Math.Min(60, 2 << Math.Min(quedas, 5)) * 1000);
                if (!parar) Liga();
            };
            q.Start(); q.BeginOutputReadLine(); q.BeginErrorReadLine(); p = q;
        }
        public static void Desliga()
        {
            parar = true;
            try { if (p != null && !p.HasExited) { p.Kill(); p.WaitForExit(4000); } } catch (InvalidOperationException) { }
        }
    }
}
