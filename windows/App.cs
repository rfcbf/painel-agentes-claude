// Agentes do Claude para Windows: o robô ao lado do relógio e o painel local.
using System;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using WF = System.Windows.Forms;

namespace AgentesDoClaude
{
    class App : Application
    {
        const string Unico = "net.renatoferraz.agentes-do-claude";
        [DllImport("user32.dll")] static extern bool RegisterHotKey(IntPtr h, int id, uint mod, uint tecla);
        [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr h, int id);

        public Quadro Quadro; public int Falhas; public bool AtalhoOcupado;
        readonly WF.NotifyIcon icone = new WF.NotifyIcon(); System.Drawing.Icon atual; string pintado;
        HwndSource ouvinte; Janela janela; Ajustes ajustes; Nota nota; DateTime fechou; string sessaoDoAviso; long? ultimoAviso; bool lendo;

        [STAThread]
        static int Main(string[] args)
        {
            V.Escuro = !Icone.AppsClaros;
            try
            {
                if (args.Contains("--fotos")) return Fotos(args[Array.IndexOf(args, "--fotos") + 1]);
                if (args.Contains("--desinstalar")) { Instalador.Tira(); return 0; }
                if (Instalador.Muda(args.Contains("--quieto"))) return 0;
            }
            catch (Exception e) { MessageBox.Show(e.Message, "Agentes do Claude: não deu para instalar"); return 1; }
            bool primeiro;
            using (new Mutex(true, Unico, out primeiro))
            {
                if (!primeiro) { AvisaAberto("abrir"); return 0; }
                return new App { quieto = args.Contains("--quieto") }.Run();
            }
        }
        bool quieto;
        public static void AvisaAberto(string o) { EventWaitHandle e; if (EventWaitHandle.TryOpenExisting(Unico + "." + o, out e)) using (e) e.Set(); }
        void Ouve(string o, Action faz)
        {
            var e = new EventWaitHandle(false, EventResetMode.AutoReset, Unico + "." + o);
            ThreadPool.RegisterWaitForSingleObject(e, (x, y) => Dispatcher.BeginInvoke(faz), null, -1, false);
        }

        protected override void OnStartup(StartupEventArgs a)
        {
            ShutdownMode = ShutdownMode.OnExplicitShutdown;
            Ouve("abrir", () => Abre()); Ouve("sair", Sai);
            try { Instalador.Desempacota(); Painelzinho.Liga(); }
            catch (Exception e) { MessageBox.Show(e.Message, "Agentes do Claude: o painel não abriu"); Shutdown(1); return; }
            icone.MouseClick += (o, e) => { if (e.Button == WF.MouseButtons.Left) Abre(); };
            var m = new WF.ContextMenuStrip();
            m.Items.Add("Abrir o painel", null, (o, e) => AbrePainel()); m.Items.Add("Anotar para depois…", null, (o, e) => AbreNota()); m.Items.Add("Ajustes…", null, (o, e) => AbreAjustes());
            m.Items.Add(new WF.ToolStripSeparator()); m.Items.Add("Fechar o app", null, (o, e) => Sai()); icone.ContextMenuStrip = m;
            icone.BalloonTipClicked += (o, e) => { if (string.IsNullOrEmpty(sessaoDoAviso)) AbrePainel(); else AbreConversa(sessaoDoAviso); };
            ouvinte = new HwndSource(new HwndSourceParameters("agentes") { Width = 0, Height = 0, WindowStyle = 0 });
            ouvinte.AddHook((IntPtr h, int msg, IntPtr w, IntPtr l, ref bool ok) => { if (msg == 0x0312) { ok = true; AbreNota(); } return IntPtr.Zero; });
            Atalho(); Pinta(); icone.Visible = true;
            var t = new DispatcherTimer { Interval = TimeSpan.FromSeconds(5) }; t.Tick += (o, e) => Le(); t.Start(); Le();
            Atualiza();
            if (!quieto) Dispatcher.BeginInvoke(new Action(() => Abre()), DispatcherPriority.ApplicationIdle);
        }

        /// 30 segundos depois de abrir e a cada 6 horas. Com uma janela aberta, a troca espera.
        async void Atualiza()
        {
            await Task.Delay(30000); Atualizador.Limpa();
            while (true)
            {
                var espera = Prefs.Liga("atualiza") && await Atualizador.Procura(false, () => janela == null && ajustes == null && nota == null);
                await Task.Delay(espera ? TimeSpan.FromMinutes(1) : TimeSpan.FromHours(6));
            }
        }

