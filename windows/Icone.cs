// O ícone ao lado do relógio: robô colorido ou só o contorno, com o número de quem espera.
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Runtime.InteropServices;
using Microsoft.Win32;

namespace AgentesDoClaude
{
    static class Icone
    {
        [DllImport("user32.dll")] static extern bool DestroyIcon(IntPtr h);
        public static bool BarraClara
        {
            get { using (var k = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")) return k != null && Equals(k.GetValue("SystemUsesLightTheme"), 1); }
        }
        public static bool AppsClaros
        {
            get { using (var k = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")) return k == null || !Equals(k.GetValue("AppsUseLightTheme"), 0); }
        }

        public static GraphicsPath Redondo(float x, float y, float w, float h, float r)
        {
            var p = new GraphicsPath(); r = Math.Min(r, Math.Min(w, h) / 2) * 2;
            p.AddArc(x, y, r, r, 180, 90); p.AddArc(x + w - r, y, r, r, 270, 90); p.AddArc(x + w - r, y + h - r, r, r, 0, 90); p.AddArc(x, y + h - r, r, r, 90, 90);
            p.CloseFigure(); return p;
        }

        public static Bitmap Desenha(int lado, int robo, bool branco, bool barraClara, int numero, bool ligado)
        {
            var b = new Bitmap(lado, lado);
            using (var g = Graphics.FromImage(b))
            {
                g.SmoothingMode = SmoothingMode.AntiAlias; g.InterpolationMode = InterpolationMode.HighQualityBicubic; g.PixelOffsetMode = PixelOffsetMode.HighQuality;
                if (branco)
                {
                    // cabeça com a tela vazada e os dois olhos
                    using (var tinta = new SolidBrush(Color.FromArgb(ligado ? 255 : 120, barraClara ? Color.FromArgb(28, 32, 34) : Color.White)))
                    using (var p = new GraphicsPath(FillMode.Alternate))
                    {
                        float u = lado / 32f;
                        p.AddPath(Redondo(4 * u, 8 * u, 24 * u, 21 * u, 9 * u), false); p.AddPath(Redondo(7.5f * u, 12 * u, 17 * u, 12.5f * u, 5.5f * u), false);
                        g.FillPath(tinta, p);
                        g.FillEllipse(tinta, 11 * u, 15 * u, 3.6f * u, 6.4f * u); g.FillEllipse(tinta, 17.4f * u, 15 * u, 3.6f * u, 6.4f * u);
                        g.FillRectangle(tinta, 15 * u, 4 * u, 2 * u, 5 * u); g.FillEllipse(tinta, 13.4f * u, 1 * u, 5.2f * u, 5.2f * u);
                        using (var o = Redondo(1 * u, 14 * u, 2.4f * u, 8 * u, 1.2f * u)) g.FillPath(tinta, o);
                        using (var o = Redondo(28.6f * u, 14 * u, 2.4f * u, 8 * u, 1.2f * u)) g.FillPath(tinta, o);
                    }
                }
                else using (var s = Pastas.Recurso("robo-" + robo + ".png")) using (var i = Image.FromStream(s))
                {
                    var c = new System.Drawing.Imaging.ColorMatrix { Matrix33 = ligado ? 1f : .45f }; var a = new System.Drawing.Imaging.ImageAttributes(); a.SetColorMatrix(c);
                    g.DrawImage(i, new Rectangle(0, 0, lado, lado), 0, 0, i.Width, i.Height, GraphicsUnit.Pixel, a);
                }
                if (numero > 0)
                {
                    var t = numero > 9 ? "9+" : numero.ToString(); float h = lado * .56f, w = t.Length > 1 ? lado * .72f : h;
                    using (var f = Redondo(lado - w, lado - h, w, h, h / 2)) using (var c = new SolidBrush(Color.FromArgb(230, 80, 20))) g.FillPath(c, f);
                    using (var f = new Font("Segoe UI", h * .72f, FontStyle.Bold, GraphicsUnit.Pixel)) using (var m = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Center })
                        g.DrawString(t, f, Brushes.White, new RectangleF(lado - w - 2, lado - h, w + 4, h * 1.04f), m);
                }
            }
            return b;
        }

        public static Icon Pronto(Bitmap b)
        {
            var h = b.GetHicon();
            try { using (var i = Icon.FromHandle(h)) return (Icon)i.Clone(); } finally { DestroyIcon(h); }
        }
    }
}
