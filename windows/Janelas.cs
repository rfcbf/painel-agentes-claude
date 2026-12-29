// As três janelas: a que abre ao clicar no ícone, os ajustes e a nota rápida.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Effects;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using System.Windows.Threading;

namespace AgentesDoClaude
{
    static class V
    {
        public static bool Escuro;
        static Brush C(string claro, string escuro) { var b = new SolidColorBrush((Color)ColorConverter.ConvertFromString(Escuro ? escuro : claro)); b.Freeze(); return b; }
        public static Brush Fundo { get { return C("#e9f0ec", "#0b1719"); } }
        public static Brush Sup { get { return C("#fbfdfb", "#132528"); } }
        public static Brush Sup2 { get { return C("#dfe9e3", "#1b3236"); } }
        public static Brush Borda { get { return C("#cbd8d0", "#28464a"); } }
        public static Brush Txt { get { return C("#10201d", "#eef7f3"); } }
        public static Brush Txt2 { get { return C("#46605a", "#a9c3bd"); } }
        public static Brush Forte { get { return C("#10201d", "#eef7f3"); } }
        public static Brush NoForte { get { return C("#ffffff", "#10201d"); } }
        public static Brush Laranja { get { return C("#b8420a", "#ff9a63"); } }
        public static Brush Verde { get { return C("#58a618", "#7fd13b"); } }

        static readonly Dictionary<string, BitmapImage> fotos = new Dictionary<string, BitmapImage>();
        public static Image Robo(string nome, double alto)
        {
            BitmapImage b;
            if (!fotos.TryGetValue(nome, out b))
            {
                using (var s = Pastas.Recurso(nome + ".png")) { b = new BitmapImage(); b.BeginInit(); b.CacheOption = BitmapCacheOption.OnLoad; b.StreamSource = s; b.EndInit(); b.Freeze(); }
                fotos[nome] = b;
            }
            var i = new Image { Source = b, Height = alto, VerticalAlignment = VerticalAlignment.Center, HorizontalAlignment = HorizontalAlignment.Left };
            RenderOptions.SetBitmapScalingMode(i, BitmapScalingMode.HighQuality); return i;
        }
        public static TextBlock Texto(string t, double tam = 13, bool forte = false, Brush cor = null, int linhas = 1)
        {
            var x = new TextBlock { Text = t, FontSize = tam, FontWeight = forte ? FontWeights.SemiBold : FontWeights.Normal, Foreground = cor ?? Txt, TextTrimming = TextTrimming.CharacterEllipsis };
            if (linhas != 1) { x.TextWrapping = TextWrapping.Wrap; if (linhas > 1) x.MaxHeight = Math.Ceiling(tam * 1.36) * linhas; }
            return x;
        }
        public static T Em<T>(this T e, double esq, double topo = 0, double dir = 0, double baixo = 0) where T : FrameworkElement { e.Margin = new Thickness(esq, topo, dir, baixo); return e; }
        public static Grid Colunas(params FrameworkElement[] f) // a que tem Tag "*" ocupa o que sobra
        {
            var g = new Grid();
            for (var i = 0; i < f.Length; i++)
            {
                g.ColumnDefinitions.Add(new ColumnDefinition { Width = Equals(f[i].Tag, "*") ? new GridLength(1, GridUnitType.Star) : GridLength.Auto });
                Grid.SetColumn(f[i], i); g.Children.Add(f[i]);
            }
            return g;
        }
        public static T Estica<T>(this T e) where T : FrameworkElement { e.Tag = "*"; return e; }
        public static StackPanel Pilha(params UIElement[] f) { var p = new StackPanel(); foreach (var x in f) if (x != null) p.Children.Add(x); return p; }

