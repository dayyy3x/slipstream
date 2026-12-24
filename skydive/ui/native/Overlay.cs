using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Effects;
using System.Windows.Shapes;

namespace SkydiveUi
{
    // Sizes and timings come from the kits' tokens.json, compiled in as resources. Colours go through Theme.
    static class Look
    {
        static Dictionary<string, object> tokens;
        public static bool Still;                                  // reduced motion
        public static readonly FontFamily Font = new FontFamily("Segoe UI Variable Text, Segoe UI");
        public static void Load(string name) { using (var r = new System.IO.StreamReader(Brand.Resource(name))) tokens = Wire.Json.Deserialize<Dictionary<string, object>>(r.ReadToEnd()); }
        static object Get(string path) { object v = tokens; foreach (var k in path.Split('.')) v = ((Dictionary<string, object>)v)[k]; return v; }
        public static string T(string color) { return (string)Get("color." + color); }
        public static double N(string path) { return Convert.ToDouble(Get(path)); }
        public static Color C(string s, string def = null) { try { return (Color)ColorConverter.ConvertFromString(s == "" ? T("accent") : s[0] == '@' ? Theme.Role(s.Substring(1)) : s); } catch (FormatException) { return (Color)ColorConverter.ConvertFromString(T("accent")); } }
        public static SolidColorBrush B(string s) { var b = new SolidColorBrush(C(s)); b.Freeze(); return b; }
        static readonly KeySpline spline = new KeySpline(.22, 1, .36, 1);
        public static double Ease(double t) { return t <= 0 ? 0 : t >= 1 ? 1 : spline.GetSplineProgress(t); }
        public static double Out(double t) { t = 1 - Math.Max(0, Math.Min(1, t)); return 1 - t * t * t; }
        public static Effect Shadow(double blur, double o) { var e = new DropShadowEffect { BlurRadius = blur, ShadowDepth = 2, Opacity = o, Direction = 270 }; e.Freeze(); return e; }

        static void Keys(IAnimatable on, DependencyProperty p, double ms, params double[] timeValue)
        {
            var a = new DoubleAnimationUsingKeyFrames { Duration = TimeSpan.FromMilliseconds(ms) };
            for (int i = 0; i < timeValue.Length; i += 2) a.KeyFrames.Add(new SplineDoubleKeyFrame(timeValue[i + 1], KeyTime.FromPercent(timeValue[i]), new KeySpline(.22, 1, .36, 1)));
            on.BeginAnimation(p, a);
        }
        static void Move(FrameworkElement e, out ScaleTransform s, out TranslateTransform t) { s = new ScaleTransform(); t = new TranslateTransform(); var g = new TransformGroup(); g.Children.Add(s); g.Children.Add(t); e.RenderTransformOrigin = new Point(.5, .5); e.RenderTransform = g; }
        public static void Enter(FrameworkElement e)               // fade, rise 5, .92 to 1, no overshoot
        {
            if (Still) return; ScaleTransform s; TranslateTransform t; Move(e, out s, out t); double ms = N("motion.enter");
            Keys(t, TranslateTransform.YProperty, ms, 0, 5, 1, 0); Keys(s, ScaleTransform.ScaleXProperty, ms, 0, .92, 1, 1); Keys(s, ScaleTransform.ScaleYProperty, ms, 0, .92, 1, 1); Keys(e, UIElement.OpacityProperty, ms, 0, 0, 1, 1);
        }
        public static void Slide(FrameworkElement e, DependencyProperty p, double from, double to, double rest, double ms)
        {
            if (Still || from == to) { e.BeginAnimation(p, null); e.SetValue(p, rest); return; }
            var a = new DoubleAnimationUsingKeyFrames { Duration = TimeSpan.FromMilliseconds(ms), FillBehavior = FillBehavior.Stop }; a.KeyFrames.Add(new DiscreteDoubleKeyFrame(from, KeyTime.FromPercent(0))); a.KeyFrames.Add(new SplineDoubleKeyFrame(to, KeyTime.FromPercent(1), spline));
            e.SetValue(p, rest); e.BeginAnimation(p, a);
        }
        public static void Exit(FrameworkElement e)
        {
            if (Still) return; ScaleTransform s; TranslateTransform t; Move(e, out s, out t); double ms = N("motion.exit"); Keys(t, TranslateTransform.YProperty, ms, 0, 0, 1, 5); Fade(e, 0, ms);
        }
        public static void Fade(UIElement e, double to, double ms) { if (Still) { e.BeginAnimation(UIElement.OpacityProperty, null); e.Opacity = to; } else e.BeginAnimation(UIElement.OpacityProperty, new DoubleAnimation(to, TimeSpan.FromMilliseconds(ms))); }
    }

