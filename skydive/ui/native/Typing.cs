using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Collections.Generic;
using System.Globalization;
using System.Windows.Media;
using System.Windows.Shapes;

namespace SkydiveUi
{
    // Live typing for replies and notes. The real text is laid out once but hidden; this draws each letter where it will end up,
    // rising and fading in with a natural rhythm: quick inside words, a breath after commas and sentences. Then the real text shows.
    class Typing : FrameworkElement
    {
        class Unit { public int Start, End; public double Due; public FormattedText Ink; public Point At; }
        const double Settle = .26;
        readonly TextBlock block; readonly string text; readonly List<Unit> units = new List<Unit>(); readonly int n; bool done, ready; double now; Point origin;
        public readonly double Length;                          // seconds until the last letter has settled

        public Typing(TextBlock b, string s, double seconds)
        {
            block = b; text = s; n = s.Length; IsHitTestVisible = false; double at = 0; block.Text = s;
            for (int i = 0; i < n; )
            {
                int j = i + StringInfo.GetNextTextElement(s, i).Length; char c = s[i];                                  // an emoji or accented letter is one piece
                if (c >= 0x0590 && c < 0x1100) while (j < n && !char.IsWhiteSpace(s[j])) j++;                       // joined-up scripts arrive a word at a time
                bool ends = j >= n || char.IsWhiteSpace(s[j]); units.Add(new Unit { Start = i, End = j, Due = at }); i = j;
                at += ends && ".!?…".IndexOf(c) >= 0 ? 7 : ends && ",;:–—".IndexOf(c) >= 0 ? 3.5 : c == '\n' ? 5 : c == ' ' ? 1.5 : .75 + .5 * ((i * 7919 % 101) / 101.0);
            }
            double last = units.Count > 0 ? units[units.Count - 1].Due : 0, k = last > 0 ? seconds / last : 0; foreach (var u in units) u.Due *= k;
            Length = last * k + Settle; done = Look.Still || n == 0; block.Opacity = done ? 1 : 0;
        }

        void Prepare()
        {
            ready = true; var face = new Typeface(block.FontFamily, block.FontStyle, block.FontWeight, block.FontStretch); var first = block.ContentStart.GetInsertionPosition(LogicalDirection.Forward);
            foreach (var u in units)
            {
                var p = first.GetPositionAtOffset(u.Start, LogicalDirection.Forward); if (p == null || char.IsWhiteSpace(text[u.Start])) continue;
                Rect r = p.GetCharacterRect(LogicalDirection.Forward); if (r.IsEmpty) continue;
                u.Ink = new FormattedText(text.Substring(u.Start, u.End - u.Start), CultureInfo.CurrentUICulture, FlowDirection.LeftToRight, face, block.FontSize, block.Foreground); u.At = new Point(r.X, r.Y + (r.Height - u.Ink.Height) / 2);
            }
        }

        // Draws one moment and returns how many characters have started to appear.
        public int Show(double t)
        {
            if (done) return n; if (t >= Length) { done = true; block.Opacity = 1; InvalidateVisual(); return n; }
            now = t; if (!ready && block.IsArrangeValid && block.ActualWidth > 0) Prepare();
            if (ready) { var up = VisualTreeHelper.GetParent(this) as UIElement; if (up != null && VisualTreeHelper.GetParent(block) == up) origin = block.TranslatePoint(new Point(), this); InvalidateVisual(); }
            int k = 0; foreach (var u in units) { if (u.Due > t) break; k = u.End; } return k;
        }
        protected override void OnRender(DrawingContext d)
        {
            if (done || !ready) return;
            foreach (var u in units)
            {
                if (u.Due > now) break; if (u.Ink == null) continue; double p = Look.Out(Math.Min(1, (now - u.Due) / Settle)); var at = new Point(origin.X + u.At.X, origin.Y + u.At.Y + (1 - p) * 6);
                if (p >= .999) d.DrawText(u.Ink, at); else { d.PushOpacity(p); d.DrawText(u.Ink, at); d.Pop(); }
            }
        }
    }

    // A reply above the bar: the text types itself and a small caret glides ahead of it.
    class Reply : Grid
    {
        readonly TextBlock block; readonly Rectangle caret; readonly TranslateTransform spot = new TranslateTransform(); Typing typing; DateTime from, last; bool on, placed; string text = "";
        public string Text { get { return text; } }
        public Reply(TextBlock b)
        {
            block = b; Children.Add(b); caret = new Rectangle { Width = 2.5, Height = 14, RadiusX = 1.25, RadiusY = 1.25, HorizontalAlignment = HorizontalAlignment.Left, VerticalAlignment = VerticalAlignment.Top, RenderTransform = spot, Opacity = 0, IsHitTestVisible = false }.On(Shape.FillProperty, "@accent");
            Children.Add(caret);
        }
        // Returns the seconds it takes. Long replies type faster, so nobody waits more than about five seconds.
        public double Say(string s)
        {
            text = s = s.Replace("\r", ""); if (typing != null) Children.Remove(typing); typing = new Typing(block, s, Look.Still ? 0 : Math.Min(5, s.Length / 46.0)); Children.Add(typing); from = last = DateTime.Now; placed = false; caret.Opacity = 0; if (Look.Still) return 0;
            typing.Show(0); if (!on) { on = true; CompositionTarget.Rendering += Tick; } return typing.Length;
        }
        void Tick(object o, EventArgs e)
        {
            var now = DateTime.Now; double t = (now - from).TotalSeconds - .1, dt = Math.Min(.1, (now - last).TotalSeconds), after = t - typing.Length; last = now; int k = typing.Show(Math.Max(0, t));
            var p = block.ContentStart.GetInsertionPosition(LogicalDirection.Forward); if (p != null) p = p.GetPositionAtOffset(k, LogicalDirection.Forward); Rect r = p == null || block.ActualWidth == 0 ? Rect.Empty : p.GetCharacterRect(LogicalDirection.Backward);
            if (!r.IsEmpty)
            {
                double x = r.Right + block.TranslatePoint(new Point(), this).X + 1.5, y = r.Top + block.TranslatePoint(new Point(), this).Y + (r.Height - 14) / 2, a = placed && Math.Abs(y - spot.Y) < 2 ? 1 - Math.Exp(-dt * 28) : 1;
                spot.X += (x - spot.X) * a; spot.Y = y; placed = true;
            }
            caret.Opacity = after > 0 ? Math.Max(0, 1 - after / .5) : placed ? 1 : 0; if (after > .5 || !IsVisible && t > .5) { typing.Show(1e6); caret.Opacity = 0; on = false; CompositionTarget.Rendering -= Tick; }
        }
    }
}
