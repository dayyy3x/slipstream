using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Shapes;
using Forms = System.Windows.Forms;

namespace SkydiveUi
{
    // The menu behind the task pill and the tray icon. The app handles the choices, not this window.
    static class Brand
    {
        public static Func<bool> Human = delegate { return false; }; public static string Surface = "practice"; public static bool Open;
        public static List<string[]> Tasks = new List<string[]>();                 // id, title
        public static System.IO.Stream Resource(string n) { return Assembly.GetExecutingAssembly().GetManifestResourceStream(n); }
        public static void Pick(string id) { if (Human()) Wire.Event("menu", "item", id); }

        public static List<string[]> App()
        {
            var a = new List<string[]>(); if (!Program.App) return a;
            foreach (var t in Tasks) a.Add(new[] { "task:" + t[0], "Continue: " + (t[1].Length > 34 ? t[1].Substring(0, 34) + "…" : t[1]) });
            if (Tasks.Count > 0) a.Add(new[] { "forget", "Clear saved tasks" });
            a.Add(new[] { "demo", "Run the practice demo" });
            a.Add(new[] { "screen", Surface == "practice" ? "Let Claude use my screen…" : "Go back to practice mode" });
            a.Add(new[] { "signin", "Sign in to Claude…" }); a.Add(new[] { "quit", "Quit Slipstream" }); return a;
        }

        public static void Show(FrameworkElement at, List<string[]> items, Action<string> pick)
        {
            var app = App(); int mine = items.Count; items.AddRange(app);
            var menu = new ContextMenu { PlacementTarget = at, Placement = PlacementMode.Top, VerticalOffset = -6, FontFamily = Look.Font, FontSize = Look.N("type.status"), HasDropShadow = false }.On(Control.ForegroundProperty, "@text");
            var t = new ControlTemplate(typeof(ContextMenu)); var b = new FrameworkElementFactory(typeof(Border)); b.Paint(Border.BackgroundProperty, "@panel"); b.SetValue(Border.CornerRadiusProperty, new CornerRadius(14)); b.SetValue(Border.PaddingProperty, new Thickness(5)); b.Paint(Border.BorderBrushProperty, "@line"); b.SetValue(Border.BorderThicknessProperty, new Thickness(1));
            b.AppendChild(new FrameworkElementFactory(typeof(ItemsPresenter))); t.VisualTree = b; menu.Template = t;
            for (int i = 0; i < items.Count; i++)
            {
                if (i == mine) menu.Items.Add(new Rectangle { Height = 1, Margin = new Thickness(8, 4, 8, 4) }.On(Rectangle.FillProperty, "@line"));
                string id = items[i][0]; var m = new MenuItem { Header = items[i][1], IsEnabled = id != "", Template = Row() }; AutomationProperties.SetName(m, items[i][1]); m.Click += delegate { pick(id); }; menu.Items.Add(m);
            }
            menu.Opened += delegate { Open = true; var h = PresentationSource.FromVisual(menu) as HwndSource; if (h != null && !Program.Capturable) Native.SetWindowDisplayAffinity(h.Handle, 0x11); };
            Action shut = delegate { menu.IsOpen = false; }; Theme.Changed += shut; menu.Closed += delegate { Open = false; Theme.Changed -= shut; }; menu.IsOpen = true;
        }
        static ControlTemplate Row()
        {
            var t = new ControlTemplate(typeof(MenuItem)); var b = new FrameworkElementFactory(typeof(Border), "b"); b.SetValue(Border.BackgroundProperty, Brushes.Transparent); b.SetValue(Border.CornerRadiusProperty, new CornerRadius(9)); b.SetValue(Border.PaddingProperty, new Thickness(10, 7, 14, 7)); b.SetValue(FrameworkElement.MinHeightProperty, Look.N("size.controlTarget"));
            var c = new FrameworkElementFactory(typeof(ContentPresenter)); c.SetValue(ContentPresenter.ContentSourceProperty, "Header"); c.SetValue(FrameworkElement.VerticalAlignmentProperty, VerticalAlignment.Center); b.AppendChild(c); t.VisualTree = b;
            var hi = new Trigger { Property = MenuItem.IsHighlightedProperty, Value = true }; hi.Setters.Add(Theme.Set(Border.BackgroundProperty, "@hover", "b")); t.Triggers.Add(hi);
            var off = new Trigger { Property = UIElement.IsEnabledProperty, Value = false }; off.Setters.Add(new Setter(UIElement.OpacityProperty, .62)); t.Triggers.Add(off); return t;
        }
    }