    // One transparent, click-through window over the whole virtual screen.
    class Overlay : Window
    {
        readonly Canvas root = new Canvas();
        readonly List<Item> items = new List<Item>();
        readonly Dictionary<string, AgentCursor> cursors = new Dictionary<string, AgentCursor>();
        readonly Stopwatch clock = Stopwatch.StartNew();
        public Func<Rect> Controls = delegate { return Rect.Empty; }; double scale = 1, ox, oy; bool ticking; int frames; double lastTick, worst, mark;
        public bool Hidden;

        public Overlay()
        {
            WindowStyle = WindowStyle.None; AllowsTransparency = true; Background = null; Topmost = true;
            ShowInTaskbar = false; ShowActivated = false; ResizeMode = ResizeMode.NoResize; IsHitTestVisible = false;
            Content = root; Title = "Harness overlay";
            Left = 0; Top = 0; Width = 10; Height = 10;
            SourceInitialized += delegate { Hidden = Native.Prepare(this, true); Place(); };
            Loaded += delegate { Place(); };
            Microsoft.Win32.SystemEvents.DisplaySettingsChanged += delegate { Dispatcher.BeginInvoke(new Action(Place)); };
        }

        void Place()
        {
            ox = Native.GetSystemMetrics(76); oy = Native.GetSystemMetrics(77);
            Native.SetWindowPos(new WindowInteropHelper(this).Handle, new IntPtr(-1), (int)ox, (int)oy,
                Native.GetSystemMetrics(78), Native.GetSystemMetrics(79), 0x10);
            var src = PresentationSource.FromVisual(this);
            if (src != null) scale = src.CompositionTarget.TransformToDevice.M11;
        }

        public Point P(double x, double y) { return new Point((x - ox) / scale, (y - oy) / scale); }
        public double Px(double v) { return v / scale; }

        // Render ticks run only while something moves, so an idle overlay costs nothing.
        void Wake() { if (!ticking) { ticking = true; lastTick = 0; CompositionTarget.Rendering += Tick; } }
        void Tick(object s, EventArgs e)
        {
            double t = clock.Elapsed.TotalSeconds; bool busy = false;
            if (lastTick > 0) worst = Math.Max(worst, t - lastTick);
            lastTick = t; frames++;
            foreach (var i in items.ToList())
            {
                busy |= i.Step(t);
                if (i.Dead) Discard(i);
            }
            foreach (var c in cursors.Values) busy |= c.Step(t);
            if (!busy) { ticking = false; CompositionTarget.Rendering -= Tick; }
        }
        public object Stats()
        {
            var m = new Dictionary<string, object>();
            m["frames"] = frames; m["seconds"] = clock.Elapsed.TotalSeconds - mark; m["worst_ms"] = worst * 1000;
            m["items"] = items.Count; m["notes"] = items.OfType<TextItem>().Select(i => new[] { i.Box.X * scale + ox, i.Box.Y * scale + oy, i.Box.Width * scale, i.Box.Height * scale }).ToArray(); m["cursors"] = cursors.Count; m["scale"] = scale; m["ticking"] = ticking;
            frames = 0; worst = 0; lastTick = 0; mark = clock.Elapsed.TotalSeconds;
            return m;
        }

        AgentCursor Get(Msg m)
        {
            AgentCursor c; string id = m.S("agent");
            if (!cursors.TryGetValue(id, out c))
            {
                c = new AgentCursor(Theme.Agent(m.S("color")), m.S("label", id));
                c.At = P(ox + Native.GetSystemMetrics(0) / 2.0, oy + Native.GetSystemMetrics(1) * 0.45);
                cursors[id] = c; Panel.SetZIndex(c.View, 100); root.Children.Add(c.View); c.Apply();
            }
            return c;
        }

        public new void Cursor(Msg m, Action done)
        {
            var c = Get(m);
            if (m.Has("label")) c.Label(m.S("label"));
            c.State(m.S("state", "active"));
            if (!m.Has("x")) { Wake(); done(); return; }
            var to = P(m.D("x"), m.D("y")); foreach (var i in items.OfType<PeelItem>()) i.Fade(clock.Elapsed.TotalSeconds);       // real work: clear the view
            if (m.B("glide", true)) c.Glide(to, clock.Elapsed.TotalSeconds, done);
            else { c.Jump(to); done(); }
            Wake();
        }
        public void AgentState(string id, string s) { AgentCursor c; if (cursors.TryGetValue(id, out c)) { c.State(s); Wake(); } }

