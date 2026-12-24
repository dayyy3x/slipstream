using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Animation;

namespace SkydiveUi
{
    // The bar's own movement: words pulled into the send button, a ripple from the mic, and waves that follow the voice.
    // Decoration only: it takes no clicks, and draws nothing at rest or with reduced motion. Its origin is the control's centre.
    class Lively : FrameworkElement
    {
        class Ring { public Point At; public double Start, Time, From, To, Width; public bool Inside; }
        readonly List<Ring> rings = new List<Ring>(); readonly double[] heard = new double[9]; readonly System.Diagnostics.Stopwatch clock = System.Diagnostics.Stopwatch.StartNew();
        double level, value, open, think, step, last, setAt = -9, sentAt = -9; string mood = "rest", words = ""; Size bar; Point button; bool ticking; Brush solid; Pen edge; Color tint; public Func<Size> Live;
        public Lively() { IsHitTestVisible = false; }
        double Now { get { return clock.Elapsed.TotalSeconds; } }
        static double Clamp(double x) { return x < 0 ? 0 : x > 1 ? 1 : x; }

        public void Set(double l) { level = Clamp(l); setAt = Now; }
        public void Mood(string m) { mood = m; if (m != "rest") Wake(); }
        public void Clear() { rings.Clear(); sentAt = -9; }
        void Wake()
        {
            if (Look.Still || ticking) return; ticking = true; last = Now; tint = Look.C("@accent"); solid = Look.B("@accent"); var pale = Look.C("@panel"); pale.A = 150; edge = new Pen(new SolidColorBrush(pale), 1.5); edge.Freeze(); CompositionTarget.Rendering += Tick;
        }
        void Add(Point at, double wait, double time, double from, double to, double width, bool inside) { if (Look.Still) return; rings.Add(new Ring { At = at, Start = Now + wait, Time = time, From = from, To = to, Width = width, Inside = inside }); Wake(); }

        // Words run along the bar into the button, which answers with a ring.
        public void Send(string s, Size size, Point to) { if (Look.Still) return; words = s.Length > 60 ? s.Substring(0, 60) : s; bar = size; button = to; sentAt = Now; Add(to, .26, .5, 13, 34, 3, false); Add(to, .36, .5, 13, 26, 2, false); }
        public void Spoken() { Add(new Point(), 0, .6, 24, 54, 3.5, false); }
        public void Answer(Size size, Point from) { bar = size; Add(from, 0, .5, 6, size.Width, 26, true); Add(new Point(), .16, .7, 18, 52, 3, false); Add(new Point(), .34, .7, 18, 44, 2, false); }
        public void HangUp() { Add(new Point(), 0, .3, 48, 14, 2.5, false); }

        void Tick(object s, EventArgs e)
        {
            double now = Now, dt = Math.Min(.1, now - last); last = now; bool on = mood != "rest"; double want = on && (now - setAt) * 1000 <= Look.N("motion.voiceStale") ? level : 0;
            value += (want - value) * (1 - Math.Exp(-dt / (want > value ? .035 : .14))); open += ((on ? 1 : 0) - open) * (1 - Math.Exp(-dt / (on ? .16 : .07))); think += ((mood == "think" ? 1 : 0) - think) * (1 - Math.Exp(-dt / .2));
            step += dt; while (step >= .04) { step -= .04; Array.Copy(heard, 0, heard, 1, 8); heard[0] = value; }
            rings.RemoveAll(r => now > r.Start + r.Time); if (!on && open < .01) { open = value = 0; Array.Clear(heard, 0, 9); }
            if (open == 0 && !on && rings.Count == 0 && now - sentAt > .6) { ticking = false; CompositionTarget.Rendering -= Tick; }
            InvalidateVisual();
        }