        /// Botão com cantos redondos que escurece ao passar o mouse.
        public static Button Botao(object conteudo, Action faz, Brush fundo = null, Brush texto = null, double raio = 10, Thickness? folga = null, string nome = null)
        {
            var b = new Button { Content = conteudo, Background = fundo ?? Brushes.Transparent, Foreground = texto ?? Txt, Padding = folga ?? new Thickness(14, 8, 14, 9), Cursor = Cursors.Hand, FontSize = 13, FontWeight = FontWeights.SemiBold, HorizontalContentAlignment = HorizontalAlignment.Center };
            var borda = new FrameworkElementFactory(typeof(Border)); borda.Name = "fundo";
            borda.SetValue(Border.CornerRadiusProperty, new CornerRadius(raio)); borda.SetValue(Border.BackgroundProperty, new TemplateBindingExtension(Control.BackgroundProperty));
            borda.SetValue(Border.PaddingProperty, new TemplateBindingExtension(Control.PaddingProperty)); borda.SetValue(Border.BorderThicknessProperty, new Thickness(2)); borda.SetValue(Border.BorderBrushProperty, Brushes.Transparent);
            var c = new FrameworkElementFactory(typeof(ContentPresenter)); c.SetValue(FrameworkElement.HorizontalAlignmentProperty, new TemplateBindingExtension(Control.HorizontalContentAlignmentProperty)); c.SetValue(FrameworkElement.VerticalAlignmentProperty, VerticalAlignment.Center);
            borda.AppendChild(c);
            var m = new ControlTemplate(typeof(Button)) { VisualTree = borda };
            var passa = new Trigger { Property = UIElement.IsMouseOverProperty, Value = true };
            if (fundo == null) passa.Setters.Add(new Setter(Border.BackgroundProperty, Sup2, "fundo")); else passa.Setters.Add(new Setter(UIElement.OpacityProperty, .86));
            var foco = new Trigger { Property = UIElement.IsKeyboardFocusedProperty, Value = true }; foco.Setters.Add(new Setter(Border.BorderBrushProperty, Verde, "fundo"));
            var morto = new Trigger { Property = UIElement.IsEnabledProperty, Value = false }; morto.Setters.Add(new Setter(UIElement.OpacityProperty, .45));
            m.Triggers.Add(passa); m.Triggers.Add(foco); m.Triggers.Add(morto);
            b.Template = m; b.FocusVisualStyle = null; b.Click += (o, e) => faz();
            if (nome != null) { AutomationProperties.SetName(b, nome); b.ToolTip = nome; }
            return b;
        }
        /// Barra de rolagem fina, no lugar da antiga do Windows.
        public static void RolagemFina(FrameworkElement e)
        {
            var cor = ((SolidColorBrush)Borda).Color.ToString();
            e.Resources[typeof(ScrollBar)] = (Style)System.Windows.Markup.XamlReader.Parse(
                "<Style xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation' TargetType='ScrollBar'><Setter Property='Width' Value='8'/><Setter Property='MinWidth' Value='8'/><Setter Property='Template'><Setter.Value>" +
                "<ControlTemplate TargetType='ScrollBar'><Track Name='PART_Track' IsDirectionReversed='True'><Track.Thumb><Thumb><Thumb.Template><ControlTemplate TargetType='Thumb'><Border Background='" + cor + "' CornerRadius='3' Margin='1,2'/></ControlTemplate></Thumb.Template></Thumb></Track.Thumb></Track></ControlTemplate></Setter.Value></Setter></Style>");
        }
        public static TextBlock Glifo(string g, double tam = 15) { return new TextBlock { Text = g, FontFamily = new FontFamily("Segoe Fluent Icons, Segoe MDL2 Assets"), FontSize = tam, VerticalAlignment = VerticalAlignment.Center }; }
        public static Border Barra(double parte, Brush cor, double alto = 6)
        {
            var g = new Grid(); parte = Math.Max(0, Math.Min(1, parte));
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(parte, GridUnitType.Star) }); g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1 - parte, GridUnitType.Star) });
            g.Children.Add(new Border { Background = cor, CornerRadius = new CornerRadius(alto / 2) });
            return new Border { Background = Sup2, CornerRadius = new CornerRadius(alto / 2), Height = alto, Child = g };
        }
    }

    /// Janela sem moldura do Windows, com cantos redondos e sombra.
    class Solta : Window
    {
        protected readonly Border Caixa;
        public Solta(double largura)
        {
            WindowStyle = WindowStyle.None; ResizeMode = ResizeMode.NoResize; AllowsTransparency = true; Background = Brushes.Transparent; ShowInTaskbar = false; Topmost = true;
            SizeToContent = SizeToContent.Height; Width = largura + 32; FontFamily = new FontFamily("Segoe UI Variable Text, Segoe UI"); UseLayoutRounding = true; TextOptions.SetTextFormattingMode(this, TextFormattingMode.Display);
            Caixa = new Border { CornerRadius = new CornerRadius(18), Background = V.Fundo, BorderBrush = V.Borda, BorderThickness = new Thickness(1), Margin = new Thickness(16, 12, 16, 20), Effect = new DropShadowEffect { BlurRadius = 18, ShadowDepth = 4, Direction = 270, Opacity = .3 } };
            Content = Caixa;
            KeyDown += (o, e) => { if (e.Key == Key.Escape) Close(); };
        }
    }

    class Janela : Solta
    {
        readonly App app; readonly ScrollViewer rolo; readonly StackPanel tudo = new StackPanel();
        bool todos, fechando; string rascunho = ""; TextBox campo; ComboBox projeto;
        public Janela(App a) : base(384)
        {
            app = a; Title = "Agentes do Claude";
            rolo = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Focusable = false, Padding = new Thickness(0, 0, 0, 0) };
            V.RolagemFina(this); Caixa.Child = tudo; Monta();
            Deactivated += (o, e) => { if (!fechando) Close(); };
            Closing += (o, e) => fechando = true;
            SizeChanged += (o, e) => Encosta();
        }
        void Encosta() { var w = SystemParameters.WorkArea; Left = w.Right - ActualWidth + 4; Top = w.Bottom - ActualHeight + 8; }

        public void Monta()
        {
            if (campo != null) rascunho = campo.Text;
            var escrevia = campo != null && campo.IsKeyboardFocusWithin; var onde = projeto == null ? null : projeto.SelectedItem; var altura = rolo.VerticalOffset; var cursor = campo == null ? 0 : campo.CaretIndex;
            tudo.Children.Clear(); var q = app.Quadro;
            var bot = V.Botao(V.Glifo("\uE713", 16), () => { Close(); app.AbreAjustes(); }, null, V.Txt2, 10, new Thickness(8), "Ajustes"); bot.VerticalAlignment = VerticalAlignment.Top;
            if (q == null)
            {
                tudo.Children.Add(V.Colunas(V.Robo("g-4", 84).Em(0, 0, 14), V.Pilha(V.Texto(app.Falhas > 3 ? "O painel não abriu" : "Abrindo…", 21, true, null, 0), V.Texto(app.Falhas > 3 ? "Ele tenta de novo sozinho. Se continuar, reinicie o app." : "Lendo as suas conversas pela primeira vez.", 13, false, V.Txt2, 0).Em(0, 4)).Estica(), bot).Em(20, 18, 12, 20));
                return;
            }
            var primeiro = q.Esperando.Concat(q.Trabalhando).FirstOrDefault();
            tudo.Children.Add(V.Colunas(V.Robo((q.Esperando.Count > 0 ? "a-" : "g-") + (primeiro == null ? 4 : primeiro.Robo), 84).Em(0, 0, 12),
                V.Pilha(V.Texto(q.Frase, 21, true, null, 0), V.Texto(q.SubFrase, 13, false, V.Txt2, 0).Em(0, 3), Prefs.Liga("gasto") ? V.Texto(q.Gasto + " hoje", 13, true).Em(0, 3) : null).Estica(), bot).Em(20, 16, 12, 12));
            if (q.Foco != null) tudo.Children.Add(new Border { Background = V.Sup2, CornerRadius = new CornerRadius(12), Padding = new Thickness(12, 4, 4, 4), Child = V.Colunas(V.Texto(q.Foco, 13, true).Estica(), V.Botao("Encerrar", () => app.Manda("/api/foco", new { acao = "encerrar" }))) }.Em(14, 0, 14, 10));
            if (Prefs.Liga("limites") && q.Limites.Count > 0)
            {
                var g = new UniformGrid { Rows = 1 };
                foreach (var l in q.Limites) g.Children.Add(V.Pilha(V.Colunas(V.Texto(l.Nome, 12, false, V.Txt2).Estica(), V.Texto(l.Pct + "%", 12, true)), V.Barra(l.Pct / 100.0, l.Pct >= 80 ? V.Laranja : V.Verde).Em(0, 5, 0, 4), V.Texto(l.Zera, 11, false, V.Txt2)).Em(6, 0, 6));
                tudo.Children.Add(new Border { Background = V.Sup, CornerRadius = new CornerRadius(14), Padding = new Thickness(8, 11, 8, 10), Child = g }.Em(14, 0, 14, 4));
            }
            var lista = new StackPanel().Em(8, 0, 8, 4); var max = todos ? 40 : 4;
            Secao(lista, "Esperando você", q.Esperando.Take(max), q.Esperando.Count);
            if (Prefs.Liga("trabalhando")) Secao(lista, "Trabalhando", q.Trabalhando.Take(max), q.Trabalhando.Count);
            var sobra = Math.Max(0, q.Esperando.Count - max) + (Prefs.Liga("trabalhando") ? Math.Max(0, q.Trabalhando.Count - max) : 0);
            if (sobra > 0) lista.Children.Add(V.Botao("Mostrar mais " + sobra, () => { todos = true; Monta(); }, null, V.Txt2).Em(6, 2, 6));
            rolo.Content = lista; rolo.MaxHeight = Math.Max(220, SystemParameters.WorkArea.Height - 420); tudo.Children.Add(rolo);

            campo = new TextBox { Text = rascunho, FontSize = 13, Background = Brushes.Transparent, BorderThickness = new Thickness(0), Foreground = V.Txt, CaretBrush = V.Txt, Padding = new Thickness(0, 9, 0, 9), TextWrapping = TextWrapping.Wrap, MaxLines = 4, VerticalAlignment = VerticalAlignment.Center };
            AutomationProperties.SetName(campo, "Anotar na fila");
            var dica = V.Texto("Anotar para depois…", 13, false, V.Txt2).Em(3); dica.IsHitTestVisible = false; dica.VerticalAlignment = VerticalAlignment.Center;
            projeto = Projetos(q, onde as string ?? "Sem projeto"); var por = V.Botao("Pôr na fila", () => { }, V.Forte, V.NoForte);
            var pe = V.Colunas(projeto.Estica(), por.Em(8)).Em(0, 0, 0, 8);
            Action ve = () => { dica.Visibility = campo.Text.Length == 0 ? Visibility.Visible : Visibility.Collapsed; pe.Visibility = campo.Text.Trim().Length > 0 ? Visibility.Visible : Visibility.Collapsed; };
            campo.TextChanged += (o, e) => ve(); ve();
            por.Click += async (o, e) =>
            {
                por.IsEnabled = false;
                if (await Painel.Manda("/api/fila", new { acao = "nova", projeto = (string)projeto.SelectedItem, texto = campo.Text.Trim() })) { rascunho = campo.Text = ""; dica.Text = "Anotado na fila"; }
                else por.Content = "Tentar de novo";
                por.IsEnabled = true;
            };
            tudo.Children.Add(new Border { Background = V.Sup, CornerRadius = new CornerRadius(14), Padding = new Thickness(12, 0, 8, 0), Child = V.Pilha(new Grid { Children = { dica, campo } }, pe) }.Em(14, 6, 14, 10));
            tudo.Children.Add(V.Botao("Abrir o painel", () => { Close(); app.AbrePainel(); }, V.Forte, V.NoForte, 12, new Thickness(14, 10, 14, 11)).Em(14, 0, 14, 14));
            rolo.ScrollToVerticalOffset(altura);
            if (escrevia) Dispatcher.BeginInvoke(new Action(() => { campo.Focus(); campo.CaretIndex = Math.Min(cursor, campo.Text.Length); }), DispatcherPriority.Input);
        }

        public static ComboBox Projetos(Quadro q, string escolhido)
        {
            var c = new ComboBox { FontSize = 13, MinWidth = 150, Padding = new Thickness(8, 6, 8, 6), VerticalContentAlignment = VerticalAlignment.Center };
            c.Items.Add("Sem projeto"); if (q != null) foreach (var p in q.Projetos) c.Items.Add(p);
            c.SelectedItem = c.Items.Contains(escolhido) ? escolhido : "Sem projeto"; AutomationProperties.SetName(c, "Projeto"); return c;
        }

        void Secao(StackPanel onde, string nome, IEnumerable<Linha> linhas, int total)
        {
            if (total == 0) return;
            onde.Children.Add(V.Colunas(V.Texto(nome, 13, true).Em(12, 10, 6, 4), V.Texto(total.ToString(), 13, false, V.Txt2).Em(0, 10)));
            foreach (var l in linhas)
            {
                var item = l; var m = V.Pilha(V.Texto(l.Titulo, 13.5, true), V.Texto(l.Onde + " · " + l.Quando, 12, false, V.Txt2).Em(0, 1));
                if (!string.IsNullOrEmpty(l.Texto)) m.Children.Add(V.Texto(l.Texto.Replace("\n", " "), 12.5, false, l.Alerta && l.Feito != null ? V.Laranja : V.Txt, nome == "Trabalhando" ? 1 : 2).Em(0, 3));
                if (l.Feito != null) m.Children.Add(V.Barra(l.Feito.Value, V.Verde, 5).Em(0, 6, 0, 2));
                m.Tag = "*"; m.VerticalAlignment = VerticalAlignment.Center;
                var g = V.Colunas(V.Robo((nome == "Trabalhando" ? "g-" : "a-") + l.Robo, 54).Em(0, 0, 10), m); g.Width = 330;
                var b = V.Botao(g, () => { Close(); app.AbreConversa(item.Id); }, null, null, 12, new Thickness(8, 7, 8, 8)); b.HorizontalContentAlignment = HorizontalAlignment.Left; b.FontWeight = FontWeights.Normal;
                AutomationProperties.SetName(b, l.Titulo + ", " + l.Onde);
                if (nome != "Trabalhando" && l.Livre)
                {
                    var ok = V.Botao(V.Glifo("\uE73E", 13), () => app.Manda("/api/dispensar", new { id = item.Id, ativo = true }), V.Forte, V.NoForte, 9, new Thickness(7), "Já resolvi");
                    ok.HorizontalAlignment = HorizontalAlignment.Right; ok.VerticalAlignment = VerticalAlignment.Top; ok.Margin = new Thickness(0, 7, 8, 0); ok.Opacity = 0;
                    var cama = new Grid { Children = { b, ok } }; cama.MouseEnter += (o, e) => ok.Opacity = 1; cama.MouseLeave += (o, e) => ok.Opacity = 0; ok.GotKeyboardFocus += (o, e) => ok.Opacity = 1; ok.LostKeyboardFocus += (o, e) => ok.Opacity = 0;
                    onde.Children.Add(cama);
                }
                else onde.Children.Add(b);
            }
        }
    }

    class Nota : Solta
    {
        public Nota(App app) : base(500)
        {
            Title = "Anotar na fila"; WindowStartupLocation = WindowStartupLocation.CenterScreen;
            var campo = new TextBox { FontSize = 16, AcceptsReturn = true, TextWrapping = TextWrapping.Wrap, MinHeight = 92, MaxHeight = 240, Background = V.Sup, Foreground = V.Txt, CaretBrush = V.Txt, BorderBrush = V.Borda, Padding = new Thickness(10), VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Text = Prefs.Texto("rascunho", "") };
            AutomationProperties.SetName(campo, "O que você quer mandar depois?");
            var pj = Janela.Projetos(app.Quadro, Prefs.Texto("projeto", "Sem projeto")); var falha = V.Texto("", 12.5, false, V.Laranja).Em(12).Estica(); falha.VerticalAlignment = VerticalAlignment.Center;
            Button ok = null;
            Action manda = async () =>
            {
                if (campo.Text.Trim().Length == 0) return;
                ok.IsEnabled = false;
                if (await Painel.Manda("/api/fila", new { acao = "nova", projeto = (string)pj.SelectedItem, texto = campo.Text.Trim() })) { campo.Text = ""; Prefs.Poe("projeto", pj.SelectedItem); Close(); app.Le(); }
                else { falha.Text = "O painel não respondeu"; ok.IsEnabled = true; }
            };
            ok = V.Botao("Pôr na fila", manda, V.Forte, V.NoForte);
            Caixa.Child = V.Pilha(V.Texto("Anotar para depois", 18, true), V.Texto("Vai para a fila do painel. Ctrl + Enter também envia.", 12.5, false, V.Txt2).Em(0, 2, 0, 12), campo, V.Colunas(pj, falha, ok).Em(0, 12)).Em(20, 18, 20, 18);
            PreviewKeyDown += (o, e) => { if (e.Key == Key.Enter && Keyboard.Modifiers == ModifierKeys.Control) { e.Handled = true; manda(); } };
            Closing += (o, e) => Prefs.Poe("rascunho", campo.Text);
            MouseLeftButtonDown += (o, e) => DragMove();
            Loaded += (o, e) => { Activate(); campo.Focus(); campo.CaretIndex = campo.Text.Length; };
        }
    }

    class Ajustes : Window
    {
        readonly App app;
        public Ajustes(App a)
        {
            app = a; Title = "Ajustes"; Width = 560; SizeToContent = SizeToContent.Height; MaxHeight = SystemParameters.WorkArea.Height; ResizeMode = ResizeMode.CanMinimize; WindowStartupLocation = WindowStartupLocation.CenterScreen;
            FontFamily = new FontFamily("Segoe UI Variable Text, Segoe UI"); Background = V.Fundo; UseLayoutRounding = true;
            using (var b = Icone.Desenha(64, 4, false, true, 0, true)) Icon = System.Windows.Interop.Imaging.CreateBitmapSourceFromHIcon(Icone.Pronto(b).Handle, Int32Rect.Empty, BitmapSizeOptions.FromEmptyOptions());
            KeyDown += (o, e) => { if (e.Key == Key.Escape) Close(); };
            V.RolagemFina(this); Monta();
        }
        void Monta()
        {
            var p = new StackPanel().Em(22, 14, 22, 22);
            p.Children.Add(Grupo("Geral",
                Chave("Abrir junto com o Windows", "O painel só funciona com este app aberto", ComOWindows.Ligado, v => ComOWindows.Ligado = v),
                Chave("Anotar com Ctrl + Alt + N", app.AtalhoOcupado ? "Outro programa já usa esse atalho" : "Abre a nota rápida em qualquer programa", Prefs.Liga("atalho"), v => { Prefs.Poe("atalho", v); app.Atalho(); }),
                Chave("Atualizar sozinho", "Procura uma versão nova no GitHub a cada 6 horas", Prefs.Liga("atualiza"), v => Prefs.Poe("atualiza", v)),
                Linha("Versão " + Instalador.Versao, Atualizador.Diz.Length == 0 ? null : Atualizador.Diz, V.Botao("Procurar agora", async () => { Atualizador.Diz = "Procurando…"; Monta(); await Atualizador.Procura(true, () => true); if (IsLoaded) Monta(); }, V.Sup2))));
            var cores = new StackPanel { Orientation = Orientation.Horizontal };
            foreach (var c in new[] { "colorido", "branco" }) cores.Children.Add(Cor(c));
            p.Children.Add(Grupo("Ícone ao lado do relógio", Linha("Cor", "Branco vira escuro quando a barra é clara", cores),
                Chave("Mostrar quantos esperam", "O número aparece sobre o robô", Prefs.Liga("numero"), v => { Prefs.Poe("numero", v); app.Pinta(); })));
            p.Children.Add(Grupo("Janela rápida",
                Chave("Limites do plano", "Uso das 5 horas e da semana", Prefs.Liga("limites"), v => Prefs.Poe("limites", v)),
                Chave("Gasto de hoje", null, Prefs.Liga("gasto"), v => Prefs.Poe("gasto", v)),
                Chave("Quem está trabalhando", null, Prefs.Liga("trabalhando"), v => Prefs.Poe("trabalhando", v))));
            p.Children.Add(Grupo("Avisos",
                Chave("Mostrar avisos", "Quando um agente precisa de você ou termina", Prefs.Liga("avisos"), v => Prefs.Poe("avisos", v)),
                Linha("Testar", null, V.Botao("Mandar um teste", () => app.Manda("/api/foco", new { acao = "teste" }), V.Sup2))));
            p.Children.Add(V.Colunas(V.Texto("", 12.5).Estica(), V.Botao("Mais ajustes no painel", () => app.AbrePainel("?local#ajustes"), null, V.Txt), V.Botao("Fechar o app", () => app.Sai(), null, V.Laranja)).Em(4, 12, 0));
            Content = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = p };
        }
        static UIElement Grupo(string nome, params FrameworkElement[] linhas)
        {
            var s = new StackPanel();
            for (var i = 0; i < linhas.Length; i++) { if (i > 0) s.Children.Add(new Border { Height = 1, Background = V.Borda, Margin = new Thickness(16, 0, 16, 0) }); s.Children.Add(linhas[i]); }
            return V.Pilha(V.Texto(nome, 13, true).Em(4, 14, 0, 7), new Border { Background = V.Sup, CornerRadius = new CornerRadius(14), Child = s });
        }
        static FrameworkElement Linha(string nome, string sub, FrameworkElement direita)
        {
            var t = V.Pilha(V.Texto(nome, 14), sub == null ? null : V.Texto(sub, 12.5, false, V.Txt2, 0).Em(0, 1)); t.Tag = "*"; t.VerticalAlignment = VerticalAlignment.Center; direita.VerticalAlignment = VerticalAlignment.Center;
            var g = V.Colunas(t, direita.Em(14)); g.Margin = new Thickness(16, 10, 14, 11); g.MinHeight = 30; return g;
        }
        static FrameworkElement Chave(string nome, string sub, bool ligada, Action<bool> muda)
        {
            var bola = new Ellipse { Width = 16, Height = 16, HorizontalAlignment = HorizontalAlignment.Left, VerticalAlignment = VerticalAlignment.Center }; var trilho = new Border { Width = 42, Height = 24, CornerRadius = new CornerRadius(12), Child = bola };
            var anda = new TranslateTransform(); bola.RenderTransform = anda;
            var t = new ToggleButton { IsChecked = ligada, Cursor = Cursors.Hand, FocusVisualStyle = null }; AutomationProperties.SetName(t, nome);
            var casca = new FrameworkElementFactory(typeof(Border)); casca.Name = "aro"; casca.SetValue(Border.BorderThicknessProperty, new Thickness(2)); casca.SetValue(Border.BorderBrushProperty, Brushes.Transparent); casca.SetValue(Border.CornerRadiusProperty, new CornerRadius(15)); casca.SetValue(Border.PaddingProperty, new Thickness(1)); casca.SetValue(Border.BackgroundProperty, Brushes.Transparent); casca.AppendChild(new FrameworkElementFactory(typeof(ContentPresenter)));
            var m = new ControlTemplate(typeof(ToggleButton)) { VisualTree = casca }; var foco = new Trigger { Property = UIElement.IsKeyboardFocusedProperty, Value = true }; foco.Setters.Add(new Setter(Border.BorderBrushProperty, V.Txt, "aro")); m.Triggers.Add(foco); t.Template = m; t.Content = trilho;
            Action<bool> poe = anima => { var on = t.IsChecked == true; trilho.Background = on ? V.Verde : V.Sup2; bola.Fill = on ? Brushes.White : V.Txt2; var x = on ? 22 : 4; if (anima && SystemParameters.ClientAreaAnimation) anda.BeginAnimation(TranslateTransform.XProperty, new DoubleAnimation(x, TimeSpan.FromMilliseconds(140))); else anda.X = x; };
            poe(false); t.Click += (o, e) => { poe(true); muda(t.IsChecked == true); };
            return Linha(nome, sub, t);
        }
        FrameworkElement Cor(string c)
        {
            var sel = Prefs.Texto("cor", "colorido") == c; System.Windows.Media.Imaging.BitmapSource s;
            using (var b = Icone.Desenha(48, 4, c == "branco", false, 0, true)) { var h = Icone.Pronto(b); s = System.Windows.Interop.Imaging.CreateBitmapSourceFromHIcon(h.Handle, Int32Rect.Empty, BitmapSizeOptions.FromEmptyOptions()); }
            var quadro = new Border { Background = new SolidColorBrush(Color.FromRgb(32, 44, 48)), CornerRadius = new CornerRadius(8), Width = 44, Height = 34, Child = new Image { Source = s, Width = 22, Height = 22 }, HorizontalAlignment = HorizontalAlignment.Center };
            var b2 = V.Botao(V.Pilha(quadro, V.Texto(c == "branco" ? "Branco" : "Colorido", 12, sel).Em(0, 4)), () => { Prefs.Poe("cor", c); app.Pinta(); Monta(); }, sel ? V.Sup2 : null, V.Txt, 12, new Thickness(12, 8, 12, 7), c == "branco" ? "Branco" : "Colorido");
            b2.Margin = new Thickness(4, 0, 0, 0); return b2;
        }
    }
}