        public void Ripple(string id)
        {
            AgentCursor c; if (Look.Still || !cursors.TryGetValue(id, out c)) return;
            Add(new RippleItem(c.At, c.Tint, clock.Elapsed.TotalSeconds)); c.Press(clock.Elapsed.TotalSeconds);
        }
        void Add(Item i) { items.Add(i); root.Children.Add(i.View); Wake(); }
        void Discard(Item i) { root.Children.Remove(i.View); items.Remove(i); if (i.Close != null) i.Close.Close(); i.Gone(); }

        // Beside the subject: right, left, below, then above. Never over controls, other notes or the composer.
        Point? Spot(Rect s, Size z, IEnumerable<Rect> avoid)
        {
            double gap = Look.N("size.targetGap"), edge = Look.N("size.safeEdge");
            var a = System.Windows.Forms.Screen.FromPoint(new System.Drawing.Point((int)(s.X * scale + ox), (int)(s.Y * scale + oy))).WorkingArea; var area = new Rect(P(a.Left, a.Top), P(a.Right, a.Bottom)); area.Inflate(-edge, -edge);
            var busy = avoid.Concat(items.OfType<TextItem>().Select(i => i.Box)).ToList(); var d = Controls(); if (!d.IsEmpty) { var r = new Rect(P(d.Left, d.Top), P(d.Right, d.Bottom)); r.Inflate(6, 6); busy.Add(r); }
            // Try spots all around, near first. Covering words costs most, then distance; a spot over a control or another note is out.
            const double reach = 420; double midY = s.Y + s.Height / 2 - z.Height / 2, midX = s.X + s.Width / 2 - z.Width / 2; Point? best = null; double low = 1e9;
            var near = Rect.Inflate(s, z.Width + reach, z.Height + reach); near.Intersect(area); if (near.IsEmpty) return null;
            var calm = Calm.Look(new System.Drawing.Rectangle((int)(near.X * scale + ox), (int)(near.Y * scale + oy), Math.Max(8, (int)(near.Width * scale)), Math.Max(8, (int)(near.Height * scale))));
            var tries = new List<Point> { new Point(s.Right + gap, midY), new Point(s.Left - gap - z.Width, midY), new Point(midX, s.Bottom + gap), new Point(midX, s.Top - gap - z.Height) };
            for (double y = near.Top; y <= near.Bottom - z.Height; y += 20) for (double x = near.Left; x <= near.Right - z.Width; x += 24) tries.Add(new Point(x, y));
            var keep = Rect.Inflate(s, gap - 1, gap - 1);
            for (int i = 0; i < tries.Count; i++)
            {
                var c = tries[i]; var r = new Rect(new Point(Math.Max(area.Left, Math.Min(c.X, area.Right - z.Width)), Math.Max(area.Top, Math.Min(c.Y, area.Bottom - z.Height))), z);
                if (!area.Contains(r) || r.IntersectsWith(i < 4 ? s : keep)) continue;
                double dx = Math.Max(0, Math.Max(s.Left - r.Right, r.Left - s.Right)), dy = Math.Max(0, Math.Max(s.Top - r.Bottom, r.Top - s.Bottom)), away = Math.Sqrt(dx * dx + dy * dy);
                double cost = away / reach + (i < 4 ? i * .01 : .06); if (cost >= low) continue;
                if (calm != null) cost += 2.5 * calm.Busy(r.X * scale + ox, r.Y * scale + oy, r.Width * scale, r.Height * scale);
                if (cost < low && !busy.Any(k => k.IntersectsWith(r))) { low = cost; best = r.TopLeft; }
            }
            return best;
        }
        double Note(Msg m, Rect subject, Color tint, double now, AgentCursor follow)
        {
            var avoid = new List<Rect>();
            if (m.Has("avoid")) foreach (object x in (System.Collections.IEnumerable)m["avoid"]) { var v = ((System.Collections.IEnumerable)x).Cast<object>().Select(Convert.ToDouble).ToArray(); avoid.Add(new Rect(P(v[0], v[1]), new Size(Px(v[2]), Px(v[3])))); }
            // A reply brings its little scene along. Where there is no room for both, the words come alone.
            var t = new TextItem(m, tint, now, m.B("reply")); var at = Spot(subject, t.Full, avoid);
            if (at == null && t.Scene) { t.Gone(); t = new TextItem(m, tint, now, false); at = Spot(subject, t.Full, avoid); }
            if (at == null) return -1;
            t.Place(at.Value); t.Agent = m.S("agent"); t.Mark = m.S("mark"); Add(t); if (follow != null) follow.Follow(t.Caret, t.Start, t.End, now);
            t.Close = new Closer(delegate { t.Fade(clock.Elapsed.TotalSeconds); Wake(); }); t.Close.At(ox + (t.Box.Right - 22) * scale, oy + (t.Box.Top + 3) * scale, 20 * scale);
            return t.End - now;
        }

