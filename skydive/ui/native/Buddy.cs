using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using System.Windows.Media;

namespace SkydiveUi
{
    // Fifty little scenes that play above a reply while it types. Original flat pixel sprites, like a terminal's, drawn block by block in
    // the theme's own colours: the blocks stay crisp while the movement is smooth. A shuffled deck, so all fifty come round before any
    // repeats. Nothing plays with reduced motion on.
    partial class Buddy : FrameworkElement
    {
        // o accent, d its shade, c cream, k dark, e eyes (they blink), b blue, y yellow, g green
        static readonly string[] Head = { "o.....o", "ooooooo", "oeoooeo", "oocccoo", ".ockco." };
        static readonly string[] Walk1 = { "..........o.....o", "..........ooooooo", "o.........oeoooeo", "oo..oooooooocccoo", ".oooooooooooockco", "..oocccccccooo...", "..oo.oo..oo.oo...", "..oo......oo....." }, Walk2 = { "..........o.....o", "o.........ooooooo", "oo........oeoooeo", ".o..oooooooocccoo", ".oooooooooooockco", "..oocccccccooo...", "..oo.oo..oo.oo...", ".....oo.....oo..." };
        static readonly string[] Sit = { "...o.....o.", "...ooooooo.", "...oeoooeo.", "...oocccoo.", "....ockco..", "....ooooo..", "...oocccoo.", "...oocccoo.", "o..oocccoo.", "oo.oocccoo.", ".ooooooooo.", "...ooo.ooo." };
        static readonly string[] Nap1 = { ".........o.....o.", ".........ooooooo.", "..oooooooodddddo.", ".ooooooooooccco o", "ooooooooooockcoo.", "oocccccccoooooo.." }, Nap2 = { ".........o.....o.", "...ooooo.ooooooo.", "..oooooooodddddo.", ".ooooooooooccco o", "ooooooooooockcoo.", "oocccccccoooooo.." };
        static readonly string[] Jet = { "cc.........", ".cccc......", ".cccccccc..", "..ooooooccc", "..dddo.....", "..dd......." }, Ship = { "...o...", "..ooo..", "..ccc..", ".ccccc.", ".ccbcc.", ".ccbcc.", ".ccccc.", "occccco", "oo.d.oo" };
        static readonly string[] Ball = { "..ooo..", ".ocooo.", "ocooooo", "ooooooo", "ooooood", ".ooood.", "..ddd..", "...o..." }, Book = { "ccccccc", "c.....c", "c.....c", "c.....c", "ccccccc" }, Board = { "ccccccccccccccc", ".ooooooooooooo." }, Zed = { "cccc", "..c.", ".c..", "cccc" };
        static readonly string[][] Glow = { new[] { "y" }, new[] { ".y.", "yyy", ".y." }, new[] { "..y..", ".....", "y.c.y", ".....", "..y.." } };