        double Tall(int i)
        {
            double t = Now, taper = 1 - i * .075, idle = 1.6 * (.5 + .5 * Math.Sin(3.2 * t - i * .75)), chase = 9 * Math.Pow(.5 + .5 * Math.Sin(5 * t - i * .7), 6);
            return 3.5 + (idle * (1 - think) + chase * think) + 40 * taper * Math.Pow(heard[i], .8) * (.8 + .2 * Math.Sin(i * 2.4 + t * 9));
        }
        protected override void OnRender(DrawingContext d)
        {
            if (!ticking) return; double now = Now;
            if (open > 0)
                for (int i = 0; i < 9; i++)                         // the newest sound is beside the mark and runs outwards
                {
                    double show = Clamp(open * 1.9 - i * .1), h = Tall(i) * show, x = 38 + i * 8.2 * (.55 + .45 * show); if (show <= 0) continue;
                    d.PushOpacity(show * (1 - i * .075)); foreach (var pen in new[] { edge, null }) foreach (int side in new[] { -1, 1 }) d.DrawRoundedRectangle(solid, pen, new Rect(side * x - 2, -h / 2, 4, h), 2, 2); d.Pop();      // the light edge keeps them visible on any wallpaper
                }
            if (Live != null && (rings.Exists(r => r.Inside) || now - sentAt < .55)) { var s = Live(); if (s.Width > 0) bar = s; }        // the bar may be changing shape
            var shape = new RectangleGeometry(new Rect(-bar.Width / 2, -bar.Height / 2, bar.Width, bar.Height), Look.N("size.composerRadius"), Look.N("size.composerRadius")); double v = now - sentAt;
            if (v < .55)
            {
                double k = Clamp(v / .34), go = k * k * k, x = -bar.Width / 2 + 17 + (button.X + bar.Width / 2 - 17) * go, sweep = -bar.Width / 2 - 90 + (bar.Width + 180) * Look.Out(v / .55);
                d.PushClip(shape);
                var glow = new LinearGradientBrush { StartPoint = new Point(0, 0), EndPoint = new Point(1, 0) }; foreach (var g in new[] { new double[] { 0, 0 }, new double[] { .75, .5 }, new double[] { 1, 0 } }) glow.GradientStops.Add(new GradientStop(Color.FromArgb((byte)(255 * g[1] * (1 - Clamp((v - .35) / .2))), tint.R, tint.G, tint.B), g[0]));
                d.DrawRectangle(glow, null, new Rect(sweep - 110, -bar.Height / 2, 130, bar.Height));
                if (k < 1)
                {
#pragma warning disable 618
                    var t = new FormattedText(words, CultureInfo.CurrentUICulture, FlowDirection.LeftToRight, new Typeface(Look.Font, FontStyles.Normal, FontWeights.Normal, FontStretches.Normal), Look.N("type.body"), Look.B("@text")) { MaxLineCount = 1, MaxTextWidth = Math.Max(20, bar.Width - 90), Trimming = TextTrimming.CharacterEllipsis };
#pragma warning restore 618
                    d.PushOpacity(1 - go * .8); d.PushTransform(new TranslateTransform(x, button.Y * go)); d.PushTransform(new ScaleTransform(1 - .9 * go, 1 - .55 * go)); d.DrawText(t, new Point(0, -t.Height / 2)); d.Pop(); d.Pop(); d.Pop();
                }
                d.Pop();
            }
            foreach (var r in rings)
            {
                double k = Clamp((now - r.Start) / r.Time); if (k <= 0) continue; double z = Look.Out(k), size = r.From + (r.To - r.From) * z, fade = r.Inside ? .4 * (1 - k) : .8 * (r.To < r.From ? k : 1 - k);
                var b = new SolidColorBrush(Color.FromArgb((byte)(255 * fade), tint.R, tint.G, tint.B));
                if (r.Inside) { d.PushClip(shape); d.DrawEllipse(null, new Pen(b, r.Width), r.At, size, size); d.Pop(); } else d.DrawEllipse(null, new Pen(b, r.Width * (1 - .7 * k) + .3), r.At, size, size);
            }
        }

        // A quick spring on a button's picture: from a smaller or larger size back to its own.
        public static void Pop(FrameworkElement e, double from)
        {
            if (Look.Still) return; var s = new ScaleTransform(1, 1); e.RenderTransformOrigin = new Point(.5, .5); e.RenderTransform = s;
            var a = new DoubleAnimation(from, 1, TimeSpan.FromMilliseconds(420)) { EasingFunction = new ElasticEase { Oscillations = 1, Springiness = 4, EasingMode = EasingMode.EaseOut } }; s.BeginAnimation(ScaleTransform.ScaleXProperty, a); s.BeginAnimation(ScaleTransform.ScaleYProperty, a);
        }
        // The arrow leaves to the right and the next one arrives from the left.
        public static void Fly(FrameworkElement e)
        {
            if (Look.Still) return; var m = new TranslateTransform(); e.RenderTransform = m; var x = new DoubleAnimationUsingKeyFrames { BeginTime = TimeSpan.FromMilliseconds(180), Duration = TimeSpan.FromMilliseconds(420) }; var o = new DoubleAnimationUsingKeyFrames { BeginTime = x.BeginTime, Duration = x.Duration, FillBehavior = FillBehavior.Stop };
            foreach (var k in new[] { new double[] { 0, 0, 1 }, new double[] { .4, 15, 0 }, new double[] { .41, -15, 0 }, new double[] { 1, 0, 1 } }) { var ease = k[0] == 1 ? new KeySpline(.2, .9, .3, 1) : new KeySpline(.6, 0, .9, .5); x.KeyFrames.Add(new SplineDoubleKeyFrame(k[1], KeyTime.FromPercent(k[0]), ease)); o.KeyFrames.Add(new SplineDoubleKeyFrame(k[2], KeyTime.FromPercent(k[0]), ease)); }
            m.BeginAnimation(TranslateTransform.XProperty, x); e.BeginAnimation(OpacityProperty, o);
        }
        // Moving?, how far the waves are open, the loudest wave, rings, and whether words are on their way.
        public object[] State() { return new object[] { ticking, open, open > 0 ? Enumerable.Range(0, 9).Max(i => Tall(i)) : 0, rings.Count, Now - sentAt < .55 }; }
    }
}