        // Seconds until the note is complete, or -1 if there is no spot that covers nothing important.
        public double Text(Msg m)
        {
            var c = Get(m); return Note(m, new Rect(P(m.D("x"), m.D("y")), new Size(Px(m.D("w")), Px(m.D("h")))), c.Tint, clock.Elapsed.TotalSeconds, c);
        }

        // The screenshot box the user is adjusting. No area takes it away.
        public void Frame(Msg m)
        {
            double now = clock.Elapsed.TotalSeconds; var f = items.OfType<FrameItem>().FirstOrDefault(i => i.Agent == m.S("agent"));
            if (!m.Has("x")) { if (f != null) Discard(f); return; }
            var r = new Rect(P(m.D("x"), m.D("y")), new Size(Math.Max(1, Px(m.D("w"))), Math.Max(1, Px(m.D("h"))))); var c = Get(m); foreach (var o in items.OfType<PeelItem>().ToList()) Discard(o);
            var s = System.Windows.Forms.Screen.FromPoint(new System.Drawing.Point((int)(m.D("x") + m.D("w") / 2), (int)(m.D("y") + m.D("h") / 2))).Bounds;
            bool fresh = f == null; if (fresh) { f = new FrameItem(c.Tint) { Agent = m.S("agent") }; f.Open(new Rect(s.X, s.Y, s.Width, s.Height), P(s.X, s.Y)); Add(f); f.To(r, now, true); } else f.To(r, now, false);
            c.Follow(f.Tip, fresh ? now + .45 : now, now + (fresh ? 1.8 : .6), now); Wake();
        }

        public void Peel(Msg m)
        {
            if (Look.Still) return; var old = items.OfType<PeelItem>().ToList(); if (old.Count > 0 && !m.B("asked")) return; byte[] shot; try { shot = Convert.FromBase64String(m.S("image")); } catch (FormatException) { return; }
            var d = Controls(); if (d.IsEmpty) return; double now = clock.Elapsed.TotalSeconds; var c = Get(m);
            var p = new PeelItem(new Rect(P(m.D("x"), m.D("y")), new Size(Math.Max(1, Px(m.D("w"))), Math.Max(1, Px(m.D("h"))))), P(d.Left + d.Width / 2, d.Top + d.Height / 2), c.Tint, shot, now, m.B("ready")); p.Agent = m.S("agent"); foreach (var o in old) Discard(o);
            var a = System.Windows.Forms.Screen.FromPoint(new System.Drawing.Point((int)(m.D("x") + m.D("w") / 2), (int)(m.D("y") + m.D("h") / 2))).Bounds; var b = System.Windows.Forms.Screen.FromPoint(new System.Drawing.Point((int)(d.Left + d.Width / 2), (int)(d.Top + d.Height / 2))).Bounds;
            var all = System.Drawing.Rectangle.Union(a, b); p.Open(new Rect(all.X, all.Y, all.Width, all.Height), P(all.X, all.Y)); Add(p); c.Follow(p.Tip, p.Start, p.Selected, now);
        }

        public double Draw(Msg m)
        {
            double now = clock.Elapsed.TotalSeconds; var c = Get(m);
            var pts = new List<Point>();
            foreach (object o in (System.Collections.IEnumerable)m["points"])
            {
                var a = ((System.Collections.IEnumerable)o).Cast<object>().Select(Convert.ToDouble).ToArray();
                pts.Add(P(a[0], a[1]));
            }
            var s = new StrokeItem(m, pts, m.Has("color") ? Look.C(m.S("color")) : c.Tint, now, c.At, Px(1));
            s.Agent = m.S("agent"); s.Mark = m.S("mark"); Add(s);
            c.Follow(s.Tip, s.Start, s.End, now);
            if (m.S("text") != "")
            {
                double end = Note(m, s.Bounds, c.Tint, s.End, null); return end < 0 ? s.End - now : end - now + s.End;
            }
            return s.End - now;
        }

        public void Remove(string agent)
        {
            AgentCursor c; Clear(agent == "" ? "?" : agent, "");
            if (cursors.TryGetValue(agent, out c)) { cursors.Remove(agent); root.Children.Remove(c.View); }
        }

        // Stop or takeover: nothing keeps moving. Finished notes stay, unfinished ones go.
        public void Halt()
        {
            double now = clock.Elapsed.TotalSeconds;
            foreach (var i in items.Where(i => now < i.End).ToList()) Discard(i);
            foreach (var c in cursors.Values) c.Halt();
            Wake();
        }