        public const double Room = 38; const int Scenes = 50; const double B = 2;
        static readonly Random dice = new Random(); static readonly List<int> deck = new List<int>(); static int before = -1; public static int Forced = -1;
        DateTime from; double life, typed; bool on; public int Scene = -1; readonly Dictionary<char, Brush> paint = new Dictionary<char, Brush>(); DrawingContext d;
        public Buddy() { IsHitTestVisible = false; RenderOptions.SetEdgeMode(this, EdgeMode.Aliased); RenderOptions.SetBitmapScalingMode(this, BitmapScalingMode.NearestNeighbor); }
        static int Draw() { if (deck.Count == 0) { for (int i = 0; i < Scenes + mine.Count; i++) deck.Insert(dice.Next(deck.Count + 1), i); if (deck[0] == before) { deck.RemoveAt(0); deck.Add(before); } } before = deck[0]; deck.RemoveAt(0); return before; }
        // Returns the room it needs above the reply.
        public double Play(double typing)
        {
            if (Look.Still) return 6; Scan(); if (Forced >= 0) { Scene = Forced; Forced = -1; } else if (fresh.Count > 0) { Scene = Scenes + mine.IndexOf(fresh[0]); fresh.RemoveAt(0); } else Scene = Draw(); if (Scene >= Scenes && !Load(Scene)) Scene = dice.Next(Scenes); if (Scene < Scenes) frames = null; typed = typing; life = Math.Max(4.2, typing + 2.8); if (Own) life = Math.Max(life, Math.Min(8, frames.Count / fps)); from = DateTime.Now;
            var a = Look.C("@accent"); paint['o'] = Solid(a.R, a.G, a.B); paint['d'] = Solid(a.R * .68, a.G * .68, a.B * .68); paint['c'] = Solid(251, 241, 228); paint['k'] = paint['e'] = Solid(44, 34, 30); paint['b'] = Solid(111, 174, 204); paint['y'] = Solid(242, 184, 80); paint['g'] = Solid(126, 178, 122);
            if (!on) { on = true; CompositionTarget.Rendering += Tick; }
            return Own ? Math.Max(Room, FrameH * B + 2) : Room;
        }
        static Brush Solid(double r, double g, double b) { var s = new SolidColorBrush(Color.FromRgb((byte)r, (byte)g, (byte)b)); s.Freeze(); return s; }
        public void End() { if (on) { on = false; CompositionTarget.Rendering -= Tick; InvalidateVisual(); } }
        void Tick(object s, EventArgs e) { if ((DateTime.Now - from).TotalSeconds > life) End(); else InvalidateVisual(); }

