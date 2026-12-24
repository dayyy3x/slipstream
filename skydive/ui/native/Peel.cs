using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace SkydiveUi
{
    // A close-up: the cursor drags out the area, a bright slice crosses it, and the piece peels off the screen and flies to the
    // bar. From the user's Slipstream Peel prototype. Decoration only: the picture is already taken, and nothing waits for it.
    class PeelItem : Item
    {
        const double Before = .45;                              // seconds for the cursor to get there; then it drags, slowly enough to watch
        class Face : FrameworkElement { public Action<DrawingContext> Draw; protected override void OnRender(DrawingContext d) { Draw(d); } }
        readonly Face face; readonly double drag; Stage stage; readonly Rect r; readonly Point goal; readonly Color tint; readonly BitmapSource shot; double u, sel; readonly bool held;      // held: the area was already on show, so it is not dragged out again
        public double Selected { get { return Start + drag; } }

        public PeelItem(Rect area, Point flyTo, Color color, byte[] image, double now, bool ready)
        {
            r = area; goal = flyTo; tint = color; Start = ready ? now : now + Before; drag = ready ? .12 : Math.Min(1.7, 1.1 + (r.Width + r.Height) / 4000); held = ready; End = Start + drag + 2.0; u = -1;
            try { using (var m = new MemoryStream(image)) { shot = BitmapFrame.Create(m, BitmapCreateOptions.IgnoreColorProfile, BitmapCacheOption.OnLoad); shot.Freeze(); } } catch (Exception) { shot = null; }
            View = new System.Windows.Controls.Canvas(); face = new Face { Draw = Render, IsHitTestVisible = false };
        }
        public void Open(Rect pixels, Point corner) { stage = new Stage(face, pixels, corner); }
        public override void Gone() { if (stage != null) { stage.Close(); stage = null; } }
        // Each move has its own speed graph, so nothing travels at an even pace.
        static double Clamp(double x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
        internal static double Ease(double x) { return .5 - .5 * Math.Cos(Math.PI * Clamp(x)); }
        static double Spring(double t, double hz, double damp) { return t <= 0 ? 0 : 1 - Math.Exp(-damp * t) * (Math.Cos(hz * t) + damp / hz * Math.Sin(hz * t)); }      // shoots past, then settles
        static double Whip(double x) { x = Clamp(x); return x * x * x * (x * (6 * x - 15) + 10) * .35 + x * x * x * x * .65; }                                          // slow wind-up, fast finish
        static double Throw(double x) { x = Clamp(x); return x * x * (2.6 * x - 1.6); }                                                                                    // dips back before it goes
        // Where the piece is, in seconds after the selection: up on a spring, then thrown along an arc.
        Point Centre(double v)
        {
            double cx = r.X + r.Width / 2, cy = r.Y + r.Height / 2, lift = Spring(v - .3, 13, 6.5), f = Throw((v - 1.0) / .62), arc = Math.Min(140, Math.Abs(goal.X - cx) * .25 + 50) * Math.Sin(Math.PI * Clamp(f));
            return new Point(cx + (goal.X - cx) * f, cy - 34 * lift * (1 - Clamp(f)) + (goal.Y - cy) * f - arc);
        }
        public Point Tip() { return new Point(r.X + r.Width * sel, r.Y + r.Height * sel); }
        protected override bool Advance(double t)
        {
            sel = held ? 1 : Ease((t - Start) / drag); u = (t - Start - drag) * 1000; if (u >= 0) sel = 1; if (t >= End) Dead = true; face.Opacity = View.Opacity; face.InvalidateVisual(); return true;
        }
        static Brush Paint(Color c, double a) { var b = new SolidColorBrush(Color.FromArgb((byte)(255 * Clamp(a)), c.R, c.G, c.B)); b.Freeze(); return b; }
        static Geometry Shape(string s) { var g = Geometry.Parse(s); g.Freeze(); return g; }

        void Render(DrawingContext d)
        {
            if (sel <= 0) return; double w = r.Width * sel, h = r.Height * sel; var edge = new Pen(Paint(tint, 1), 2);
            if (u < 0)
            {
                d.DrawRectangle(Paint(tint, .08), edge, new Rect(r.X, r.Y, w, h));
                foreach (double x in new[] { 0, w }) foreach (double y in new[] { 0, h }) d.DrawRectangle(Paint(tint, 1), null, new Rect(r.X + x - 4, r.Y + y - 4, 8, 8));
                return;
            }
            double v = u / 1000, cut = Whip(v / .42), lift = Spring(v - .3, 13, 6.5), f = Throw((v - 1.0) / .62), fly = Clamp(f), fade = Ease((v - 1.5) / .14), s = 1 + .035 * lift * (1 - fly) - .86 * fly;
            d.DrawRectangle(Paint(Color.FromRgb(21, 19, 24), .45 * Clamp(lift) * (1 - fly)), null, r);         // a shade where the piece was; the screen stays readable
            if (v > 1.58) { double k = Clamp((v - 1.58) / .4), z = 1 - Math.Pow(1 - k, 4); d.DrawEllipse(Paint(tint, .3 * (1 - k)), new Pen(Paint(tint, .9 * (1 - k)), 2.5 * (1 - k) + .5), goal, 10 + 34 * z, 10 + 34 * z); }       // it lands
            if (fade >= 1) return;
            // It leans into its own speed and stretches along the way it is going.
            var at = Centre(v); var go = (Centre(v + .008) - Centre(v - .008)) / .016; double speed = go.Length, lean = Math.Max(-16, Math.Min(16, go.X * .012)) - 3.5 * lift * (1 - fly), pull = v < 1 ? 0 : Math.Min(.22, speed / 14000), way = Math.Atan2(go.Y, go.X) * 180 / Math.PI;
            d.PushOpacity(1 - fade); d.PushTransform(new TranslateTransform(at.X, at.Y)); var bend = new TransformGroup(); bend.Children.Add(new RotateTransform(lean)); bend.Children.Add(new RotateTransform(-way)); bend.Children.Add(new ScaleTransform(1 + pull, 1 - pull * .6)); bend.Children.Add(new RotateTransform(way)); d.PushTransform(bend); d.PushTransform(new ScaleTransform(s, s)); d.PushTransform(new TranslateTransform(-w / 2, -h / 2));
            for (int i = 6; i > 0 && lift > 0; i--) d.DrawRoundedRectangle(Paint(Colors.Black, .07 * Clamp(lift)), null, new Rect(-i * 3, 12 * lift - i * 2, w + i * 6, h + i * 5), i * 3, i * 3);
            if (shot != null) d.DrawImage(shot, new Rect(0, 0, w, h)); else d.DrawRectangle(Paint(tint, .25), null, new Rect(0, 0, w, h));
            d.DrawRectangle(null, edge, new Rect(0, 0, w, h));
            if (cut > 0 && cut < 1)
            {
                double x = (w + h) * cut; d.PushClip(new RectangleGeometry(new Rect(0, 0, w, h))); var a = new Point(x, 0); var b = new Point(x - h, h);
                d.DrawLine(new Pen(Paint(tint, .25), 22), a, b); d.DrawLine(new Pen(Paint(tint, .5), 10), a, b); d.DrawLine(new Pen(Paint(Color.FromRgb(255, 246, 218), 1), 3.5), a, b); d.Pop();
            }
            double q = Math.Min(Math.Min(w, h), 110) * (.62 * Spring(v - .24, 15, 5) + .05 * Math.Sin(v * 21) * Clamp((v - .5) * 3)) * (1 + .5 * fly);       // springs open and flutters
            if (q > 1)                                          // the corner curls up
            {
                var foil = new LinearGradientBrush { MappingMode = BrushMappingMode.RelativeToBoundingBox, StartPoint = new Point(0, 0), EndPoint = new Point(.6, .6) };
                foil.GradientStops.Add(new GradientStop(Color.FromRgb(171, 109, 85), 0)); foil.GradientStops.Add(new GradientStop(Color.FromRgb(255, 247, 229), .7)); foil.GradientStops.Add(new GradientStop(Color.FromRgb(237, 170, 134), 1));
                d.PushTransform(new TranslateTransform(w, h)); d.PushTransform(new ScaleTransform(q, q)); d.DrawGeometry(Paint(Color.FromRgb(23, 19, 26), 1), null, Under); d.DrawGeometry(foil, null, Curl); d.Pop(); d.Pop();
            }
            for (int i = 0; i < 5; i++) d.Pop();
        }
        static readonly Geometry Under = Shape("M-1,0 L0,0 0,-1 z"), Curl = Shape("M-1,0 Q-1,-0.44 -0.78,-0.78 Q-0.44,-1 0,-1 z");
    }

    // The area of a screenshot while the user says "down a little" or "bigger". It springs to each new place, then rests.
    class FrameItem : Item
    {
        class Face : FrameworkElement { public Action<DrawingContext> Draw; protected override void OnRender(DrawingContext d) { Draw(d); } }
        readonly Face face; readonly Color tint; Stage stage; Rect from, to, at; double t0; bool first;
        public FrameItem(Color c) { tint = c; End = double.MaxValue; View = new System.Windows.Controls.Canvas(); face = new Face { Draw = Render, IsHitTestVisible = false }; }
        public void Open(Rect pixels, Point corner) { stage = new Stage(face, pixels, corner); }
        public override void Gone() { if (stage != null) { stage.Close(); stage = null; } }
        public Point Tip() { return at.BottomRight; }
        public void To(Rect r, double now, bool fresh) { from = fresh ? new Rect(r.X, r.Y, 1, 1) : at; to = r; t0 = fresh ? now + .45 : now; first = fresh; if (fresh) at = from; }
        protected override bool Advance(double t)
        {
            double v = t - t0, k = Look.Still || v > 1.1 ? 1 : 1 - Math.Exp(-9 * v) * (Math.Cos(12 * v) + .75 * Math.Sin(12 * v)); if (first && !Look.Still) k = PeelItem.Ease(v / 1.3);
            Func<double, double, double> mix = delegate(double a, double b) { return a + (b - a) * k; };
            at = new Rect(mix(from.X, to.X), mix(from.Y, to.Y), Math.Max(1, mix(from.Width, to.Width)), Math.Max(1, mix(from.Height, to.Height))); face.Opacity = View.Opacity; face.InvalidateVisual(); return k != 1;
        }
        void Render(DrawingContext d)
        {
            if (at.Width <= 1 && at.Height <= 1) return; var line = new SolidColorBrush(tint); var faint = new SolidColorBrush(Color.FromArgb(14, tint.R, tint.G, tint.B)); d.DrawRectangle(faint, new Pen(line, 2) { DashStyle = new DashStyle(new double[] { 4, 3 }, 0) }, at);
            double n = Math.Min(26, Math.Min(at.Width, at.Height) / 3); var thick = new Pen(line, 5) { StartLineCap = PenLineCap.Round, EndLineCap = PenLineCap.Round };
            foreach (var c in new[] { at.TopLeft, at.TopRight, at.BottomLeft, at.BottomRight })
            { double sx = c.X == at.X ? n : -n, sy = c.Y == at.Y ? n : -n; d.DrawLine(thick, c, new Point(c.X + sx, c.Y)); d.DrawLine(thick, c, new Point(c.X, c.Y + sy)); }
        }
    }

    // A see-through, click-through window the graphics card draws directly. The big overlay is copied through memory each frame,
    // which is fine for notes and too slow for a large moving picture.
    class Stage : Window
    {
        [DllImport("dwmapi.dll")] static extern int DwmExtendFrameIntoClientArea(IntPtr h, int[] m);
        [DllImport("user32.dll")] static extern bool SetLayeredWindowAttributes(IntPtr h, uint key, byte alpha, uint flags);
        public Stage(FrameworkElement what, Rect px, Point corner)
        {
            WindowStyle = WindowStyle.None; ResizeMode = ResizeMode.NoResize; ShowInTaskbar = false; ShowActivated = false; Topmost = true; IsHitTestVisible = false; Focusable = false;
            Background = Brushes.Transparent; Title = "Harness overlay"; Left = px.X; Top = px.Y; Width = 10; Height = 10;
            var c = new System.Windows.Controls.Canvas { ClipToBounds = true }; c.Children.Add(what); what.RenderTransform = new TranslateTransform(-corner.X, -corner.Y); Content = c;
            SourceInitialized += delegate
            {
                var h = new WindowInteropHelper(this).Handle; var src = HwndSource.FromHwnd(h); src.CompositionTarget.BackgroundColor = Colors.Transparent; src.AddHook(Keep);
                Native.Prepare(this, true); Native.SetWindowLong(h, -20, Native.GetWindowLong(h, -20) | 0x80000); SetLayeredWindowAttributes(h, 0, 255, 2); DwmExtendFrameIntoClientArea(h, new[] { -1, -1, -1, -1 });
                if ((Native.GetWindowLong(h, -20) & 0x80020) != 0x80020) { what.Visibility = Visibility.Collapsed; return; }      // clicks would not pass through: show nothing
                Native.SetWindowPos(h, new IntPtr(-1), (int)px.X, (int)px.Y, (int)px.Width, (int)px.Height, 0x10);
            };
            Show();
        }
        // WPF takes the layered style off windows it did not make see-through itself, and clicks pass through only with it.
        static IntPtr Keep(IntPtr h, int msg, IntPtr w, IntPtr l, ref bool handled)
        {
            if (msg == 0x7C && w.ToInt64() == -20) { Marshal.WriteInt32(l, 4, Marshal.ReadInt32(l, 4) | 0x80020); handled = true; }
            return IntPtr.Zero;
        }
    }
}
