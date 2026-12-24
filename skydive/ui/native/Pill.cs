using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Automation.Peers;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Shapes;
using System.Windows.Threading;
using Forms = System.Windows.Forms;

namespace SkydiveUi
{
    static class Icons   // 24-unit outlines from assets/design/assets/icons
    {
        public const string Voice = "M5 10v4 M9 7v10 M13 9v6 M17 6v12", Send = "M5 12h14 M13 6l6 6-6 6", Stop = "M8 8h8v8H8z", Close = "M7 7l10 10 M17 7L7 17";
        public static Path Make(string data, double size, double stroke, string color)
        {
            var p = new Path { Data = Geometry.Parse(data), StrokeThickness = stroke, StrokeStartLineCap = PenLineCap.Round, StrokeEndLineCap = PenLineCap.Round, StrokeLineJoin = PenLineJoin.Round, Width = 24, Height = 24 }.On(Path.StrokeProperty, color);
            p.LayoutTransform = new ScaleTransform(size / 24, size / 24); return p;
        }
    }

    // Bottom-centre control. Text mode is a bar; voice mode is the glass bloom. The task pill sits below either one.
    class Pill : Window
    {
        const string Light = "@button", Dark = "@onButton"; Frost frost;
        readonly Voice voice; readonly StackPanel stack = new StackPanel { VerticalAlignment = VerticalAlignment.Bottom, HorizontalAlignment = HorizontalAlignment.Center };
        readonly TextBox input; readonly TextBlock placeholder, hint, title, detail, label, usageText; readonly Path endIcon; readonly Bloom bloom; readonly Grid dock, bloomHost; readonly Reply caption; readonly Buddy buddy = new Buddy(); readonly Snap snap = new Snap(); readonly Lively life = new Lively();
        readonly Border composer, pill, usage, hintBox, captionBox, card, labelHost; readonly Ellipse dot; readonly Button voiceBtn, endBtn, labelBtn, stopBtn, once, session, deny, again;
        readonly Button hide; readonly Thumb grip; readonly StackPanel agents = new StackPanel { HorizontalAlignment = HorizontalAlignment.Center }; readonly Dictionary<string, Border> rows = new Dictionary<string, Border>();
        readonly DispatcherTimer captionTimer = new DispatcherTimer(), arm = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(600) }, turn = new DispatcherTimer(), settle = new DispatcherTimer(DispatcherPriority.Render) { Interval = TimeSpan.FromMilliseconds(90) };
        // Mode, microphone and task phase change independently of each other.
        bool voiceMode, mic, stopping, leaving; string mode = "idle", phase = "idle", task = "", shown = "", fault = "", surface = "practice";
        Action<string> answer; IntPtr previous, handle; string heard = ""; double sure = 1; int hold;
        public Native.Hooks Watch; public bool Hidden; public Action ClearNotes = delegate { };

        static readonly Dictionary<string, string> Words = new Dictionary<string, string> {
            { "idle", "Ready" }, { "listening", "Listening" }, { "observe", "Looking at the screen" }, { "propose", "Thinking about the next step" }, { "validate", "Checking the action" },
            { "act", "Doing the next step" }, { "verify", "Verifying the result" }, { "queued", "Waiting for control" }, { "approval", "Review before continuing" }, { "paused", "Paused · your turn" },
            { "done", "Task complete" }, { "stopped", "Stopped" }, { "error", "Couldn’t verify this" }, { "budget", "Limit reached" }, { "away", "Claude isn’t on the bar" }, { "disconnected", "Disconnected" }, { "mic-denied", "Microphone unavailable" }, { "stopping", "Stopping" }, { "paused-call", "Paused · say “resume”" }, { "stopped-call", "Stopped · say “resume”" } };

