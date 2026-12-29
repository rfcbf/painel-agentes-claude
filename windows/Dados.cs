// O que o painel local (localhost:4777) entrega, já no formato em que as janelas mostram.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Net;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

namespace AgentesDoClaude
{
    static class J
    {
        public static object Le(string s) { return new JavaScriptSerializer { MaxJsonLength = int.MaxValue, RecursionLimit = 200 }.DeserializeObject(s); }
        public static string Faz(object o) { return new JavaScriptSerializer().Serialize(o); }
        public static object P(this object o, string k) { var d = o as Dictionary<string, object>; object v; return d != null && d.TryGetValue(k, out v) ? v : null; }
        public static string T(this object o, string k) { return o.P(k) as string ?? ""; }
        public static double N(this object o, string k, double falta = 0) { return o.P(k) is IConvertible c && !(c is string) ? Convert.ToDouble(c, CultureInfo.InvariantCulture) : falta; }
        public static bool B(this object o, string k) { return o.P(k) is bool b && b; }
        public static object[] L(this object o, string k) { return o.P(k) as object[] ?? new object[0]; }
    }

    class Linha { public string Id, Titulo, Onde, Texto, Quando; public int Robo; public bool Alerta, Livre; public double? Feito; }
    class Limite { public string Nome, Zera; public int Pct; }

    class Quadro
    {
        public List<Linha> Esperando = new List<Linha>(), Trabalhando = new List<Linha>();
        public List<Limite> Limites = new List<Limite>();
        public List<string> Projetos = new List<string>();
        public Dictionary<string, int> Robos = new Dictionary<string, int>();
        public string Gasto = "", Foco;
        public int Travados { get { return Trabalhando.Count(l => l.Alerta); } }
        static readonly DateTime Zero = new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc);
        static readonly CultureInfo BR = CultureInfo.GetCultureInfo("pt-BR");
        public static DateTime Data(double ms) { return Zero.AddMilliseconds(ms).ToLocalTime(); }

        static string Ha(double ms)
        {
            var m = Math.Max(0, ms) / 60000;
            return m < 1 ? "agora" : m < 60 ? (int)m + " min" : m < 1440 ? (int)(m / 60) + " h" : (int)(m / 1440) + (m < 2880 ? " dia" : " dias");
        }

        public Quadro(object d)
        {
            var agora = (DateTime.UtcNow - Zero).TotalMilliseconds;
            var cfg = d.P("cfg");
            double travado = cfg.N("travado", 10) * 60000, velha = cfg.N("velhas", 7) * 86400000;
            Func<object, string> onde = s => s.T("projeto") == "Sem projeto" ? "Avulsa" : s.T("projeto");
            if (d.P("foco").B("ativo")) Foco = "Foco em " + d.P("foco").T("projeto") + " até " + Data(d.P("foco").N("ate")).ToString("HH:mm");
            foreach (var s in d.L("itens"))
            {
                var id = s.T("id"); var pj = s.T("projeto");
                var robo = ((int)(pj == "Sem projeto" ? d.P("avulsas").N("#" + id, 3) : d.P("robos").N(pj, 4)) % 10 + 10) % 10;
                Robos[id] = robo;
                if (pj != "Sem projeto" && !Projetos.Contains(pj)) Projetos.Add(pj);
                var desde = s.N("desde"); var estado = s.T("estado");
                if (estado == "esperando" && agora - desde <= velha)
                {
                    var motivo = s.T("motivo"); var texto = s.T("pede").Length > 0 ? s.T("pede") : s.T("detalhe");
                    Esperando.Add(new Linha { Id = id, Titulo = s.T("titulo"), Onde = onde(s), Texto = texto.Length > 0 ? texto : motivo, Quando = Ha(agora - desde), Robo = robo,
                        Alerta = true, Livre = motivo != "Pergunta aberta" && motivo != "Pede autorização" });
                }
                else if (estado == "trabalhando")
                {
                    var parado = s.P("sinal") == null ? 0 : agora - s.N("sinal"); var preso = travado > 0 && parado > travado;
                    var l = new Linha { Id = id, Titulo = s.T("titulo"), Onde = onde(s), Quando = Ha(agora - desde), Robo = robo, Alerta = preso };
                    var plano = s.P("plano");
                    if (plano != null)
                    {
                        var itens = plano.L("itens"); var feitos = itens.Count(i => i.T("s") == "feito");
                        l.Feito = itens.Length == 0 ? 0 : (double)feitos / itens.Length;
                        var atual = itens.FirstOrDefault(i => i.T("s") == "agora");
                        l.Texto = feitos + " de " + itens.Length + (atual != null ? " · " + atual.T("t") : "");
                    }
                    else l.Texto = s.L("passos").Select(p => p.T("txt")).FirstOrDefault() ?? "Começando…";
                    if (preso) l.Texto = "Sem novidade há " + (int)(parado / 60000) + " min";
                    Trabalhando.Add(l);
                }
            }
            foreach (var par in new[] { new[] { "cinco", "5 horas" }, new[] { "semana", "Semana" } })
            {
                var x = d.P("limites").P(par[0]); if (x == null) continue;
                var z = Data(x.N("zera")); var hoje = z.Date == DateTime.Now.Date;
                Limites.Add(new Limite { Nome = par[1], Pct = (int)x.N("pct"), Zera = x.P("zera") == null || x.B("virou") ? "" : "Zera " + (hoje ? "" : z.ToString("ddd ", BR).Replace(".", "")) + "às " + z.ToString("HH:mm") });
            }
            var gastos = d.L("gasto_dias"); var valor = gastos.Length > 0 ? Convert.ToDouble(gastos[gastos.Length - 1], CultureInfo.InvariantCulture) : 0; var simbolo = "US$ ";
            var taxa = cfg.T("cotacao") == "manual" ? cfg.N("taxa") : d.P("dolar").N("venda");
            if (cfg.T("moeda") == "BRL" && taxa > 0) { valor *= taxa; simbolo = "R$ "; }
            Gasto = simbolo + valor.ToString("N2", BR);
        }

        public string Frase
        {
            get
            {
                var n = Esperando.Count;
                return n == 1 ? "1 agente espera você" : n > 1 ? n + " agentes esperam você" : Trabalhando.Count > 0 ? "Tudo andando" : "Tudo em dia";
            }
        }
        public string SubFrase
        {
            get
            {
                var n = Trabalhando.Count;
                return (n == 0 ? "Ninguém trabalhando agora" : n == 1 ? "1 trabalhando agora" : n + " trabalhando agora") + (Travados > 0 ? ", " + Travados + " sem novidade" : "");
            }
        }
    }

    static class Painel
    {
        public static int Porta = 4777;
        public static string Base { get { return "http://localhost:" + Porta; } }
        class Cliente : WebClient
        {
            protected override WebRequest GetWebRequest(Uri u) { var r = base.GetWebRequest(u); r.Timeout = 10000; r.Proxy = null; return r; }
        }
        static Cliente Novo() { return new Cliente { Encoding = Encoding.UTF8 }; }
        public static Task<object> Pede(string caminho) { return Task.Run(() => { using (var c = Novo()) return J.Le(c.DownloadString(Base + caminho)); }); }
        public static Task<bool> Manda(string caminho, object corpo)
        {
            return Task.Run(() =>
            {
                try { using (var c = Novo()) { c.Headers["X-Painel"] = "1"; c.Headers["Content-Type"] = "application/json"; c.UploadString(Base + caminho, J.Faz(corpo)); return true; } }
                catch (WebException) { return false; }
            });
        }
    }
}