        public void Atalho()
        {
            UnregisterHotKey(ouvinte.Handle, 1);
            AtalhoOcupado = Prefs.Liga("atalho") && !RegisterHotKey(ouvinte.Handle, 1, 0x1 | 0x2 | 0x4000, 0x4E); // Alt + Ctrl, N
        }

        public async void Le()
        {
            if (lendo) return; lendo = true;
            try
            {
                try { Quadro = await Task.Run(async () => new Quadro(await Painel.Pede("/api/agora"))); Falhas = 0; }
                catch (Exception e) when (!(e is OutOfMemoryException)) { if (++Falhas >= 3) Quadro = null; if (Falhas == 6) Painelzinho.Anota("sem resposta do painel: " + e.Message); }
                Pinta(); if (janela != null) janela.Monta();
                if (Quadro != null) await Avisa();
            }
            finally { lendo = false; }
        }

        async Task Avisa()
        {
            try
            {
                var r = await Painel.Pede("/api/avisos?permissao=" + (Prefs.Liga("avisos") ? "ok" : "negado") + (ultimoAviso == null ? "" : "&depois=" + ultimoAviso));
                ultimoAviso = (long)r.N("ultimo");
                if (!Prefs.Liga("avisos")) return;
                foreach (var a in r.L("avisos"))
                {
                    var pj = a.T("projeto"); sessaoDoAviso = a.T("sessao"); var texto = a.T("texto");
                    icone.ShowBalloonTip(8000, Corta(a.T("titulo"), 60), Corta(texto.Length == 0 ? (pj == "Sem projeto" ? "Avulsa" : pj) : texto, 240), WF.ToolTipIcon.None);
                }
            }
            catch (System.Net.WebException) { }
        }
        static string Corta(string s, int n) { return s.Length > n ? s.Substring(0, n - 1) + "…" : s; }

        public void Pinta()
        {
            int n = Quadro == null ? 0 : Quadro.Esperando.Count, robo = n > 0 ? Quadro.Esperando[0].Robo : 4; bool branco = Prefs.Texto("cor", "colorido") == "branco", clara = Icone.BarraClara, num = Prefs.Liga("numero");
            var chave = string.Join("|", n, robo, branco, clara, num, Quadro != null);
            if (chave != pintado)
            {
                using (var b = Icone.Desenha(Math.Max(32, WF.SystemInformation.SmallIconSize.Width * 2), robo, branco, clara, num ? n : 0, Quadro != null)) { var novo = Icone.Pronto(b); icone.Icon = novo; if (atual != null) atual.Dispose(); atual = novo; }
                pintado = chave;
            }
            icone.Text = Corta(Quadro == null ? "Agentes do Claude: abrindo o painel" : "Agentes do Claude: " + Quadro.Frase.ToLower(), 63);
        }

        void Abre()
        {
            if (janela != null) { janela.Close(); return; }
            if (DateTime.Now - fechou < TimeSpan.FromMilliseconds(350)) return; // o clique no ícone já fechou a janela
            V.Escuro = !Icone.AppsClaros; janela = new Janela(this); janela.Closed += (o, e) => { janela = null; fechou = DateTime.Now; };
            janela.Show(); janela.Activate(); Le();
        }
        public void AbreAjustes()
        {
            if (ajustes != null) { ajustes.Activate(); return; }
            V.Escuro = !Icone.AppsClaros; ajustes = new Ajustes(this); ajustes.Closed += (o, e) => ajustes = null; ajustes.Show(); ajustes.Activate();
        }
        void AbreNota()
        {
            if (nota != null) { nota.Close(); return; }
            V.Escuro = !Icone.AppsClaros; nota = new Nota(this); nota.Closed += (o, e) => nota = null; nota.Show();
        }
        public void AbrePainel(string resto = "") { System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(Painel.Base + "/" + resto) { UseShellExecute = true }); }
        public void AbreConversa(string id) { Manda("/api/abrir", new { id }); }
        public async void Manda(string caminho, object corpo) { if (!await Painel.Manda(caminho, corpo)) System.Media.SystemSounds.Beep.Play(); Le(); }
        public void Sai() { icone.Visible = false; Painelzinho.Desliga(); Shutdown(); }