        public Pill(Voice v)
        {
            voice = v;
            WindowStyle = WindowStyle.None; AllowsTransparency = true; Background = null; Topmost = true; ShowInTaskbar = false; ShowActivated = false; ResizeMode = ResizeMode.NoResize; Title = "Slipstream composer"; FontFamily = Look.Font; FontSize = Look.N("type.body");
            Content = stack; double cw = Look.N("size.composerWidth"), target = Look.N("size.controlTarget");

            // Text mode
            input = new TextBox { Background = Brushes.Transparent, BorderThickness = new Thickness(0), Padding = new Thickness(0), VerticalContentAlignment = VerticalAlignment.Center, TextWrapping = TextWrapping.Wrap, MaxHeight = 92, MaxLength = 4000 }.On(Control.ForegroundProperty, "@text").On(TextBoxBase.CaretBrushProperty, "@text");
            AutomationProperties.SetName(input, "Task or instruction");
            placeholder = new TextBlock { Text = "Talk or type", Margin = new Thickness(2, 0, 0, 1), VerticalAlignment = VerticalAlignment.Center, IsHitTestVisible = false, TextTrimming = TextTrimming.CharacterEllipsis }.On(TextBlock.ForegroundProperty, "@placeholder");
            var field = new Grid { Background = Brushes.Transparent, Cursor = Cursors.IBeam, MinHeight = target }; field.Children.Add(placeholder); field.Children.Add(input);
            voiceBtn = Tool(Icons.Make(Icons.Voice, 20, 1.6, "@voice"), null, target, target, ToggleMic); Name_(voiceBtn, "Talk (Ctrl+Alt+Space)");
            endIcon = Icons.Make(Icons.Send, 18, 1.7, Dark); endBtn = Tool(endIcon, Light, 28, target, delegate { if (Active) Stop(); else if (Human()) Submit(input.Text, "text"); });
            var bar = new DockPanel(); DockPanel.SetDock(endBtn, Dock.Right); DockPanel.SetDock(voiceBtn, Dock.Right); voiceBtn.VerticalAlignment = endBtn.VerticalAlignment = VerticalAlignment.Bottom; voiceBtn.Margin = new Thickness(0, 0, 4, 0);
            bar.Children.Add(endBtn); bar.Children.Add(voiceBtn); bar.Children.Add(field);
            composer = Box(Look.N("size.composerRadius"), new Thickness(15, 4, 4, 4)); composer.Width = cw; composer.MinHeight = Look.N("size.composerHeight"); composer.Child = bar; Dress(); Theme.Changed += delegate { Dress(); Ends(); }; composer.VerticalAlignment = VerticalAlignment.Bottom;

            // Voice mode
            double hit = Look.N("size.blossomHitArea"); bloom = new Bloom(Look.N("size.blossom"));
            bloomHost = new Grid { Width = hit, Height = hit, Background = Brushes.Transparent, Cursor = Cursors.Hand, Visibility = Visibility.Collapsed, IsHitTestVisible = false, Opacity = 0 }; bloomHost.Children.Add(bloom); Name_(bloomHost, "Voice is on. Click to type instead.");
            bloomHost.MouseLeftButtonUp += delegate { if (!moved) ToText(); };
            dock = new Grid { HorizontalAlignment = HorizontalAlignment.Center }; dock.Children.Add(composer); dock.Children.Add(bloomHost);
            var over = new Canvas { Width = 0, Height = 0, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center, IsHitTestVisible = false }; over.Children.Add(life); life.Live = delegate { return composer.IsVisible ? new Size(composer.ActualWidth, composer.ActualHeight) : new Size(1, 1); }; dock.Children.Add(over);

            // Task pill
            dot = new Ellipse { Width = 4, Height = 4, Margin = new Thickness(0, 1, 7, 0), VerticalAlignment = VerticalAlignment.Center };
            label = new TextBlock { FontSize = Look.N("type.status"), VerticalAlignment = VerticalAlignment.Center, TextTrimming = TextTrimming.CharacterEllipsis }.On(TextBlock.ForegroundProperty, "@text");
            AutomationProperties.SetLiveSetting(label, AutomationLiveSetting.Polite); labelHost = new Border { Child = label, ClipToBounds = true, Width = 0 };
            var words = new StackPanel { Orientation = Orientation.Horizontal }; words.Children.Add(dot); words.Children.Add(labelHost);
            labelBtn = Make(words, null, "@text", new Thickness(12, 0, 13, 0), 15, OpenMenu); labelBtn.Height = Look.N("size.pillHeight") - 2; Name_(labelBtn, "Task menu");
            var glyph = Icons.Make(Icons.Stop, 16, 1.6, Dark); glyph.On(Path.FillProperty, Dark); stopBtn = Tool(glyph, Light, 24, 30, Stop); Name_(stopBtn, "Stop (Ctrl+Alt+Esc)"); stopBtn.Visibility = Visibility.Collapsed;
            var line = new StackPanel { Orientation = Orientation.Horizontal }; line.Children.Add(labelBtn); line.Children.Add(stopBtn);
            pill = Box(18, new Thickness(0)); pill.Height = Look.N("size.pillHeight"); pill.MaxWidth = Look.N("size.pillMaxWidth"); pill.Child = line; pill.Margin = new Thickness(0, 6, 0, 0);
            usageText = new TextBlock { FontSize = Look.N("type.status"), VerticalAlignment = VerticalAlignment.Center }.On(TextBlock.ForegroundProperty, "@usage");
            usage = Box(15, new Thickness(12, 0, 13, 0)); usage.Height = 30; usage.Child = usageText; usage.Margin = new Thickness(0, 6, 0, 0); usage.Visibility = Visibility.Collapsed;

            // Notices, captions, approval
            hint = Line(12, "@notice"); hintBox = Box(12, new Thickness(11, 6, 11, 7)); again = Make("Reset limit", "@primary", "@onPrimary", new Thickness(12, 0, 12, 0), 14, ResetLimit); hintBox.Child = new StackPanel { Children = { hint, again } }; again.FontSize = 12; again.MinHeight = Look.N("size.controlTarget"); again.Margin = new Thickness(0, 6, 0, 0); again.HorizontalAlignment = HorizontalAlignment.Left; again.Visibility = Visibility.Collapsed;
            hintBox.Visibility = Visibility.Collapsed;
            caption = new Reply(Line(Look.N("type.note"), "@text")); captionBox = Box(12, new Thickness(11, 8, 11, 8)); var stage = new Grid(); stage.Children.Add(caption); buddy.Margin = new Thickness(-11, -8, -11, 0); stage.Children.Add(buddy); captionBox.Child = stage; captionBox.Visibility = Visibility.Collapsed;
            title = Line(Look.N("type.note"), "@text"); title.FontWeight = FontWeights.SemiBold; title.TextAlignment = TextAlignment.Left; detail = Line(12, "@muted"); detail.TextAlignment = TextAlignment.Left; detail.Margin = new Thickness(0, 3, 0, 9);
            once = Choice("Approve once", "@primary", "@onPrimary", "once"); session = Choice("", "@soft", "@text", "session"); deny = Choice("Cancel", "@soft", "@text", "deny");
            var buttons = new WrapPanel(); buttons.Children.Add(once); buttons.Children.Add(session); buttons.Children.Add(deny);
            var body = new StackPanel(); body.Children.Add(title); body.Children.Add(detail); body.Children.Add(buttons);
            card = Box(12, new Thickness(11, 9, 11, 5)); card.Child = body; card.On(Border.BorderBrushProperty, "@warnEdge"); card.Visibility = Visibility.Collapsed;

            // Shown while the pointer is over the control
            hide = Tool(Icons.Make(Icons.Close, 14, 2, "@text"), "@close", 18, 24, HideAway); Name_(hide, "Hide Slipstream (Ctrl+Alt+Space brings it back)");
            hide.HorizontalAlignment = HorizontalAlignment.Right; hide.VerticalAlignment = VerticalAlignment.Top; hide.Margin = new Thickness(0, -8, -8, 0); hide.Opacity = 0;
            grip = new Thumb { Width = 20, Height = 20, Cursor = Cursors.SizeNWSE, HorizontalAlignment = HorizontalAlignment.Right, VerticalAlignment = VerticalAlignment.Bottom, Margin = new Thickness(0, 0, -7, -7), Opacity = 0, Focusable = false }; Name_(grip, "Drag to resize");
            var gt = new ControlTemplate(typeof(Thumb)); var gb = new FrameworkElementFactory(typeof(Border)); gb.SetValue(Border.BackgroundProperty, Brushes.Transparent); var gp = new FrameworkElementFactory(typeof(Path)); gp.SetValue(Path.DataProperty, Geometry.Parse("M15 5 A10 10 0 0 1 5 15")); gp.Paint(Shape.StrokeProperty, "@accent"); gp.SetValue(Shape.StrokeThicknessProperty, 2.5); gp.SetValue(Shape.StrokeStartLineCapProperty, PenLineCap.Round); gp.SetValue(Shape.StrokeEndLineCapProperty, PenLineCap.Round); gb.AppendChild(gp); gt.VisualTree = gb; grip.Template = gt;
            double zoom0 = 1, span = 1; Point centre = new Point();
            grip.DragStarted += delegate { zoom0 = zoom; centre = dock.PointToScreen(new Point(dock.ActualWidth / 2, dock.ActualHeight / 2)); span = Math.Max(1, (Forms.Control.MousePosition.X - centre.X)); };
            grip.DragDelta += delegate { zoom = zoom0 * Math.Max(.2, Forms.Control.MousePosition.X - centre.X) / span; if (!placed) { placed = true; } Place(); };
            grip.DragCompleted += delegate { Settle(); Hover(stack.IsMouseOver); };
            dock.Children.Add(hide); dock.Children.Add(grip); stack.MouseEnter += delegate { Hover(true); }; stack.MouseLeave += delegate { Hover(false); };
            foreach (var e in new FrameworkElement[] { dock, pill }) Movable(e);
            dock.Margin = new Thickness(0, 8, 0, 0); composer.Margin = new Thickness(0);

            input.TextChanged += delegate { bool was = placeholder.Visibility == Visibility.Collapsed; Refresh(); if (!was && input.Text != "") Lively.Pop(endBtn, .7); }; input.PreviewKeyDown += Keys;
            field.MouseLeftButtonDown += delegate(object s, MouseButtonEventArgs e) { e.Handled = true; Activate(); input.Focus(); };
            // Buttons join the Tab order only while the composer has focus, so a click never steals focus from an app.
            Activated += delegate { Tabs(true); composer.On(Border.BorderBrushProperty, "@focus"); }; Deactivated += delegate { Tabs(false); composer.On(Border.BorderBrushProperty, "@barEdge"); };
            voice.Partial += delegate(string s) { Pause(1800); Early((heard + " " + s).Trim(), false); };
            voice.Talking += delegate { Pause(1800); }; voice.Began += delegate { if (heard != "") Pause(1000); };      // going on after a short stop
            voice.Final += Heard; turn.Tick += delegate { if (voice.Reading) Pause(200); else EndTurn(); };
            voice.Command += delegate(string s) { Spoken(s); };
            voice.Level += delegate(double l) { bloom.Set(l); life.Set(l); };
            voice.Problem += delegate(string s) { fault = "mic-denied"; ToText(); Notice(s, 8); Queue(); };
            captionTimer.Tick += delegate { captionTimer.Stop(); buddy.End(); Reveal(captionBox, false); }; settle.Tick += delegate { settle.Stop(); ShowPhase(); }; gotTimer.Tick += delegate { Got(false); };
            arm.Tick += delegate { arm.Stop(); once.IsEnabled = session.IsEnabled = true; };
            SourceInitialized += delegate { handle = new WindowInteropHelper(this).Handle; Hidden = Native.Prepare(this, false); HwndSource.FromHwnd(handle).AddHook(Hook); Restore(); Place(); };
            SystemParameters.StaticPropertyChanged += delegate(object s, System.ComponentModel.PropertyChangedEventArgs e) { if (e.PropertyName == "WorkArea") Place(); };
            Microsoft.Win32.SystemEvents.DisplaySettingsChanged += delegate { Dispatcher.BeginInvoke(new Action(Place)); };
            Loaded += delegate { Look.Enter(composer); Look.Enter(pill); ShowPhase(); };
            Brand.Human = delegate { return Program.Test || Human(); };
            composer.LayoutUpdated += delegate { Glass(); }; LocationChanged += delegate { Glass(); }; IsVisibleChanged += delegate { Glass(); };
            Microsoft.Win32.SystemEvents.UserPreferenceChanged += delegate { Dispatcher.BeginInvoke(new Action(delegate { if (Theme.Frosted != Frost.Allowed) Theme.Use(Theme.Name); })); };
            Refresh();
        }