        public void Clear(string agent, string mark)
        {
            double now = clock.Elapsed.TotalSeconds;
            foreach (var i in items) if ((agent == "" || i.Agent == agent) && (mark == "" || i.Mark == mark)) i.Fade(now);
            Wake();
        }
    }

    abstract class Item
    {
        public FrameworkElement View; public string Agent = "", Mark = ""; public Closer Close; public bool Dead; public double Start, End;
        protected double Life; double fade = -1;
        public void Fade(double t) { if (fade < 0) fade = t; }
        public bool Step(double t)
        {
            if (Life > 0 && t > End + Life) Fade(End + Life);
            if (fade >= 0) { double k = (t - fade) / 0.25; View.Opacity = Math.Max(0, 1 - k); if (k >= 1) Dead = true; Advance(t); return true; }
            bool moving = Advance(t);
            return moving || Life > 0;
        }
        public virtual void Gone() { }
        protected abstract bool Advance(double t);
    }

    class RippleItem : Item
    {
        readonly Ellipse e; readonly Point at;
        public RippleItem(Point p, Color c, double now)
        {
            at = p; Start = now; End = now + Look.N("motion.click") / 1000;
            View = e = new Ellipse { Stroke = new SolidColorBrush(c), StrokeThickness = 1.5 };
        }
        protected override bool Advance(double t)
        {
            double k = (t - Start) / (End - Start), r = 6 + 9 * Look.Out(k);
            e.Width = e.Height = r * 2; Canvas.SetLeft(e, at.X - r); Canvas.SetTop(e, at.Y - r);
            e.Opacity = Math.Max(0, .7 * (1 - k)); if (k >= 1) Dead = true; return true;
        }
    }

    // The one part of a note that takes a click: a small window over its corner. The note itself lets clicks through.
    class Closer : Window
    {
        public Closer(Action click)
        {
            WindowStyle = WindowStyle.None; AllowsTransparency = true; Background = Brushes.Transparent; Topmost = true; ShowInTaskbar = false; ShowActivated = false; ResizeMode = ResizeMode.NoResize; Title = "Dismiss note"; Width = Height = 20; Cursor = System.Windows.Input.Cursors.Hand;
            var i = Icons.Make(Icons.Close, 14, 2, "@muted"); i.HorizontalAlignment = HorizontalAlignment.Center; i.VerticalAlignment = VerticalAlignment.Center;
            Content = new Border { Background = Look.B("#01FFFFFF"), CornerRadius = new CornerRadius(10), Child = i }; System.Windows.Automation.AutomationProperties.SetName(this, "Dismiss note"); MouseLeftButtonUp += delegate { click(); };
            SourceInitialized += delegate { Native.Prepare(this, false); var h = new WindowInteropHelper(this).Handle; Native.SetWindowLong(h, -20, Native.GetWindowLong(h, -20) | 0x08000000); };
        }
        public void At(double x, double y, double size) { Show(); Native.SetWindowPos(new WindowInteropHelper(this).Handle, new IntPtr(-1), (int)x, (int)y, (int)size, (int)size, 0x10); }
    }

    // Text appears letter by letter; the card behind it stretches to fit what is visible so far.
    class TextItem : Item
    {
        static readonly double PadX = Look.N("size.notePaddingX"), PadY = Look.N("size.notePaddingY"); const double Shut = 14;
        readonly Canvas host = new Canvas(); readonly Border card; readonly TextBlock block;
        readonly Rect[] edge; readonly double[] right, bottom; readonly double cps; readonly int n; Point at;
        double w, h, prev; int shown; readonly string text; readonly Typing typing;
        public Func<Point> Caret; public readonly Size Full; public Rect Box { get { return new Rect(new Point(at.X, at.Y - head), Full); } }
        Buddy buddy; readonly double head, least; public bool Scene { get { return buddy != null; } }

