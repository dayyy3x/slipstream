using System;
using System.Windows;
using System.Windows.Media;

namespace SkydiveUi
{
    // Scenes 40 to 49: action-cartoon energy. Original characters and moves only. Bright bursts are small and never strobe.
    partial class Buddy
    {
        static readonly string[] Alien = { "g.....g", ".g...g.", ".ggggg.", "ggkgkgg", "ggggggg", ".g.g.g." }, Mech = { "....yyy....", "...ccccc...", "...cbbbc...", "...ccccc...", ".ooooooooo.", "oo.ooyoo.oo", "oo.ooooo.oo", "...ddddd...", "...oo.oo...", "..ooo.ooo.." }, Fist = { ".ooo", "oooo", "oooo", ".ooo" };
        static readonly string[] Rock = { ".ddd.", "ddodd", "ddddd", ".ddd." }, Log = { "ddddd", "dyyyd", "dyoyd", "dyyyd", "ddddd" };

        // A burst that grows from k = 0 to 1: hot core, chunky cloud, then a ring of sparks.
        void Boom(double x, double y, double k, double size)
        {
            if (k <= 0 || k >= 1) return; double r = size * Math.Sqrt(k);
            for (double a = -r; a <= r; a += 4) for (double b = -r; b <= r; b += 4) { double q = Math.Sqrt(a * a + b * b) / r; if (q > 1 || k > .3 && q < (k - .3) * 1.7 || Rnd((int)(a * 3 + b * 17)) < k * .75) continue; Px(q < .4 ? 'c' : q < .7 ? 'y' : 'o', x + a, y + b, 2, 2); }
            for (int i = 0; i < 14; i++) { double g = i * Math.PI / 7, s = r * 1.5; if (k < .8 || i % 2 == 0) Px(i % 2 == 0 ? 'y' : 'c', x + s * Math.Cos(g), y + s * Sin(g) * .8); }
        }
        void Lines(double t, double W, double E) { for (int i = 0; i < 9; i++) { double q = (Rnd(i) + t * (1.6 + Rnd(i + 5))) % 1; Px(i % 3 == 0 ? 'c' : 'd', W - (W + 30) * q, E - 4 - 32 * Rnd(i + 11), 6 + 8 * Rnd(i + 3), .5); } }