        // ------------------------------------------------------------ theme
        void Dress()
        {
            composer.On(Border.BackgroundProperty, "@bar").On(Border.BorderBrushProperty, IsActive ? "@focus" : "@barEdge");
            composer.Effect = Theme.Frosted ? null : Look.Shadow(12, 0.22);      // a shadow would show through the glass
            Glass();
        }
        // The blur follows the finished text bar, and is away while the bar changes shape.
        void Glass()
        {
            bool on = Theme.Frosted && !voiceMode && !leaving && IsVisible && handle != IntPtr.Zero && composer.IsVisible && composer.Opacity > .9 && Math.Abs(composer.ActualWidth - Look.N("size.composerWidth")) < .5;
            if (!on) { if (frost != null) frost.Off(); return; }
            if (frost == null && (frost = Frost.Make()) == null) { Theme.Use(Theme.Name); return; }
            var a = composer.PointToScreen(new Point(0, 0)); var b = composer.PointToScreen(new Point(composer.ActualWidth, composer.ActualHeight)); frost.Under(handle, a, b, Look.N("size.composerRadius") * (b.X - a.X) / composer.ActualWidth);
        }

        // ------------------------------------------------------------ place and size
        // The anchor is the bottom centre of the control, or its top centre when it sits in the upper half of a
        // monitor. Notices and approvals then open towards the middle, so they are never pushed off the screen.
        public static string Saved = ""; const double Room = 24; double ax, ay, zoom = 1; bool placed, top, moved; Point pressAt;
        void Place()
        {
            var src = PresentationSource.FromVisual(this); if (src == null) return; double k = src.CompositionTarget.TransformToDevice.M11, cw = Look.N("size.composerWidth");
            var a = (placed ? Forms.Screen.FromPoint(new System.Drawing.Point((int)ax, (int)ay)) : Forms.Screen.PrimaryScreen).WorkingArea;
            if (!placed) { ax = a.Left + a.Width / 2.0; ay = a.Bottom - Look.N("size.safeEdge") * k; top = false; }
            zoom = Math.Max(.8, Math.Min(Math.Min(2, a.Width / k / (cw + 16)), zoom)); double half = (cw / 2 + 6) * zoom * k, need = 118 * zoom * k;
            ax = Clamp(ax, a.Left + half, a.Right - half); ay = top ? Clamp(ay, a.Top, a.Bottom - need) : Clamp(ay, a.Top + need, a.Bottom - 4);
            stack.LayoutTransform = new ScaleTransform(zoom, zoom); stack.VerticalAlignment = top ? VerticalAlignment.Top : VerticalAlignment.Bottom;
            var order = top ? new UIElement[] { dock, pill, usage, agents, hintBox, snap, captionBox, card } : new UIElement[] { card, captionBox, snap, hintBox, agents, dock, pill, usage };
            if (stack.Children.Count == 0 || stack.Children[0] != order[0]) { stack.Children.Clear(); foreach (var e in order) stack.Children.Add(e); }
            double w = (cw + 2 * Room) * zoom, h = Math.Min(620 * zoom, a.Height / k); Width = w; Height = h;
            Native.SetWindowPos(handle, IntPtr.Zero, (int)Math.Round(ax - w * k / 2), (int)Math.Round(top ? ay : ay - h * k), (int)Math.Round(w * k), (int)Math.Round(h * k), 0x14);
        }
        static double Clamp(double v, double lo, double hi) { return Math.Max(lo, Math.Min(Math.Max(lo, hi), v)); }
        // After a drag: remember the spot, and keep the control where it was let go.
        void Settle()
        {
            UpdateLayout(); var c = dock.PointToScreen(new Point(dock.ActualWidth / 2, dock.ActualHeight / 2)); var a = Forms.Screen.FromPoint(new System.Drawing.Point((int)c.X, (int)c.Y)).WorkingArea; FrameworkElement last = usage.IsVisible ? usage : pill;
            top = c.Y < a.Top + a.Height / 2.0; ax = c.X; ay = top ? dock.PointToScreen(new Point(0, -8)).Y : last.PointToScreen(new Point(0, last.ActualHeight)).Y; placed = true; Place(); Keep();
        }
        void Keep() { Wire.Event("place", "at", placed ? string.Format(System.Globalization.CultureInfo.InvariantCulture, "{0:0},{1:0},{2:0.###},{3}", ax, ay, zoom, top ? 1 : 0) : ""); }
        void Restore()
        {
            var s = Saved.Split(','); double x, y, z; var c = System.Globalization.CultureInfo.InvariantCulture; var n = System.Globalization.NumberStyles.Float;
            if (s.Length == 4 && double.TryParse(s[0], n, c, out x) && double.TryParse(s[1], n, c, out y) && double.TryParse(s[2], n, c, out z) && Math.Abs(x) < 1e5 && Math.Abs(y) < 1e5) { ax = x; ay = y; zoom = z; top = s[3] == "1"; placed = true; }
        }
        void MoveTo(double x, double y, double z) { ax = x; ay = y; zoom = z; placed = true; Place(); Settle(); }
        // To the same spot on another display. Its scaling can differ, and that is known only once the window is there: place it twice.
        public void Over(double x, double y)
        {
            var from = Forms.Screen.FromPoint(new System.Drawing.Point((int)ax, (int)ay)).WorkingArea; var s = Forms.Screen.FromPoint(new System.Drawing.Point((int)x, (int)y)); var to = s.WorkingArea; if (from == to) return;
            ax = to.Left + (ax - from.Left) * to.Width / from.Width; ay = top ? to.Top + (ay - from.Top) * to.Height / from.Height : to.Bottom - (from.Bottom - ay) * to.Height / from.Height; placed = true;
            Place(); Dispatcher.BeginInvoke(DispatcherPriority.ContextIdle, new Action(delegate { Place(); Keep(); }));
        }
        void ResetPlace() { placed = false; zoom = 1; Place(); Keep(); }