        public TextItem(Msg m, Color tint, double now, bool scene)
        {
            text = m.S("text").Replace("\r", ""); n = text.Length; cps = Look.Still ? 1e6 : Math.Max(5, m.D("cps", 42)); Life = m.D("ttl");
            double size = m.D("size", Look.N("type.note")), wide = Look.N("size.noteMaxWidth") * Math.Max(1, size / Look.N("type.note"));
            block = new TextBlock { FontFamily = Look.Font, FontSize = size, TextWrapping = TextWrapping.Wrap, LineHeight = Math.Round(size * 1.4), MaxWidth = wide - PadX * 2 - Shut }.On(TextBlock.ForegroundProperty, "@text");
            block.Text = text; block.Measure(new Size(block.MaxWidth, double.PositiveInfinity));
            block.Arrange(new Rect(block.DesiredSize));
            // The final layout is measured once so words never jump between lines while typing.
            edge = new Rect[n + 1]; right = new double[n + 1]; bottom = new double[n + 1];
            var ptr = block.ContentStart.GetInsertionPosition(LogicalDirection.Forward);
            double r = 0, b = block.LineHeight;
            for (int i = 0; i <= n && ptr != null; i++)
            {
                edge[i] = ptr.GetCharacterRect(LogicalDirection.Backward);
                if (i == 0) edge[i] = ptr.GetCharacterRect(LogicalDirection.Forward);
                r = Math.Max(r, edge[i].Right); b = Math.Max(b, edge[i].Bottom); right[i] = r; bottom[i] = b;
                ptr = ptr.GetPositionAtOffset(1, LogicalDirection.Forward);
            }
            for (int i = 1; i <= n; i++) if (right[i] == 0) { right[i] = right[i - 1]; bottom[i] = bottom[i - 1]; edge[i] = edge[i - 1]; }
            Full = new Size(block.DesiredSize.Width + PadX * 2 + Shut, block.DesiredSize.Height + PadY * 2);
            card = new Border { CornerRadius = new CornerRadius(12), Effect = Look.Shadow(12, 0.22), BorderThickness = new Thickness(1) }.On(Border.BackgroundProperty, "@panel").On(Border.BorderBrushProperty, "@edge");
            host.Children.Add(card); host.Children.Add(block); Canvas.SetLeft(block, PadX); Canvas.SetTop(block, PadY); View = host; host.Opacity = 0;
            w = PadX * 2 + Shut; h = PadY * 2 + block.LineHeight; prev = now;
            Start = now + (Look.Still ? 0 : 0.12); End = Start + n / cps + (Look.Still ? 0 : 0.3); typing = new Typing(block, text, Look.Still ? 0 : n / cps); host.Children.Add(typing);
            if (scene && !Look.Still && n >= 14)
            {
                buddy = new Buddy(); head = buddy.Play(n / cps); least = buddy.Own ? buddy.FrameW * 2 + 4 : 120; Full = new Size(Math.Max(Full.Width, least), Full.Height + head);
                buddy.Width = Full.Width; buddy.Height = 1; host.Children.Add(buddy); w = Math.Max(w, least);
            }
            Caret = delegate { var e = edge[Math.Max(0, Math.Min(n, shown))]; return new Point(at.X + PadX + e.Right + 5, at.Y + PadY + e.Bottom - 4); };
        }
        public void Place(Point p) { at = new Point(p.X, p.Y + head); Canvas.SetLeft(host, at.X); Canvas.SetTop(host, at.Y); Look.Enter(host); }
        public override void Gone() { if (buddy != null) buddy.End(); }
        protected override bool Advance(double t)
        {
            double dt = Math.Min(0.1, Math.Max(0, t - prev)); prev = t;
            if (t < Start - 0.12) return true;
            host.Opacity = Math.Min(1, host.Opacity + dt / 0.12);
            int k = shown = typing.Show(Math.Max(0, t - Start));
            double tw = Math.Max(least, right[k] + PadX * 2 + Shut), th = bottom[k] + PadY * 2, a = 1 - Math.Exp(-dt * 20);
            w += (tw - w) * a; h += (th - h) * a;
            bool done = t > End && Math.Abs(tw - w) < 0.3 && Math.Abs(th - h) < 0.3;
            if (done) { w = tw; h = th; }
            card.Width = w; card.Height = h;
            return !done;
        }
    }

    // A stroke revealed along its length, pen-like, with the agent cursor riding the tip.
    class StrokeItem : Item
    {
        readonly List<List<Point>> parts = new List<List<Point>>(); readonly Path path; readonly double total; double drawn = -1; Point tip;
        public Func<Point> Tip; public Rect Bounds;

        public StrokeItem(Msg m, List<Point> p, Color color, double now, Point from, double px)
        {
            string shape = m.S("shape"); double width = m.D("width", 2), lead = AgentCursor.Time((p[0] - from).Length);
            Build(shape, p, m.D("radius") * px, m.D("radius_y", m.D("radius")) * px);
            foreach (var part in parts) total += Len(part);
            Life = m.D("ttl");
            double ms = m.D("ms"); if (ms <= 0) ms = Look.N("motion.stroke"); if (Look.Still) { ms = 1; lead = 0; }
            Start = now + lead; End = Start + ms / 1000;
            if (shape == "highlight") { color = Color.FromArgb(105, color.R, color.G, color.B); width = Math.Max(16, width * 4); }
            path = new Path { Stroke = new SolidColorBrush(color), StrokeThickness = width, StrokeLineJoin = PenLineJoin.Round, StrokeStartLineCap = PenLineCap.Round, StrokeEndLineCap = PenLineCap.Round };
            if (shape != "highlight") path.Effect = Look.Shadow(5, 0.4);
            View = path; tip = parts[0][0]; Tip = delegate { return tip; };
            Bounds = new Rect(parts[0][0], parts[0][0]); foreach (var part in parts) foreach (var q in part) Bounds.Union(q);
        }
        static double Len(List<Point> p) { double s = 0; for (int i = 1; i < p.Count; i++) s += (p[i] - p[i - 1]).Length; return s; }