    // The shape of the voice control: Slipstream's own rounded arrow. Someone may keep another on their own PC, in mark.txt in their
    // .skydive-harness folder: a path in a 24 x 24 box, and, if its points should move one by one, a line with the angles between them.
    static class Mark
    {
        public const string Arrow = "M4.87,6.45 Q4,4 6.45,4.87 L18.81,9.26 Q20.6,9.9 18.92,10.79 L14.93,12.90 Q13.6,13.6 12.90,14.93 L10.79,18.92 Q9.9,20.6 9.26,18.81 Z";
        public static Geometry Shape; public static double[] Cuts;
        public static void Use(string file)
        {
            Shape = null; Cuts = null;
            try
            {
                if (file == "" || !System.IO.File.Exists(file) || new System.IO.FileInfo(file).Length > 20000) return;
                var l = System.IO.File.ReadAllLines(file); var g = Geometry.Parse(l[0].Trim()); var b = g.Bounds;
                if (b.IsEmpty || b.Left < -1 || b.Top < -1 || b.Right > 25 || b.Bottom > 25 || b.Width < 4 || b.Height < 4) return;
                if (l.Length > 1 && l[1].Trim() != "")
                {
                    var c = l[1].Split(',').Select(v => double.Parse(v, System.Globalization.CultureInfo.InvariantCulture)).ToArray(); bool rising = c.Length == 12 && c[0] >= 0 && c[11] < 360;
                    for (int i = 1; rising && i < 12; i++) rising = c[i] > c[i - 1]; if (rising) Cuts = c;
                }
                g.Freeze(); Shape = g;
            }
            catch (Exception) { Shape = null; Cuts = null; }          // a broken file: the arrow
        }
    }

    // The voice control. It is alive for as long as the call is: it makes an entrance, twelve strokes round the arrow draw the last
    // moments of the person's voice, and it idles or thinks in between. Paused, stopped or reduced motion: still.
    class Bloom : Grid
    {
        readonly ScaleTransform pulse = new ScaleTransform(1, 1, 32, 32);
        double level, value; DateTime at, last; bool on, ticking;
        static readonly Random dice = new Random(); static int entrance = -1;
        readonly bool cut = Mark.Shape != null && Mark.Cuts != null;          // the mark's own points move; otherwise the strokes round it do
        readonly ScaleTransform[] rays = new ScaleTransform[12], reach = new ScaleTransform[12]; readonly RotateTransform[] round = new RotateTransform[12];
        readonly RotateTransform sway = new RotateTransform(0, 32, 32), lean = new RotateTransform(0, 12, 12); readonly ScaleTransform inner = new ScaleTransform(.8, .8, 12, 12); readonly TranslateTransform drop = new TranslateTransform(); readonly Path whole;
        readonly double[] heard = new double[7]; double age, step, calm, think, spun; string mood = "listen";