        void Action(double t, double W, double left, double go, double E, double sink)
        {
            double mid = W / 2; int beat = (int)(t * 8);
            switch (Scene)
            {
                case 40:                                                 // powering up: a flickering aura, pebbles lifting off
                {
                    double p = Ease(t / 1.6) * Ease(left / .5); for (int i = -8; i <= 8; i++) { double h = (26 - Math.Abs(i) * 2.2) * p * (.7 + .3 * Sin(t * 15 + i * 2.3)); for (double q = 0; q < h; q += 4) Px(q > h - 8 ? 'o' : 'y', mid + i * 3, E - 3 - q - (8 - Math.Abs(i)) * p, 1, 2); }
                    for (int i = 0; i < 8; i++) { double a = (t * .6 + Rnd(i)) % 1; if (p > .3) Px('d', mid + (i % 2 == 0 ? 1 : -1) * (32 + 24 * Rnd(i + 4)), E - 2 - 26 * a * a, 1 + i % 2, 1 + i % 2); } Sitter(mid + (p > .9 ? Sin(t * 45) * .8 : 0), E + sink, t, -13, -7, 13, -7); break;
                }
                case 41:                                                 // charge overhead, then a beam right across
                {
                    double x = 26, fire = Math.Max(1.6, life * .42), c = Clamp(t / fire), k = t - fire, end = W - 26;
                    if (k < 0) { double r = 1 + 6 * c; for (double a = -r; a <= r; a += 2) for (double b = -r; b <= r; b += 2) if (a * a + b * b <= r * r) Px(a * a + b * b < r * r * .3 ? 'c' : 'y', x + a, E - 31 + b + sink); for (int i = 0; i < 8; i++) { double q = 1 - (t * 1.7 + i / 8.0) % 1, g = i * 2.4; Px('o', x + 24 * q * Math.Cos(g), E - 31 + 14 * q * Sin(g)); } Sitter(x, E + sink, t, -5, -24, 5, -24); }
                    else { double head = Math.Min(end, x + 16 + k * 620), fat = Ease(k / .15) * Ease((1.5 - k) / .4); if (fat > .05) for (double q = x + 16; q < head; q += 2) { double h = Math.Round((3 + Sin(q * .16 - t * 30)) * fat) * 2; Px('o', q, E - 14 - h, 1, h + .5); Px('c', q, E - 14 - h / 2, 1, h / 2 + .5); } Boom(end, E - 14, (k - .3) / 1.5, 17); Sitter(x - 3 * Ease((1.5 - k) / .4), E + sink, t, 14, -13, 14, -11); } break;
                }
                case 42: { double hit = Math.Max(1.1, life * .3), k = Clamp(t / hit); if (k < 1) { double x = mid + 70 * (1 - k), y = E - 4 - 34 * (1 - k); for (int i = 1; i < 8; i++) Px(i < 3 ? 'y' : i < 5 ? 'o' : 'd', x + i * 5, y - i * 2.6 - 4, 2, 2); Sprite(Rock, x, y); } else { double b = (t - hit) / 2.2, w = 150 * (t - hit); Boom(mid, E - 3, b, 34); for (int s = -1; s < 2; s += 2) for (int i = 0; i < 5; i++) if (w < mid - 10) Px('c', mid + s * (w - i * 4), E - 2 - (4 - i) * 1.5, 1.5, 1 + (4 - i) * .7); } break; }      // the big one lands
                case 43: Lines(t, W, E); for (int i = 0; i < 3; i++) { double q = Track(go * 1.25 - i * .12, 24), y = E - 12 - 10 * Sin(t * 3 - i * .9) - (i % 2) * 5; Sprite(Ufo, q, y, false, .25 * Math.Cos(t * 3 - i * .9)); if (Math.Abs(q - mid) < 60 && beat % 4 < 2) Px('g', q - 1, y + 2, 1, 4); } if (t > 1) { double hop = Math.Abs(Sin(t * 5)) * 6; Sprite(Alien, mid + 56, E - hop + 14 * (1 - Ease((t - 1) * 3)) + sink); } break;      // aliens overhead, one drops by
                case 44:                                                 // a dash, a slash, and a log in two halves
                {
                    double cut = life * .45, x = t < cut ? 20 + (mid - 62) * Ease(t / cut) * .4 : t < cut + .16 ? 20 + (mid - 62) * .4 + (mid + 30) * (t - cut) / .16 : 50 + (mid - 62) * .4 + mid, k = t - cut - .5, gap = k > 0 ? 12 * Ease(k / .5) : 0; bool dash = t >= cut && t < cut + .3; if (dash) { Lines(t * 2, W, E); for (int i = 1; i < 5; i++) Px('o', x - i * 13, E - 14, 4, 2); }
                    d.PushClip(new RectangleGeometry(new Rect(mid - 40, E - 40, 80, 32))); Sprite(Log, mid + gap, E - gap * .2); d.Pop(); d.PushClip(new RectangleGeometry(new Rect(mid - 40, E - 8, 80, 12))); Sprite(Log, mid - gap * .3, E); d.Pop();
                    if (t > cut && t < cut + .55) for (int i = -16; i <= 16; i++) Px('c', mid + i * 2, E - 8 - i * .8, 1, 1.2 - Math.Abs(i) / 18.0); Sitter(x, E + sink, t, -10, -8, 12, t < cut ? -18 : -8); for (int i = 0; i < 8; i++) Px('c', x + 13 + i * 1.6, E + (t < cut ? -19 - i * 2 : -8 - i * .6) + sink); break;
                }
                case 45:                                                 // something enormous looks over the edge at someone small
                {
                    double up = Ease((t - .8) / 1.4) * Ease((left - .2) / .8), shake = t > .5 && t < 1.6 ? Sin(t * 50) : 0; d.PushTransform(new ScaleTransform(3, 3, mid, E)); Sprite(Head, mid, E + 12 - 12 * up, false, 0, t % 2.4 > 2.25); d.Pop(); if (up > .7) for (int i = 0; i < 4; i++) { Px('o', mid - 40 + i * 5, E - 7, 2, 4); Px('o', mid + 24 + i * 5, E - 7, 2, 4); }
                    double x = 24, jump = t > 1.5 && t < 2 ? 9 * Sin((t - 1.5) * 2 * Math.PI) : 0; Sprite(Duck1, x + shake, E - jump); if (t > 1.5 && t < 2.7) { Px('y', x + 1, E - 24, 1, 4); Px('y', x + 1, E - 14); } break;
                }
                case 46:                                                 // two sparks duel across the sky
                {
                    double q = t * 1.5, k = q % 1; int n = (int)q; double x = 40 + (W - 80) * Rnd(n), y = E - 14 - 13 * Rnd(n + 30), px = n > 0 ? 40 + (W - 80) * Rnd(n - 1) : mid, py = E - 14 - 13 * Rnd(n + 29), z = Clamp(k / .6);
                    for (int s = -1; s < 2; s += 2) for (int i = 0; i < 9; i++) { double u = Clamp(z - i * .035), a = px + (x - px) * u + s * 34 * Sin(u * Math.PI), b = py + (y - py) * u - s * 9 * Sin(u * Math.PI); Px(i == 0 ? 'c' : s < 0 ? 'o' : 'b', a, b, i < 3 ? 2 : 1, i < 3 ? 2 : 1); } Boom(x, y, (k - .58) / .42, 9); break;
                }
                case 47: for (int i = 0; i < 6; i++) { double q = t * .65 + i / 6.0, k = q % 1; int n = (int)q * 6 + i; double x = 20 + (W - 40) * Rnd(n), z = k / .55; if (z < 1) { double a = x + 44 * (1 - z), b = E - 3 - 36 * (1 - z); for (int s = 0; s < 6; s++) Px(s == 0 ? 'c' : s < 3 ? 'y' : 'o', a + s * 4, b - s * 3.2, s < 2 ? 2 : 1, s < 2 ? 2 : 1); } else Boom(x, E - 2, (k - .55) / .45, 8); } break;      // meteor shower
                case 48:                                                 // a giant robot launches its fist, which comes back
                {
                    double x = 34, up = 26 * (1 - Ease(t / .9)) + sink * .6, c = (t - 1.2) / Math.Max(1.6, life - 2.4), f = c > 0 && c < 1 ? Sin(c * Math.PI) : 0, fx = x + 18 + (W - 90) * f; d.PushTransform(new ScaleTransform(1.5, 1.5, x, E)); Sprite(Mech, x, E + up / 1.5); d.Pop(); Sprite(Fist, fx, E - 9 + up, c > .5 && c < 1); if (f > .03) for (int i = 0; i < 5; i++) Px(i < 2 ? 'y' : 'o', fx - 8 - i * 4 - beat % 2 * 2, E - 14 + i % 2 * 3, 2, 1); if (c > .46 && c < .75) Boom(x + 24 + W - 90, E - 13, (c - .46) / .29, 12); break;
                }
                default:                                                 // gone in a puff of smoke, back somewhere else
                {
                    double q = t / 1.05, k = q % 1; int n = (int)q; double x = 28 + (W - 56) * (n * .618 % 1), nx = 28 + (W - 56) * ((n + 1) * .618 % 1); if (k < .72) Sitter(x, E + (n == 0 ? sink : 0), t, k < .2 ? -12 : -5, k < .2 ? -18 : -9, k < .2 ? 12 : 5, k < .2 ? -18 : -9);
                    for (int s = 0; s < 2; s++) { double a = s == 0 ? (k - .68) / .32 : k / .3; if (a > 0 && a < 1) for (int i = 0; i < 9; i++) { double g = i * .7, r = 5 + 13 * a, z = 3.5 * (1 - a) + .6; Px(i % 3 == 0 ? 'd' : 'c', x + r * Math.Cos(g), E - 12 + r * .8 * Sin(g), z, z); } } if (k > .72) for (int i = 0; i < 4; i++) Px('d', x + (nx - x) * (k - .72) / .28 - i * 5, E - 6 - i * 3, 2, .5); break;
                }
            }
        }
    }
}