        void Build(string shape, List<Point> p, double rx, double ry)
        {
            Point a = p[0], b = p[p.Count - 1];
            if (shape == "circle")
            {
                // Slightly more than one turn with a small drift reads as hand-drawn.
                var c = new List<Point>();
                for (int i = 0; i <= 90; i++) { double t = i / 90.0, g = -2.2 + t * Math.PI * 2.12, k = 1 + 0.035 * t; c.Add(new Point(a.X + rx * k * Math.Cos(g), a.Y + ry * k * Math.Sin(g))); }
                parts.Add(c);
            }
            else if (shape == "rect")
                parts.Add(new List<Point> { a, new Point(b.X, a.Y), b, new Point(a.X, b.Y), a });
            else if (shape == "arrow")
            {
                Vector d = b - a; double len = Math.Max(1, d.Length); var nrm = new Vector(-d.Y, d.X) / len; var mid = a + d / 2 + nrm * len * 0.12;
                var s = new List<Point>();
                for (int i = 0; i <= 40; i++) { double t = i / 40.0, u = 1 - t; s.Add(new Point(u * u * a.X + 2 * u * t * mid.X + t * t * b.X, u * u * a.Y + 2 * u * t * mid.Y + t * t * b.Y)); }
                parts.Add(s);
                Vector e = b - mid; e.Normalize(); double head = Math.Min(24, len * 0.35);
                var m1 = new Matrix(); m1.Rotate(150); var m2 = new Matrix(); m2.Rotate(-150);
                parts.Add(new List<Point> { b + e * m1 * head, b, b + e * m2 * head });
            }
            else if (p.Count > 2)
            {
                var s = new List<Point>();                        // Catmull-Rom through freehand points
                for (int i = 0; i < p.Count - 1; i++)
                {
                    Point p0 = p[Math.Max(0, i - 1)], p1 = p[i], p2 = p[i + 1], p3 = p[Math.Min(p.Count - 1, i + 2)];
                    for (int j = 0; j < 12; j++) { double t = j / 12.0; s.Add(new Point(Cr(p0.X, p1.X, p2.X, p3.X, t), Cr(p0.Y, p1.Y, p2.Y, p3.Y, t))); }
                }
                s.Add(b); parts.Add(s);
            }
            else parts.Add(new List<Point> { a, b });
        }
        static double Cr(double a, double b, double c, double d, double t) { return 0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t * t * t); }