        public Bloom(double size)
        {
            Width = Height = size; IsHitTestVisible = false; RenderTransformOrigin = new Point(.5, .5);
            var place = new TransformGroup(); place.Children.Add(new ScaleTransform(13 / 6.0, 13 / 6.0)); place.Children.Add(new TranslateTransform(6, 6));
            var life = new TransformGroup(); life.Children.Add(pulse); if (cut) life.Children.Add(sway); life.Children.Add(drop);
            var middle = new TransformGroup(); if (!cut) { middle.Children.Add(inner); middle.Children.Add(lean); } middle.Children.Add(place);
            whole = new Path { Data = Mark.Shape ?? Geometry.Parse(Mark.Arrow), RenderTransform = middle }.On(Path.FillProperty, "@mark");
            var all = new Canvas { Width = 64, Height = 64, RenderTransform = life }; all.Children.Add(whole);
            for (int i = 0; i < 12; i++)
            {
                rays[i] = new ScaleTransform(1, 1, 12, 12); var own = new TransformGroup(); Path ray;
                if (cut)
                {
                    double a = Mark.Cuts[i] * Math.PI / 180, b = (Mark.Cuts[(i + 1) % 12] + (i == 11 ? 360 : 0)) * Math.PI / 180; var wedge = new StreamGeometry();
                    using (var g = wedge.Open()) { g.BeginFigure(new Point(12, 12), true, true); for (int k = 0; k <= 4; k++) { double t = a + (b - a) * k / 4; g.LineTo(new Point(12 + 20 * Math.Cos(t), 12 + 20 * Math.Sin(t)), false, false); } }
                    own.Children.Add(rays[i]); ray = new Path { Data = whole.Data, Clip = wedge };
                }
                else
                {
                    reach[i] = new ScaleTransform(1, 1); round[i] = new RotateTransform(i * 30 - 135);          // the first stroke is ahead of the tip
                    own.Children.Add(reach[i]); own.Children.Add(new TranslateTransform(9.2, 0)); own.Children.Add(round[i]); own.Children.Add(new TranslateTransform(12, 12));
                    ray = new Path { Data = new RectangleGeometry(new Rect(0, -.55, 1.1, 1.1), .55, .55), Opacity = .8 };
                }
                own.Children.Add(place); ray.RenderTransform = own; all.Children.Add(ray.On(Path.FillProperty, "@mark"));
            } Children.Add(new Viewbox { Child = all, Width = size, Height = size });
        }
        public void Set(double l) { level = Math.Max(0, Math.Min(1, l)); at = DateTime.Now; }
        public void Listen(bool v) { if (v && !on) { age = step = calm = think = spun = 0; Array.Clear(heard, 0, 7); entrance = entrance < 0 ? dice.Next(3) : (entrance + 1 + dice.Next(2)) % 3; }      // never the same entrance twice in a row
            on = v; level = 0; Opacity = v ? 1 : .72; if (v && !Look.Still && !ticking) { ticking = true; last = DateTime.Now; CompositionTarget.Rendering += Tick; } }
        void Tick(object s, EventArgs e)
        {
            var now = DateTime.Now; double dt = Math.Min(100, (now - last).TotalMilliseconds), want = on && (now - at).TotalMilliseconds <= Look.N("motion.voiceStale") ? level : 0; last = now;
            value += (want - value) * (1 - Math.Exp(-dt / Look.N(want > value ? "motion.voiceAttack" : "motion.voiceRelease"))); if (value < .001) value = 0;
            pulse.ScaleX = pulse.ScaleY = 1 + .045 * value;      // it grows as a whole, never bends
            Live(dt / 1000);
            if (!on && value == 0 && calm < .004) { calm = 0; Rest(); ticking = false; CompositionTarget.Rendering -= Tick; }
        }
        public void Mood(string m) { mood = m; }
        void Rest() { pulse.ScaleX = pulse.ScaleY = 1; sway.Angle = drop.Y = 0; lean.Angle = 0; inner.ScaleX = inner.ScaleY = .8; whole.Opacity = 1; for (int i = 0; i < 12; i++) Draw(i, 1); }
        void Draw(int i, double r) { rays[i].ScaleX = rays[i].ScaleY = Math.Max(0, r); if (cut) return; round[i].Angle = i * 30 - 135 + sway.Angle; reach[i].ScaleX = Math.Max(0, 1 + (r - 1) * 6); reach[i].ScaleY = Math.Max(0, Math.Min(1, r)); }      // a stroke gets longer, not thicker

        static double Spring(double t) { return t <= 0 ? 0 : 1 - Math.Exp(-6.5 * t) * Math.Cos(11 * t); }      // arrives, overshoots a little, settles
        static double Wave(double x) { return .5 + .5 * Math.Sin(2 * Math.PI * x); }