        // Drag from anywhere on the bar, bloom or pill. A press without movement is still a click.
        void Movable(FrameworkElement e)
        {
            e.PreviewMouseLeftButtonDown += delegate(object s, MouseButtonEventArgs m) { moved = false; pressAt = m.GetPosition(this); };
            e.PreviewMouseMove += delegate(object s, MouseEventArgs m)
            {
                if (m.LeftButton != MouseButtonState.Pressed || moved || grip.IsMouseCaptureWithin || input.Text != "" && input.IsMouseOver || (m.GetPosition(this) - pressAt).Length < 5) return;
                moved = true; m.Handled = true; Mouse.Capture(null); try { DragMove(); } catch (InvalidOperationException) { return; } Settle();
            };
        }
        void Hover(bool on) { if (on || !grip.IsMouseCaptureWithin) { Look.Fade(hide, on ? 1 : 0, 120); Look.Fade(grip, on ? 1 : 0, 120); } }
        // Off the screen, still running. Work pauses, because Stop must stay in view while anything is happening.
        void HideAway() { if (Active) { Answer("deny"); Wire.Event("pause"); } ToText(); ClearNotes(); Hide(); }
        public void Unhide() { if (IsVisible) return; Show(); Place(); }

        // Where the controls are on screen, so notes can keep clear of them.
        public Rect Controls() { return stack.ActualWidth == 0 ? Rect.Empty : new Rect(stack.PointToScreen(new Point(0, 0)), stack.PointToScreen(new Point(stack.ActualWidth, stack.ActualHeight))); }
        void Tabs(bool on) { foreach (var b in new[] { voiceBtn, endBtn, labelBtn, stopBtn, once, session, deny }) b.Focusable = on; }
        static void Name_(FrameworkElement e, string n) { if ((string)e.ToolTip == n) return; e.ToolTip = n; AutomationProperties.SetName(e, n); }
        bool Halted { get { return mode == "paused" || mode == "stopped"; } }
        bool Active { get { return mode == "working" && !stopping || answer != null; } }

        IntPtr Hook(IntPtr h, int msg, IntPtr w, IntPtr l, ref bool handled)
        {
            if (msg == 0x21)
            {
                handled = true; IntPtr fg = Native.GetForegroundWindow(); if (fg != handle) previous = fg;
                var p = Mouse.GetPosition(input); return new IntPtr(!voiceMode && p.X > -4 && p.X < input.ActualWidth + 4 && p.Y > -12 && p.Y < input.ActualHeight + 12 ? 1 : 3);
            }
            return IntPtr.Zero;
        }