        protected override bool Advance(double t)
        {
            double k = Look.Ease((t - Start) / (End - Start)), want = total * k;
            if (want != drawn)
            {
                drawn = want; var g = new StreamGeometry(); double left = want;
                using (var c = g.Open())
                    foreach (var part in parts)
                    {
                        if (left <= 0) break;
                        c.BeginFigure(part[0], false, false); tip = part[0];
                        for (int i = 1; i < part.Count && left > 0; i++)
                        {
                            Vector d = part[i] - part[i - 1]; double l = d.Length;
                            tip = l <= left ? part[i] : part[i - 1] + d * (left / l);
                            c.LineTo(tip, true, true); left -= l;
                        }
                    }
                g.Freeze(); path.Data = g;
            }
            return t < End;
        }
    }

    class AgentCursor
    {
        public readonly Canvas View = new Canvas(); public Color Tint { get { return Look.C(key); } } readonly string key; public Point At;
        readonly Path arrow; readonly Ellipse halo; readonly ScaleTransform wave = new ScaleTransform(1, 1); readonly Border tag; readonly TextBlock name; readonly ScaleTransform press = new ScaleTransform(1, 1);
        Point from, ctrl, to; double t0 = -1, dur; Action done; Func<Point> follow; double f0, f1, pressAt = -1, opacity = 1; string state = "active";
        string label = "";

        public AgentCursor(string c, string text)
        {
            key = c == "" ? "@accent" : c;
            arrow = new Path { Data = Geometry.Parse("M0,0 l5.6,25.2 5.6,-9.8 11.2,-4.2 z"), StrokeThickness = 1.2, StrokeLineJoin = PenLineJoin.Round, Effect = Look.Shadow(4, 0.3), RenderTransform = press }.On(Path.FillProperty, key).On(Path.StrokeProperty, "@cursorEdge");
            name = new TextBlock { FontFamily = Look.Font, FontSize = 10 }.On(TextBlock.ForegroundProperty, "@onTag");
            tag = new Border { CornerRadius = new CornerRadius(6), Padding = new Thickness(6, 3, 7, 4), BorderThickness = new Thickness(1), Child = name }.On(Border.BackgroundProperty, "@tag").On(Border.BorderBrushProperty, "@edge");
            Canvas.SetLeft(tag, 21); Canvas.SetTop(tag, 27);
            halo = new Ellipse { Width = 44, Height = 44, Opacity = .2, RenderTransformOrigin = new Point(.5, .5), RenderTransform = wave }.On(Path.FillProperty, key); Canvas.SetLeft(halo, -16); Canvas.SetTop(halo, -12); View.Children.Add(halo);
            View.Children.Add(arrow); View.Children.Add(tag); Label(text);
        }
        public void Label(string s) { label = s; Paint(); }
        public void State(string s) { state = s; Paint(); }
        void Paint()
        {
            string word = state == "act" ? "acting" : state == "queued" || state == "waiting" ? "waiting" : state == "thinking" ? "still working" : state == "approval" ? "needs approval" : state == "paused" ? "paused" : "";
            name.Text = label + (word == "" ? "" : " · " + word);
            opacity = state == "done" || state == "stopped" || state == "idle" ? 0 : state == "paused" ? 0.55 : 1;
        }
        public void Halt() { t0 = -1; follow = null; pressAt = -1; press.ScaleX = press.ScaleY = 1; if (done != null) { var d = done; done = null; d(); } }
        public static double Time(double len) { return Look.Still || len < 2 ? 0.01 : Look.N("motion.cursor") / 1000 + .04 + Math.Min(.26, len / 3400); }      // far takes a little longer, so the eye can follow
        public void Apply() { Canvas.SetLeft(View, At.X); Canvas.SetTop(View, At.Y); }
        public void Jump(Point p) { t0 = -1; follow = null; At = p; Apply(); }
        public void Press(double t) { pressAt = t; }

        public void Glide(Point p, double now, Action onDone)
        {
            if (done != null) { var d = done; done = null; d(); }
            if (follow == null && t0 >= 0 && (to - p).Length < 2) { done = onDone; return; }      // already on its way there
            follow = null; from = At; to = p; Vector v = to - from; double len = v.Length;
            ctrl = from + v / 2; if (len > 80) ctrl += new Vector(v.Y, -v.X) / len * Math.Min(70, len * .1) * (v.X < 0 ? -1 : 1);      // a slight arc, like a hand
            dur = Time(len); t0 = now; done = onDone;
        }
        public void Follow(Func<Point> tip, double start, double end, double now)
        {
            Glide(tip(), now, null); dur = Math.Max(0.05, start - now); follow = tip; f0 = start; f1 = end;
        }
        public bool Step(double t)
        {
            bool busy = false;
            if (t0 >= 0)
            {
                double raw = (t - t0) / dur, q = Math.Max(0, Math.Min(1, raw)), k = q * q * q * (q * (6 * q - 15) + 10), u = 1 - k; busy = true;
                At = new Point(u * u * from.X + 2 * u * k * ctrl.X + k * k * to.X, u * u * from.Y + 2 * u * k * ctrl.Y + k * k * to.Y);
                if (raw >= 1) { At = to; t0 = -1; if (done != null) { var d = done; done = null; d(); } }
            }
            else if (follow != null) { if (t >= f0) At = follow(); busy = true; if (t > f1) Glide(At + new Vector(20, 20), t, null); }   // step aside so the result is visible
            if (pressAt >= 0)
            {
                double k = (t - pressAt) / 0.22; press.ScaleX = press.ScaleY = 1 - (Look.Still ? 0 : 0.12) * Math.Sin(Math.PI * Math.Min(1, k)); busy = true;
                if (k >= 1) { pressAt = -1; press.ScaleX = press.ScaleY = 1; }
            }
            // While nothing else is heard from Claude the halo breathes, so it does not look stuck.
            double grow = state == "thinking" && !Look.Still ? 1 + .3 * Math.Sin(t * 3.2) : 1; if (grow != 1 || wave.ScaleX != 1) { wave.ScaleX = wave.ScaleY = grow; } if (state == "thinking" && !Look.Still) busy = true;
            View.Opacity += (opacity - View.Opacity) * 0.2; if (Math.Abs(opacity - View.Opacity) > 0.02) busy = true; else View.Opacity = opacity;
            Apply(); return busy;
        }
    }
}