        // ---- conferência na máquina de montagem: desenha as janelas com dados inventados
        static int Fotos(string pasta)
        {
            Directory.CreateDirectory(pasta); var agora = (DateTime.UtcNow - new DateTime(1970, 1, 1)).TotalMilliseconds;
            Func<int, string, string, string, string, object> s = (n, pj, tit, est, pede) => new { id = "local_" + n, titulo = tit, projeto = pj, estado = est, motivo = est == "esperando" ? "Precisa de você" : null, pede, detalhe = "", desde = agora - n * 1500000.0, sinal = agora, plano = est == "trabalhando" ? new { itens = new object[] { new { t = "Ler", s = "feito" }, new { t = "Montar o app do Windows e testar", s = "agora" }, new { t = "Publicar", s = "falta" } } } : null, passos = new object[0] };
            var d = new { itens = new[] { s(1, "LojaVirtual", "Enviar a versão nova para a loja", "esperando", "Posso enviar a versão 2.4 para revisão da Apple?"), s(2, "Sem projeto", "Resumo das reuniões", "esperando", "O resumo ficou pronto. Quer que eu mande por e-mail para a equipe ainda hoje ou só na segunda-feira?"), s(3, "AppReceitas", "Corrigir o cálculo de calorias do almoço", "trabalhando", ""), s(4, "ApiPagamentos", "Criar feriados para Android", "trabalhando", "") },
                robos = new { LojaVirtual = 1, AppReceitas = 3 }, avulsas = new { }, cfg = new { moeda = "BRL", velhas = 7, travado = 10 }, dolar = new { venda = 5.6 }, gasto_dias = new[] { 1.0, 389.9 }, limites = new { cinco = new { pct = 42, zera = agora + 7200000, virou = false }, semana = new { pct = 86, zera = agora + 3 * 86400000.0, virou = false } } };
            var app = new App { ShutdownMode = ShutdownMode.OnExplicitShutdown, Quadro = new Quadro(J.Le(J.Faz(d))) }; var codigo = 0;
            app.ouvinte = new HwndSource(new HwndSourceParameters("agentes") { Width = 0, Height = 0, WindowStyle = 0 });
            foreach (var escuro in new[] { false, true })
            {
                V.Escuro = escuro; var i = 0;
                foreach (var faz in new Func<Window>[] { () => new Janela(app), () => new Ajustes(app), () => new Nota(app), () => { var q = app.Quadro; app.Quadro = null; var j = new Janela(app); app.Quadro = q; return j; } })
                {
                    var w = faz(); w.ShowActivated = false; w.Show(); w.Dispatcher.Invoke(() => { }, DispatcherPriority.ApplicationIdle); w.UpdateLayout();
                    var alvo = (FrameworkElement)w.Content; var foto = new RenderTargetBitmap((int)(w.ActualWidth * 1.5), (int)(w.ActualHeight * 1.5), 144, 144, PixelFormats.Pbgra32);
                    var v = new DrawingVisual(); using (var c = v.RenderOpen()) { c.DrawRectangle(w is Ajustes ? V.Fundo : Brushes.SteelBlue, null, new Rect(0, 0, w.ActualWidth, w.ActualHeight)); c.DrawRectangle(new VisualBrush(w) { Stretch = Stretch.None, AlignmentX = AlignmentX.Left, AlignmentY = AlignmentY.Top }, null, new Rect(0, 0, w.ActualWidth, w.ActualHeight)); }
                    foto.Render(v); var e = new PngBitmapEncoder(); e.Frames.Add(BitmapFrame.Create(foto)); using (var f = File.Create(System.IO.Path.Combine(pasta, (escuro ? "escuro" : "claro") + "-" + i++ + ".png"))) e.Save(f);
                    w.Close();
                }
            }
            var n2 = 0; foreach (var branco in new[] { false, true }) foreach (var clara in new[] { false, true }) foreach (var n in new[] { 0, 3, 12 })
                using (var b = Icone.Desenha(64, 1, branco, clara, n, true)) using (var f = new System.Drawing.Bitmap(80, 80)) using (var g = System.Drawing.Graphics.FromImage(f)) { g.Clear(clara ? System.Drawing.Color.FromArgb(238, 242, 245) : System.Drawing.Color.FromArgb(32, 34, 38)); g.DrawImage(b, 8, 8, 64, 64); f.Save(System.IO.Path.Combine(pasta, "icone-" + (n2++).ToString("00") + ".png")); }
            return codigo;
        }
    }
}