        static Border Box(double r, Thickness pad) { return new Border { BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(r), Padding = pad, Margin = new Thickness(0, 6, 0, 0), HorizontalAlignment = HorizontalAlignment.Center, Effect = Look.Shadow(12, 0.22), RenderTransformOrigin = new Point(.5, .5) }.On(Border.BackgroundProperty, "@panel").On(Border.BorderBrushProperty, "@edge"); }
        static TextBlock Line(double size, string color) { return new TextBlock { FontSize = size, TextWrapping = TextWrapping.Wrap, MaxWidth = Look.N("size.pillMaxWidth") - 24, TextAlignment = TextAlignment.Center }.On(TextBlock.ForegroundProperty, color); }
        static Button Make(object content, string bg, string fg, Thickness pad, double radius, Action click)
        {
            var t = new ControlTemplate(typeof(Button)); var b = new FrameworkElementFactory(typeof(Border), "b"); b.SetValue(Border.CornerRadiusProperty, new CornerRadius(radius)); b.SetValue(Border.PaddingProperty, pad); b.Paint(Border.BackgroundProperty, bg ?? "#00FFFFFF");
            var c = new FrameworkElementFactory(typeof(ContentPresenter)); c.SetValue(HorizontalAlignmentProperty, HorizontalAlignment.Center); c.SetValue(VerticalAlignmentProperty, VerticalAlignment.Center); b.AppendChild(c); t.VisualTree = b;
            var hover = new Trigger { Property = IsMouseOverProperty, Value = true }; hover.Setters.Add(Theme.Set(Border.BackgroundProperty, bg == null ? "@hover" : bg + "Hover", "b")); t.Triggers.Add(hover);
            var dim = new Trigger { Property = IsEnabledProperty, Value = false }; dim.Setters.Add(new Setter(OpacityProperty, 0.4)); t.Triggers.Add(dim);
            var ring = new ControlTemplate(typeof(Control)); var r = new FrameworkElementFactory(typeof(Rectangle)); r.Paint(Shape.StrokeProperty, "@accent"); r.SetValue(Shape.StrokeThicknessProperty, 2.0); r.SetValue(Rectangle.RadiusXProperty, radius); r.SetValue(Rectangle.RadiusYProperty, radius); ring.VisualTree = r;
            var fs = new Style(); fs.Setters.Add(new Setter(Control.TemplateProperty, ring));
            var btn = new Button { Content = content, Template = t, Focusable = false, Cursor = Cursors.Hand, FocusVisualStyle = fs }.On(Control.ForegroundProperty, fg);
            btn.Click += delegate { click(); }; return btn;
        }
        // The visible circle can be smaller than the area that takes the click.
        static Button Tool(Path icon, string bg, double visible, double hit, Action click)
        {
            var face = new Border { Width = visible, Height = visible, CornerRadius = new CornerRadius(visible / 2), Child = icon }.On(Border.BackgroundProperty, bg ?? "#00FFFFFF");
            icon.HorizontalAlignment = HorizontalAlignment.Center; icon.VerticalAlignment = VerticalAlignment.Center;
            var b = Make(face, null, "@text", new Thickness(0), hit / 2, click); b.Width = b.Height = hit; b.PreviewMouseLeftButtonDown += delegate { Lively.Pop(face, .72); }; return b;
        }
        Button Choice(string text, string bg, string fg, string value)
        {
            var b = Make(text, bg, fg, new Thickness(11, 0, 11, 0), 14, delegate { if (value == "deny" || Human()) Answer(value); else Notice("Approvals need your own mouse or keyboard.", 5); });
            b.FontSize = 12; b.MinHeight = Look.N("size.controlTarget"); b.Margin = new Thickness(0, 0, 6, 5); return b;
        }

        // Injected clicks and keys (from any automation, Claude's included) cannot approve, resume or speak for you.
        bool Human() { return Watch != null && Watch.RecentPhysical(); }
        // Counting starts again from zero. Only a person can do this: Claude has no tool for it, and made-up clicks do not count.
        void ResetLimit() { if (Brand.Human()) Wire.Event("limit_reset"); else Notice("Resetting the limit needs your own mouse or keyboard.", 5); }
        void Keys(object s, KeyEventArgs e)
        {
            if (e.Key == Key.Enter && Keyboard.Modifiers == ModifierKeys.None)
            {
                e.Handled = true;
                if (Watch == null || Watch.LastKeyInjected) { Notice("Automated typing can't send messages here.", 5); return; }
                Submit(input.Text, "text");
            }
            else if (e.Key == Key.Escape) { e.Handled = true; Back(); }
        }
        void Back() { Keyboard.ClearFocus(); if (previous != IntPtr.Zero && IsActive) Native.SetForegroundWindow(previous); }
        void Submit(string s, string source, bool unsure = false)
        {
            s = s.Trim(); if (s == "") return; if (source == "text") input.Text = "";
            if (source == "voice") life.Spoken(); else if (composer.IsVisible && !voiceMode) { life.Send(s, new Size(composer.ActualWidth, composer.ActualHeight), Middle(endBtn)); Lively.Fly(endIcon); if (!Look.Still) { var late = new DoubleAnimationUsingKeyFrames { FillBehavior = FillBehavior.Stop }; late.KeyFrames.Add(new DiscreteDoubleKeyFrame(0, TimeSpan.Zero)); late.KeyFrames.Add(new DiscreteDoubleKeyFrame(0, TimeSpan.FromMilliseconds(320))); late.KeyFrames.Add(new LinearDoubleKeyFrame(1, TimeSpan.FromMilliseconds(560))); placeholder.BeginAnimation(OpacityProperty, late); } }
            Wire.Event("user_message", "text", s, "source", source, "unsure", unsure); if (source == "text") Sound.Play("sent"); if (source == "text") Back();
        }
        Point Middle(FrameworkElement e) { var p = e.TranslatePoint(new Point(e.ActualWidth / 2, e.ActualHeight / 2), dock); return new Point(p.X - dock.ActualWidth / 2, p.Y - dock.ActualHeight / 2); }
        // "Stopped" appears only once the harness confirms it.
        public void Stop() { Stop(""); }
        void Stop(string by) { if (!voiceMode) Mute(); voice.Forget(); heard = ""; turn.Stop(); stopping = true; ShowPhase(); Answer("deny"); Wire.Event("stop", "by", by); }

        void OpenMenu()
        {
            var items = new List<string[]>();
            if (task != "" && mode != "idle") items.Add(new[] { "", task });
            if (Halted) items.Add(new[] { "resume", "Resume" }); else if (Active) items.Add(new[] { "pause", "Pause" });
            items.Add(voiceMode ? new[] { "type", "Hang up and type" } : new[] { "talk", "Talk to Claude" });
            if (task != "" || mode == "budget") items.Add(new[] { "limit", "Reset limit" });
            if (task != "") items.Add(new[] { "undo", "Undo last step" }); items.Add(new[] { "replay", "Watch the replay" });
            items.Add(new[] { "clear", "Clear notes" }); if (placed) items.Add(new[] { "reset", "Reset position and size" });
            items.Add(new[] { "sound", "Sound effects: " + Sound.Title }); items.Add(new[] { "hide", "Hide" });
            Brand.Show(labelBtn, items, delegate(string id)
            {
                if (id == "pause") Wire.Event("pause"); else if (id == "resume") { if (Brand.Human()) Wire.Event("resume"); } else if (id == "limit") ResetLimit();
                else if (id == "undo") { if (Brand.Human()) Wire.Event("user_message", "text", "Undo your last step.", "source", "menu", "unsure", false); } else if (id == "replay") { if (Brand.Human()) Wire.Event("replay"); }
                else if (id == "type") ToText(); else if (id == "talk") ToggleMic(); else if (id == "clear") ClearNotes(); else if (id == "reset") ResetPlace(); else if (id == "sound") Sound.Next(); else if (id == "hide") HideAway(); else Brand.Pick(id);
            });
        }