        static double Sin(double x) { return Math.Sin(x); }
        static double Clamp(double x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
        static double Spring(double t) { return t <= 0 ? 0 : 1 - Math.Exp(-6.5 * t) * Math.Cos(11 * t); }
        static double Ease(double t) { t = Clamp(t); return t * t * (3 - 2 * t); }
        void Px(char c, double x, double y, double w = 1, double h = 1) { d.DrawRectangle(paint[c], null, new Rect(Math.Round(x), Math.Round(y), w * B, h * B)); }
        // A sprite with its bottom centre at x, y. lean slides whole columns up or down, so a tilt keeps every block square.
        void Sprite(string[] art, double x, double y, bool flip = false, double lean = 0, bool blink = false)
        {
            int w = art.Max(r => r.Length), h = art.Length; double left = Math.Round(x - w * B / 2), top = Math.Round(y - h * B);
            for (int r = 0; r < h; r++) for (int i = 0; i < w; )
            {
                char c = At(art[r], flip ? w - 1 - i : i); int n = 1; if (lean == 0) while (i + n < w && At(art[r], flip ? w - 1 - i - n : i + n) == c) n++;
                if (paint.ContainsKey(c)) d.DrawRectangle(paint[blink && c == 'e' ? 'd' : c], null, new Rect(left + i * B, top + (r + Math.Round(lean * (i - w / 2.0))) * B, n * B, B)); i += n;
            }
        }
        static char At(string s, int i) { return i < s.Length ? s[i] : '.'; }
        void Arm(double x0, double y0, double x1, double y1) { int n = 5; for (int i = 0; i <= n; i++) Px('o', x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n, 1.5, 1.5); }
        // Sitting up, bottom centre at x, y. Hands are given from there.
        void Sitter(double x, double y, double t, double lx, double ly, double rx, double ry) { Sprite(Sit, x - 2, y, false, 0, t % 2.9 > 2.77); Arm(x - 6, y - 12, x + lx, y + ly); Arm(x + 5, y - 12, x + rx, y + ry); }

        protected override void OnRender(DrawingContext dc)
        {
            if (!on || ActualWidth < 40) return; d = dc; double t = (DateTime.Now - from).TotalSeconds, W = ActualWidth, left = life - t; if (Own) { DrawOwn(t, W, left); return; } double go = Clamp(t / life), E = -1;      // E: the top edge of the reply, where feet stand
            double sink = 30 * (1 - Math.Min(1.15, Spring(t * 1.3))) + 30 * Ease(1 - left / .35); bool wink = t % 2.9 > 2.77;                                      // up from behind the reply, and back down at the end
            d.PushClip(new RectangleGeometry(new Rect(-16, -60, W + 32, 60 + E)));
            if (Scene == 0)                                      // a stroll that keeps pace with the typing, then happy hops
            {
                double p = Ease(t / Math.Max(1.6, typed)), x = 24 + (W - 48) * p, hop = p >= 1 ? Math.Abs(Sin((t - typed) * 6)) * 8 * Clamp(left / 1.2) : 0; Sprite((p >= 1 ? hop > 3 : x % 12 < 6) ? Walk1 : Walk2, x, E - hop + sink, false, 0, wink);
            }
            else if (Scene == 1)                                 // a paper plane circles the reply and slips behind it
            {
                Func<double, Point> way = q => { double a = q * 2.3 - Math.PI; return new Point(W / 2 + (W / 2 + 2) * Math.Cos(a), E - 4 + 22 * Sin(a) + 3 * Sin(q * 5)); };
                for (int i = 2; i < 12; i++) { var q = way(t - i * .07); if (i % 2 == 0 && q.Y < E) Px(i < 6 ? 'o' : 'd', q.X, q.Y); } Point a0 = way(t), a1 = way(t + .02); double go2 = Math.Max(.4, Math.Abs(a1.X - a0.X)); Sprite(Jet, a0.X, a0.Y + 6 + sink, a1.X < a0.X, Math.Max(-.6, Math.Min(.6, (a1.Y - a0.Y) / go2)) * (a1.X < a0.X ? -1 : 1));
            }
            else if (Scene == 2)                                 // a nap
            {
                double x = W - 46; Sprite(Sin(t * 2.4) > 0 ? Nap2 : Nap1, x, E + sink); for (int i = 0; i < 2; i++) { double q = (t / 2.8 + i / 2.0) % 1; if (q > .08 && q < .9 && left > .4) Sprite(Zed, x + 20 + 9 * q + 2 * Sin(q * 8), E - 10 - 18 * q); }
            }
            else if (Scene == 3)                                 // taking notes for as long as the text types
            {
                bool busy = t < typed; double x = 26, y = E + sink; int lines = (int)(t * 2.2) % 4; Sprite(Book, x + 17, y - 4); for (int i = 0; i < 3; i++) Px('d', x + 12, y - 12 + i * 4 - 0, i < lines || !busy ? 4 : i == lines ? 1 + (t * 8.8) % 3 : 0, .5);
                double hx = busy ? 11 + (t * 8.8) % 3 * 2 : 9, hy = busy ? -11 + Math.Min(lines, 2) * 4 - 2 * Math.Abs(Sin(t * 19)) : -22 - 2 * Sin(t * 9); Sitter(x, y, t, 7, -5, hx, hy); for (int i = 0; i < 3; i++) Px(i == 0 ? 'k' : 'y', x + hx + 2 + i * 2, y + hy - i * 2);
            }
            else if (Scene == 4)                                 // surfing across
            {
                double x = -24 + (W + 48) * go; for (double q = -52; q <= 30; q += B) { double at = Math.Round((x + q) / B) * B; if (at < 2 || at > W - 4) continue; double h = Math.Round((9 * Math.Exp(-(q + 6) * (q + 6) / 420) + 1.8 + 1.8 * Sin(at * .22 + t * 8)) / B); if (h > 0) { Px('b', at, E - h * B, 1, h); if (q > -22 && q < -4) Px('c', at, E - h * B); } }
                double y = E - 5 - 2.5 * Sin(t * 4); Sprite(Board, x, y + 3, false, -.12 + .08 * Sin(t * 4 + 1)); Sitter(x, y - 1, t, -14, -15 + 3 * Sin(t * 8), 13, -15 - 3 * Sin(t * 8));
            }
            else if (Scene == 5)                                 // a small rocket hops along, puffing
            {
                double q = go * 4, k = q % 1, a = Math.Floor(q), step = (W - 50) / 4, x = 25 + step * (a + Ease(k)), h = 4 * k * (1 - k) * 18; for (int i = 0; i < 6; i++) { double age = k - i * .07; if (age > 0 && age < .55) { double s = age < .2 ? 1 : age < .4 ? 2 : 1; Px(i % 2 == 0 ? 'c' : 'o', 25 + step * (a + Ease(i * .07)) - 4 + i % 2 * 6, E - 3 - i * 2.4, s, s); } }
                if (k > .04 && k < .62) { Px('y', x - 1, E - h - 1, 1, 2 + (int)(t * 24) % 2); Px('o', x - 3, E - h - 1, 1, 1 + (int)(t * 18) % 2); Px('o', x + 1, E - h - 1, 1, 1 + (int)(t * 20) % 2); } Sprite(Ship, x, E - h + sink + (k < .06 || k > .95 ? 1 : 0), false, .3 * Sin(k * Math.PI) * (k - .5));
            }
            else if (Scene == 6)                                 // fireflies wander, then gather into a row and twinkle
            {
                for (int i = 0; i < 9; i++) { double z = Ease((t - typed * .55 - i * .06) / .9), wx = W * (.5 + .46 * Sin(t * (.7 + i * .09) + i * 2.1)), wy = E - 15 + 11 * Sin(t * (1.3 + i * .13) + i), hx = W / 2 + (i - 4) * 16, hy = E - 10 - 7 * Math.Abs(Sin(t * 4 - i * .5)); Sprite(Glow[(int)(t * 5 + i * 1.7) % 4 == 3 ? 2 : (int)(t * 5 + i * 1.7) % 4 == 0 ? 0 : 1], wx + (hx - wx) * z, wy + (hy - wy) * z + 3 + sink); }
            }
            else if (Scene == 7)                                 // juggling
            {
                double x = W / 2 + 3 * Sin(t * 5.2), y = E + sink; Sitter(x, y, t, -13, -13 + 3 * Sin(t * 10.4), 12, -13 - 3 * Sin(t * 10.4)); for (int i = 0; i < 3; i++) { double q = t * 1.5 + i / 3.0, k = q % 1, u = (int)Math.Floor(q) % 2 == 0 ? k : 1 - k; double bx = W / 2 - 15 + 30 * u, by = y - 15 - 4 * k * (1 - k) * 19; Px("yby"[i] == 'y' && i == 2 ? 'c' : "yby"[i], bx - 2, by - 2, 2, 2); }
            }
            else if (Scene == 8)                                 // drifting past on a balloon
            {
                double x = 10 + (W - 34) * go, y = E - 1 - 4 * Ease(t) - 2.5 * Sin(t * 1.8) + sink * .6, bx = x + 17 + 2 * Sin(t * 1.8 + 1), by = y - 17 + 2 * Sin(t * 1.8 + .6); for (int i = 0; i < 4; i++) Px('c', x + 9 + (bx - x - 10) * i / 4, y - 15 + (by - y + 14) * i / 4); Sprite(Ball, bx, by); Sitter(x, y, t, -10, -7 + 2 * Sin(t * 4), 8, -16);
            }
            else if (Scene > 39) Action(t, W, left, go, E, sink);
            else if (Scene > 9) More(t, W, left, go, E, sink, wink);
            else                                                 // peekaboo along the edge
            {
                double beat = 1.35, k = t % beat / beat; int n = (int)(t / beat); double x = 24 + (W - 48) * (n * .618 % 1), up = Math.Min(1.1, Spring(k * 2.4)) * (1 - Ease((k - .72) / .2)), y = E + 16 - 18 * up + sink; Sprite(Head, x + (k > .3 && k < .7 ? Math.Round(1.4 * Sin(t * 9)) : 0), y, n % 2 == 1, 0, k > .45 && k < .53); if (up > .6) { Px('o', x - 13, E - 4, 2, 2); Px('o', x + 9, E - 4, 2, 2); }
            }
            d.Pop();
        }
    }
}