        // One frame. calm fades all invented movement in and out; the voice is added on top of it.
        void Live(double dt)
        {
            age += dt; step += dt; while (step >= .045) { step -= .045; Array.Copy(heard, 0, heard, 1, 6); heard[0] = value; }
            bool still = mood == "rest" || !on; calm += ((still ? 0 : 1) - calm) * (1 - Math.Exp(-dt / (still ? .09 : .35))); think += ((mood == "think" ? 1 : 0) - think) * (1 - Math.Exp(-dt / .25));
            double t = age, quiet = calm * (1 - .7 * value), beat = t % 5.2 - 4.2, wiggle = beat > 0 ? Math.Exp(-4 * beat) * Math.Sin(17 * beat) : 0;      // a small fidget now and then
            spun += dt * calm * (7 + 34 * think + 26 * value);
            double size = 1 + quiet * .045 * (Wave(t / 3.1) * 2 - 1) + .13 * value, angle = calm * (spun % 360 + 13 * wiggle * (1 - think)), fall = 0; bool pieces = false;
            for (int i = 0; i < 12; i++)
            {
                int far = Math.Min(i, 12 - i);                                                                        // the newest sound is at one ray and runs round both sides
                double idle = .09 * Wave(t / 2.3 - i / 12.0) + .05 * Wave(t / 1.37 + i * .37), chase = .34 * Math.Pow(Wave(t / 1.15 - i / 12.0), 5);
                double r = 1 + quiet * (idle * (1 - think) + chase * think) + .5 * heard[far];
                if (t < 1.3 && calm > 0 && entrance == 0) { r *= Spring((t - i * .05) * 1.5); pieces = true; }          // unfurl: ray after ray
                else if (t < 1.3 && entrance == 2) r += .5 * Math.Exp(-5 * t) * Math.Abs(Math.Sin(9 * t + i));          // burst: lands and scatters
                Draw(i, r);
            }
            if (t < 1.3 && entrance == 1) { double s = Spring(t * 1.2); size *= Math.Max(0, s); angle -= 300 * Math.Exp(-5 * t); }        // whirl in
            if (t < 1.3 && entrance == 2) { fall = -15 * Math.Exp(-5 * t) * Math.Abs(Math.Cos(8 * t)); size *= Math.Min(1, .35 + 4 * t); }   // drop and bounce
            if (still) angle = sway.Angle + (Math.Round(sway.Angle / 360) * 360 - sway.Angle) * (1 - Math.Exp(-dt / .12));                  // ease home, the short way
            if (still) spun = angle;
            pulse.ScaleX = pulse.ScaleY = size; sway.Angle = angle; drop.Y = fall; whole.Opacity = pieces && cut ? 0 : 1; if (cut) return;
            // The strokes travel round; the arrow only leans, so it always points somewhere sensible.
            double pop = t < 1.3 && calm > 0 && entrance == 0 ? Spring(t * 1.6) : 1;
            lean.Angle = calm * (4 * Math.Sin(t * 1.1) * (1 - think) + 9 * wiggle * (1 - think) + 10 * think * Math.Sin(t * 2.6)) - (t < 1.3 && entrance == 1 ? 300 * Math.Exp(-5 * t) : 0);
            inner.ScaleX = inner.ScaleY = Math.Max(0, .8 * pop * (1 + .1 * value));
        }

        public double[] Shape() { return new[] { pulse.ScaleX, pulse.ScaleY, sway.Angle, rays.Max(r => r.ScaleX), rays.Min(r => r.ScaleX), entrance }; }
    }

    class Tray : IDisposable
    {
        readonly Forms.NotifyIcon icon;
        public Tray()
        {
            var menu = new Forms.ContextMenuStrip(); menu.Items.Add("…");
            menu.Opening += delegate(object s, System.ComponentModel.CancelEventArgs e) { e.Cancel = false; menu.Items.Clear(); menu.Items.Add("Show Slipstream", null, delegate { Show(); }); foreach (var i in Brand.App()) { string id = i[0]; menu.Items.Add(i[1], null, delegate { Brand.Pick(id); }); } };
            icon = new Forms.NotifyIcon { Icon = Art(), ContextMenuStrip = menu, Visible = true };
            icon.MouseClick += delegate(object s, Forms.MouseEventArgs e) { if (e.Button == Forms.MouseButtons.Left) Show(); }; Theme.Changed += delegate { icon.Icon = Art(); }; Update();
        }
        static System.Drawing.Icon Art() { using (var s = Brand.Resource("logo-claude.ico")) return new System.Drawing.Icon(s, Forms.SystemInformation.SmallIconSize); }
        static void Show() { using (var e = new System.Threading.EventWaitHandle(false, System.Threading.EventResetMode.AutoReset, "Local\\SlipstreamShow")) e.Set(); }
        public void Update() { icon.Text = "Slipstream (" + (Brand.Surface == "practice" ? "practice mode" : Brand.Surface == "view" ? "seeing your screen" : "using your screen") + ")"; }
        public void Dispose() { icon.Visible = false; icon.Dispose(); }
    }
}