        // ------------------------------------------------------------ text and voice
        public void ToggleMic()
        {
            if (voiceMode && voice.On) { ToText(); return; }
            Unhide(); fault = ""; if (!voiceMode) life.Answer(new Size(composer.ActualWidth, composer.ActualHeight), Middle(voiceBtn)); SetMode(true); if (!voice.On) voice.Toggle(); if (!voice.On) return;
            Listen(true); Sound.Play("open"); Wire.Event("mic", "on", true);
        }
        void Listen(bool on) { mic = on; bloom.Listen(on); Name_(bloomHost, on ? "On a call with Claude. Click to hang up and type." : "Microphone is off. Click to type instead."); Queue(); }
        void Mute() { if (voice.On) { voice.Toggle(); Wire.Event("mic", "on", false); } if (mic) Listen(false); }
        void ToText() { if (mic) { Sound.Play("close"); life.HangUp(); } EndTurn(); Mute(); SetMode(false); }

        // A call: the line stays open while Claude works, pauses or stops, until the person hangs up. Phrases are
        // joined until they stop talking. Unclear speech is sent marked as unclear, so Claude checks before acting on it.
        void Pause(int ms) { turn.Stop(); turn.Interval = TimeSpan.FromMilliseconds(ms); turn.Start(); }
        void Heard(string s, double confidence)
        {
            if (confidence < .2) { if (heard == "") Notice("I didn’t catch that.", 3); return; }        // a cough or a door, not words
            heard = (heard + " " + s).Trim(); sure = Math.Min(sure, confidence); Pause(Quick ? 120 : Unfinished(heard) ? 1300 : 400); if (sure > .45) Early(heard, true);
        }
        // "Open YouTube and" is not the end of a request, however long the breath after it.
        static readonly HashSet<string> Joins = new HashSet<string>("and or but so then the a an to of for with in on at from by into about like my your his her their our this that these those is are was um uh er because if when while as go can could would will please just also some no wait actually".Split(' '));
        static bool Unfinished(string s) { s = s.TrimEnd(); return s.EndsWith(",") || s.EndsWith("-") || s.EndsWith("…") || s.EndsWith("...") || Joins.Contains(Ear.Bare(s.Substring(s.LastIndexOf(' ') + 1))); }
        // Words that are settled go to Claude while the person is still talking, so work can start. Live words count once two
        // readings in a row agree on them, without the last two, which are often half said. The whole turn follows at its end.
        string[] seen = new string[0]; int told;
        void Early(string s, bool phrase)
        {
            if (Quick || Halted || stopping) return;
            var w = s.Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries); int n = 0;
            if (phrase) { n = w.Length; if (n < 3 || n <= told) return; }
            else
            {
                while (n < w.Length - 2 && n < seen.Length && Ear.Bare(w[n]) == Ear.Bare(seen[n])) n++;
                seen = w; if (n < told + 5) return;
            }
            told = n; Wire.Event("user_talking", "text", string.Join(" ", w, 0, n));
        }
        void Whole() { if (told > 0 && heard == "") Wire.Event("user_talking", "text", ""); told = 0; seen = new string[0]; }
        public bool Quick;                                      // a screenshot box is up: each short phrase counts at once
        void EndTurn()
        {
            turn.Stop(); Whole(); if (heard == "") return;
            if (Halted || stopping) { Notice("Say “resume” to go on with that.", 8); return; }      // background talk must not restart work
            string s = heard; bool clear = sure > .45; heard = ""; sure = 1; Submit(s, "voice", !clear);
        }
        void Spoken(string s)
        {
            if (s == "stop") Stop("voice"); else if (s == "pause") Wire.Event("pause", "by", "voice");
            else if (Halted) { Wire.Event("resume"); string w = heard; bool clear = sure > .45; heard = ""; sure = 1; if (w != "") Submit(w, "voice", !clear); }
        }
        void SetMode(bool v)
        {
            if (v == voiceMode) return; voiceMode = v; double ms = Look.N("motion.morph"), hit = bloomHost.Width, cw = Look.N("size.composerWidth"), ch = Look.N("size.composerHeight");
            // The hidden control leaves hit testing and focus at once; only its picture fades.
            composer.IsHitTestVisible = composer.IsEnabled = !v; bloomHost.IsHitTestVisible = v; if (v) Back();
            double fromW = composer.IsVisible ? composer.ActualWidth : hit, fromH = dock.ActualHeight;
            composer.Visibility = bloomHost.Visibility = Visibility.Visible; Look.Fade(composer, v ? 0 : 1, ms * .7); Look.Fade(bloomHost, v ? 1 : 0, ms * .7);
            pill.Margin = new Thickness(0, v ? Look.N("size.voiceGap") : 6, 0, 0);
            Look.Slide(composer, WidthProperty, fromW, v ? hit : cw, v ? hit : cw, ms); Look.Slide(dock, HeightProperty, fromH, v ? hit : Math.Max(ch, 0), v ? hit : double.NaN, ms);
            if (v) Look.Enter(bloom);
            var t = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(Look.Still ? 1 : ms) }; t.Tick += delegate { t.Stop(); if (voiceMode == v) (v ? (UIElement)composer : bloomHost).Visibility = Visibility.Collapsed; }; t.Start();
            ShowPhase();
        }
        void Refresh() { placeholder.Visibility = input.Text != "" ? Visibility.Collapsed : Visibility.Visible; Ends(); }
        void Ends()
        {
            bool a = Active; endIcon.Data = Geometry.Parse(a ? Icons.Stop : Icons.Send); endIcon.On(Path.FillProperty, a ? Dark : "#00FFFFFF"); Name_(endBtn, a ? "Stop (Ctrl+Alt+Esc)" : "Send");
            endBtn.Opacity = a || input.Text.Trim() != "" ? 1 : 0.55; stopBtn.Visibility = voiceMode && a ? Visibility.Visible : Visibility.Collapsed;
        }

        // ------------------------------------------------------------ status
        // Phases can change several times in a few milliseconds; show where they settle.
        void Queue() { settle.Stop(); settle.Start(); }
        // The status mark breathes while Claude is working, so the bar never looks stuck.
        bool beating;
        void Beat(bool on)
        {
            if (Look.Still || on == beating) return; beating = on; var s = new ScaleTransform(1, 1); dot.RenderTransformOrigin = new Point(.5, .5); dot.RenderTransform = s; if (!on) return;
            var a = new DoubleAnimation(.72, 1.2, TimeSpan.FromMilliseconds(620)) { AutoReverse = true, RepeatBehavior = RepeatBehavior.Forever, EasingFunction = new SineEase { EasingMode = EasingMode.EaseInOut } };
            s.BeginAnimation(ScaleTransform.ScaleXProperty, a); s.BeginAnimation(ScaleTransform.ScaleYProperty, a);
        }

        void ShowPhase()
        {
            string p = stopping ? "stopping" : Halted && mic ? mode + "-call" : Halted || mode == "budget" || mode == "away" ? mode : fault != "" ? fault : answer != null ? "approval" : mode == "working" ? (phase == "done" || phase == "idle" || phase == "listen" ? "propose" : phase) : mic ? "listening" : phase == "done" || phase == "error" ? phase : "idle";
            string words; if (!Words.TryGetValue(p, out words)) words = Words["propose"]; if (doing != "" && (p == "act" || p == "validate")) words = doing; if (got && !Halted && !stopping && answer == null && fault == "" && mode != "budget" && mode != "away") words = "Got it · one moment";
            if (p == "idle" && surface != "practice") words += surface == "view" ? " · seeing your screen" : " · your screen";
            Ends(); dot.On(Path.FillProperty, "@" + (p.StartsWith("paused") || p == "approval" || p == "budget" || p == "away" || p == "mic-denied" ? "warning" : p == "error" ? "error" : p == "done" ? "success" : p == "idle" || p.StartsWith("stopped") || p == "stopping" ? "idle" : "accent"));
            string feel = Halted || stopping || !mic ? "rest" : p == "listening" ? "listen" : "think"; bloom.Mood(feel); life.Mood(feel); Beat(p != "idle" && mode == "working" && !Halted && !stopping);
            if (words == shown) return; shown = words;
            label.Text = words; Name_(labelBtn, words + ". Task menu"); label.Measure(new Size(double.PositiveInfinity, 40)); double w = Math.Min(Math.Ceiling(label.DesiredSize.Width) + 1, 215);
            Look.Slide(labelHost, WidthProperty, labelHost.ActualWidth, w, w, Look.N("motion.label")); if (!Look.Still) label.BeginAnimation(OpacityProperty, new DoubleAnimation(0.15, 1, TimeSpan.FromMilliseconds(Look.N("motion.label"))));
            var peer = UIElementAutomationPeer.FromElement(label) ?? UIElementAutomationPeer.CreatePeerForElement(label); if (peer != null) peer.RaiseAutomationEvent(AutomationEvents.LiveRegionChanged);
        }

        public void Status(string m, string h)
        {
            if (m == "stopped" && mode != m) Sound.Play("stopped"); mode = m; if (m == "working") Unhide(); if (Halted || m == "working") stopping = false; if (m == "working") fault = ""; if (m == "budget") Mute();
            again.Visibility = m == "budget" ? Visibility.Visible : Visibility.Collapsed; hold++; if (m == "budget" && h == "") h = "Limit reached for this session."; hint.Text = h; Reveal(hintBox, h != ""); if (Halted || m == "budget") ShowPhase(); else Queue();
        }
        // A message has arrived: say so at once, whatever Claude is doing. The reply takes it away.
        bool got; readonly DispatcherTimer gotTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(6) };
        public void Got(bool on) { if (got == on && !on) return; got = on; gotTimer.Stop(); if (on) { gotTimer.Start(); if (kept) { kept = false; buddy.End(); Reveal(captionBox, false); } } Queue(); }
        string doing = ""; public void Doing(string s) { doing = s.Length > 34 ? s.Substring(0, 33).TrimEnd() + "…" : s; Queue(); }
        public void Surface(string s) { surface = s; Queue(); }
        public void Usage(string s) { if (s != "") usageText.Text = s; Reveal(usage, s != ""); }
        public void Snapped() { if (IsVisible && !leaving && !captionBox.IsVisible && !card.IsVisible) snap.Play(); }
        static void Reveal(FrameworkElement e, bool on) { if (on && e.Visibility != Visibility.Visible) { e.Visibility = Visibility.Visible; Look.Enter(e); } else if (!on) e.Visibility = Visibility.Collapsed; }
        void Notice(string s, int seconds)
        {
            string before = mode == "budget" ? hint.Text : ""; int mine = ++hold; hint.Text = s; Reveal(hintBox, true);
            var t = new DispatcherTimer { Interval = TimeSpan.FromSeconds(seconds) }; t.Tick += delegate { t.Stop(); if (hold == mine) { if (before != "" && mode == "budget") hint.Text = before; else Reveal(hintBox, false); } if (fault != "") { fault = ""; Queue(); } }; t.Start();
        }

        public void TaskRow(Msg m)
        {
            string id = m.S("agent"), st = m.S("status"); if (id == "main") { if (st == "done" && phase != "done") Sound.Play("done"); phase = st; task = m.S("label"); Queue(); return; }
            Border row;
            if (!rows.TryGetValue(id, out row))
            {
                var line = new StackPanel { Orientation = Orientation.Horizontal }; line.Children.Add(new Ellipse { Width = 4, Height = 4, Margin = new Thickness(0, 1, 7, 0), VerticalAlignment = VerticalAlignment.Center });
                line.Children.Add(new TextBlock { FontSize = Look.N("type.status"), MaxWidth = 240, TextTrimming = TextTrimming.CharacterEllipsis }.On(TextBlock.ForegroundProperty, "@text"));
                row = Box(13, new Thickness(11, 4, 12, 5)); row.Margin = new Thickness(0, 5, 0, 0); row.Child = line; rows[id] = row; agents.Children.Add(row); Look.Enter(row);
            }
            var p = (StackPanel)row.Child; ((Ellipse)p.Children[0]).On(Path.FillProperty, m.S("color") == "" ? "@accent" : Theme.Agent(m.S("color")));
            string word = st == "act" ? "acting" : st == "queued" ? "waiting" : st == "done" ? "done ✓" : st == "error" ? "didn’t finish" : st == "paused" || st == "stopped" ? st : st == "approval" ? "needs approval" : st == "observe" ? "looking" : "thinking";
            ((TextBlock)p.Children[1]).Text = m.S("name", id) + " · " + word;
        }
        public void RemoveRow(string id) { Border row; if (rows.TryGetValue(id, out row)) { rows.Remove(id); agents.Children.Remove(row); } }

        bool kept; public void Caption(string s, bool stay = false, double ttl = 0)
        {
            Got(false); snap.End(); Sound.Play("reply"); captionTimer.Stop(); double typed = caption.Say(s); bool play = !Look.Still && s.Length >= 14; double room = play ? buddy.Play(typed) : 6; if (!play) buddy.End(); captionBox.Margin = new Thickness(0, room, 0, 0); captionBox.MinWidth = play && buddy.Own ? buddy.FrameW * 2 + 4 : 0; Reveal(captionBox, true); captionTimer.Interval = TimeSpan.FromSeconds(typed + Math.Max(ttl, Math.Max(5, s.Length / 13.0))); kept = stay; if (!stay) captionTimer.Start();
        }
        public void Approve(Msg m, Action<string> done)
        {
            Answer("deny"); Unhide(); answer = done; title.Text = m.S("title"); detail.Text = m.S("detail"); once.Content = m.S("yes", "Approve once"); string s = m.S("session"); session.Content = s; session.Visibility = s == "" ? Visibility.Collapsed : Visibility.Visible;
            card.Width = detail.Text.Length > 130 ? Look.N("size.composerWidth") : Look.N("size.noteMaxWidth");      // a long message must be readable before it is approved
            once.IsEnabled = session.IsEnabled = Program.Test; if (!Program.Test) arm.Start();          // no accidental click on a card that just appeared
            Reveal(card, true); ShowPhase(); Sound.Play("ask");
        }
        void Answer(string a) { if (answer == null) return; var d = answer; answer = null; Reveal(card, false); Queue(); d(a); }
        public void CancelApproval(string a) { Answer(a); }
        public void Leave() { leaving = true; Glass(); Look.Exit(stack); }

        public void TestInput(string what, string text)
        {
            if (what == "message") Submit(text, "text"); else if (what == "tap") { life.Answer(new Size(composer.ActualWidth, composer.ActualHeight), Middle(voiceBtn)); SetMode(true); Listen(true); } else if (what == "hear") voice.Hear(text); else if (what == "stop") Stop(); else if (what == "resume" || what == "pause") Wire.Event(what);
            else if (what.StartsWith("menu:")) Brand.Pick(what.Substring(5)); else if (what == "menu") OpenMenu(); else if (what == "limit") ResetLimit(); else if (what == "hide") HideAway(); else if (what == "show") Unhide(); else if (what == "hover") Hover(text == "1"); else if (what == "reset") ResetPlace(); else if (what == "sound") Sound.Next(); else if (what == "buddy") Buddy.Forced = int.Parse(text);
            else if (what == "move") { var q = Array.ConvertAll(text.Split(','), z => double.Parse(z, System.Globalization.CultureInfo.InvariantCulture)); MoveTo(q[0], q[1], q[2]); } else if (what == "draft") input.Text = text;
            else if (what == "heard") { var q = text.Split(new[] { '|' }, 2); Heard(q[1], double.Parse(q[0], System.Globalization.CultureInfo.InvariantCulture)); } else if (what.StartsWith("spoken:")) Spoken(what.Substring(7)); else if (what == "voice") { double v; if (double.TryParse(text, System.Globalization.NumberStyles.Any, System.Globalization.CultureInfo.InvariantCulture, out v)) { SetMode(v >= 0); if (mic != v >= 0) Listen(v >= 0); bloom.Set(v); life.Set(v); } } else Answer(what);
        }
        public object Snapshot()
        {
            var m = new Dictionary<string, object>(); m["visible"] = IsVisible; if (!IsVisible) return m; double k = PresentationSource.FromVisual(this).CompositionTarget.TransformToDevice.M11; var a = SystemParameters.WorkArea; var last = usage.IsVisible ? usage : pill;
            m["speech"] = voice.Kind; m["snap"] = new object[] { snap.On, snap.Played }; m["buddy"] = buddy.Scene; m["buddy_own"] = buddy.Own; m["room"] = captionBox.Margin.Top; m["sound"] = new[] { Sound.Set, Sound.Last }; m["theme"] = Theme.Name; m["bar_color"] = composer.Background.ToString(); m["ink"] = label.Foreground.ToString(); m["frost"] = frost != null && frost.Shown; m["frosted"] = Theme.Frosted; m["phase"] = shown; m["mode"] = voiceMode ? "voice" : "text"; m["mic"] = mic; m["composer"] = composer.IsVisible ? new[] { composer.ActualWidth, composer.ActualHeight } : null; m["composer_live"] = composer.IsHitTestVisible && composer.IsEnabled && composer.IsVisible;
            m["bloom"] = bloomHost.IsVisible ? new[] { bloom.ActualWidth, bloomHost.ActualWidth } : null; m["shape"] = bloom.Shape(); m["life"] = life.State(); m["pill"] = new[] { pill.ActualWidth, pill.ActualHeight }; m["end"] = Active ? "stop" : "send"; m["pill_stop"] = stopBtn.IsVisible;
            m["below"] = a.Bottom - last.PointToScreen(new Point(0, last.ActualHeight)).Y / k; m["gap"] = pill.PointToScreen(new Point(0, 0)).Y / k - dock.PointToScreen(new Point(0, dock.ActualHeight)).Y / k; m["rows"] = rows.Count; m["zoom"] = zoom; m["top"] = top; var d = Controls(); m["dock"] = new[] { d.X, d.Y, d.Width, d.Height }; m["bar"] = new[] { dock.PointToScreen(new Point(0, 0)).X, dock.PointToScreen(new Point(0, 0)).Y, dock.PointToScreen(new Point(dock.ActualWidth, 0)).X }; m["still"] = Look.Still; m["usage"] = usage.IsVisible ? usageText.Text : ""; m["hint"] = hintBox.IsVisible ? hint.Text : ""; m["caption"] = captionBox.IsVisible ? caption.Text : ""; m["menu"] = Brand.Open; m["reset"] = again.IsVisible; return m;
        }
    }
}
