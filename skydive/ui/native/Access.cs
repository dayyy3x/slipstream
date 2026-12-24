using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.Threading;
using System.Windows;
using System.Windows.Automation;

namespace SkydiveUi
{
    // UI Automation: reads names, roles and rectangles, and Act uses one control. Password contents are never read or set.
    static class Access
    {
        public static void Run(Action work, Action failed)
        {
            // One thread per query: an app that hangs its accessibility tree cannot block the next one.
            var t = new Thread(delegate() { try { work(); } catch (Exception) { failed(); } }) { IsBackground = true };
            t.SetApartmentState(ApartmentState.MTA); t.Start();
        }

        static string Role(AutomationElement e) { string p = e.Current.ControlType.ProgrammaticName; return p.Substring(p.IndexOf('.') + 1).ToLowerInvariant(); }

        static Dictionary<string, object> Info(AutomationElement e, bool value, int most = 300)
        {
            var c = e.Current; var m = new Dictionary<string, object>();
            m["name"] = (c.Name ?? "").Length > 120 ? c.Name.Substring(0, 120) : c.Name ?? ""; m["role"] = Role(e); m["password"] = c.IsPassword;
            object p;
            if (value && !c.IsPassword)
            {
                if (e.TryGetCurrentPattern(ValuePattern.Pattern, out p)) { string v = ((ValuePattern)p).Current.Value ?? ""; m["value"] = v.Length > most ? v.Substring(0, most) : v; }
                else if (e.TryGetCurrentPattern(SelectionPattern.Pattern, out p)) { var pick = ((SelectionPattern)p).Current.GetSelection(); if (pick.Length == 1) m["value"] = pick[0].Current.Name; }
                else if (e.TryGetCurrentPattern(RangeValuePattern.Pattern, out p)) m["value"] = Math.Round(((RangeValuePattern)p).Current.Value, 2).ToString(System.Globalization.CultureInfo.InvariantCulture);
            }
            return m;
        }

        public static object At(double x, double y)
        {
            return Describe(AutomationElement.FromPoint(new Point(x, y)));
        }

        // A click on a label or icon inside a button is a click on the button, so report and use the button.
        static AutomationElement Owner(AutomationElement e)
        {
            var up = e;
            for (int i = 0; i < 3 && up != null; i++)
            {
                string r = Role(up);
                if (r == "button" || r == "menuitem" || r == "hyperlink" || r == "splitbutton" || r == "listitem" || r == "checkbox" || r == "combobox" || r == "tabitem" || r == "radiobutton") return up;
                up = TreeWalker.ControlViewWalker.GetParent(up);
            }
            return e;
        }

        static Dictionary<string, object> Describe(AutomationElement e)
        {
            var m = Info(e, true, 4000); var up = Owner(e); string n = up.Current.Name ?? "";
            if (up != e && n != "") { m["name"] = n.Length > 120 ? n.Substring(0, 120) : n; m["role"] = Role(up); }
            return m;
        }

        // ------------------------------------------------ one window, whatever covers it
        static bool Belongs(AutomationElement e, int hwnd)
        {
            for (int i = 0; i < 80 && e != null; i++) { if (e.Current.NativeWindowHandle == hwnd) return true; e = TreeWalker.RawViewWalker.GetParent(e); }
            return false;
        }

        static AutomationElement Find(long hwnd, double x, double y)
        {
            var p = new Point(x, y);
            // Uncovered: ask the app directly, then make sure the answer is not from another window.
            try { var hit = AutomationElement.FromPoint(p); if (Belongs(hit, unchecked((int)hwnd))) return hit; }
            catch (ElementNotAvailableException) { }
            // Covered: walk down to the smallest control that contains the point.
            var at = AutomationElement.FromHandle(new IntPtr(hwnd)); var clock = Stopwatch.StartNew();
            for (int depth = 0; depth < 60; depth++)
            {
                if (clock.ElapsedMilliseconds > 2000) throw new TimeoutException();      // never settle for a guess
                AutomationElement best = null; double size = double.MaxValue; AutomationElementCollection kids;
                var want = new CacheRequest(); want.Add(AutomationElement.BoundingRectangleProperty); want.Add(AutomationElement.IsOffscreenProperty);
                using (want.Activate()) kids = at.FindAll(TreeScope.Children, System.Windows.Automation.Condition.TrueCondition);
                foreach (AutomationElement k in kids)
                {
                    Rect r = k.Cached.BoundingRectangle;
                    if (!r.IsEmpty && !k.Cached.IsOffscreen && r.Contains(p) && r.Width * r.Height < size) { best = k; size = r.Width * r.Height; }
                }
                if (best == null) return at;
                at = best;
            }
            return at;
        }

        public static object In(long hwnd, double x, double y) { return Describe(Find(hwnd, x, y)); }

        static object Say(bool ok, string why) { var m = new Dictionary<string, object>(); m["ok"] = ok; m["why"] = why; return m; }

        // Pressing a button can open a dialog and not return until it closes, so do not wait for that.
        static void Press(Action act)
        {
            Exception bad = null;
            var t = new Thread(delegate() { try { act(); } catch (Exception e) { bad = e; } }) { IsBackground = true };
            t.SetApartmentState(ApartmentState.MTA); t.Start();
            if (t.Join(1500) && bad != null) throw bad;
        }

        // Uses exactly the control the harness described and approved, or nothing. "none" means it offers no direct way.
        public static object Act(Msg m)
        {
            var e = Find((long)m.D("window"), m.D("x"), m.D("y")); var seen = Describe(e); object p; string kind = m.S("kind");
            if ((string)seen["name"] != m.S("name") || (string)seen["role"] != m.S("role")) return Say(false, "changed");
            if (kind == "scroll") return Scroll(e, (int)m.D("dx"), (int)m.D("dy"));
            if (kind == "fill")
            {
                if (e.Current.IsPassword) return Say(false, "password");
                if (!e.Current.IsEnabled) return Say(false, "disabled");
                if (!e.TryGetCurrentPattern(ValuePattern.Pattern, out p) || ((ValuePattern)p).Current.IsReadOnly) return Say(false, "none");
                var v = (ValuePattern)p; string was = v.Current.Value ?? "", text = m.B("replace") ? m.S("text") : was + m.S("text");
                if (text == was) return Say(true, "");
                v.SetValue(text); Thread.Sleep(60);
                return Say((v.Current.Value ?? "") != was, "refused");
            }
            var on = Owner(e);
            if (!on.Current.IsEnabled) return Say(false, "disabled");
            if (kind == "click" && on.TryGetCurrentPattern(TogglePattern.Pattern, out p)) { var q = (TogglePattern)p; Press(delegate { q.Toggle(); }); return Say(true, ""); }
            if (kind == "click" && on.TryGetCurrentPattern(SelectionItemPattern.Pattern, out p)) { var q = (SelectionItemPattern)p; Press(delegate { q.Select(); }); return Say(true, ""); }
            // For list items Invoke is what a double click does, so a single click never reaches it.
            if ((kind == "click" || kind == "double_click" && Role(on) == "listitem") && on.TryGetCurrentPattern(InvokePattern.Pattern, out p)) { var q = (InvokePattern)p; Press(delegate { q.Invoke(); }); return Say(true, ""); }
            if (kind == "click" && on.TryGetCurrentPattern(ExpandCollapsePattern.Pattern, out p))
            {
                var q = (ExpandCollapsePattern)p; bool open = q.Current.ExpandCollapseState == ExpandCollapseState.Expanded;
                Press(delegate { if (open) q.Collapse(); else q.Expand(); }); return Say(true, "");
            }
            return Say(false, "none");
        }

        static object Scroll(AutomationElement e, int dx, int dy)
        {
            for (int i = 0; i < 30 && e != null; i++)
            {
                object p;
                if (e.TryGetCurrentPattern(ScrollPattern.Pattern, out p))
                {
                    var s = (ScrollPattern)p; bool v = dy != 0 && s.Current.VerticallyScrollable, h = dx != 0 && s.Current.HorizontallyScrollable;
                    if (v || h)
                    {
                        for (int n = 0; v && n < Math.Abs(dy) * 3; n++) s.ScrollVertical(dy > 0 ? ScrollAmount.SmallIncrement : ScrollAmount.SmallDecrement);      // a wheel notch is three lines
                        for (int n = 0; h && n < Math.Abs(dx) * 3; n++) s.ScrollHorizontal(dx > 0 ? ScrollAmount.SmallIncrement : ScrollAmount.SmallDecrement);
                        return Say(true, "");
                    }
                }
                e = TreeWalker.ControlViewWalker.GetParent(e);
            }
            return Say(false, "none");
        }

        // Every button name in one window, or null if they could not all be read in time.
        public static object Buttons(long hwnd)
        {
            var names = new List<string>(); var clock = Stopwatch.StartNew(); var want = new CacheRequest(); want.Add(AutomationElement.NameProperty);
            using (want.Activate())
                foreach (AutomationElement e in AutomationElement.FromHandle(new IntPtr(hwnd)).FindAll(TreeScope.Descendants, new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Button)))
                { if (clock.ElapsedMilliseconds > 2500) return null; string n = e.Cached.Name ?? ""; if (n != "") names.Add(n.Length > 80 ? n.Substring(0, 80) : n); }
            return names;
        }
        public static object Focused() { return Info(AutomationElement.FocusedElement, true, 4000); }

        /// Controls with exactly this name. The app itself does the search, so a big page takes no longer than a small one.
        public static List<object> Named(string name, long hwnd)
        {
            var found = new List<object>(); if (hwnd == 0 || string.IsNullOrEmpty(name)) return found;
            var want = new AndCondition(new PropertyCondition(AutomationElement.NameProperty, name, PropertyConditionFlags.IgnoreCase), new PropertyCondition(AutomationElement.IsOffscreenProperty, false));
            foreach (AutomationElement e in AutomationElement.FromHandle(new IntPtr(hwnd)).FindAll(TreeScope.Descendants, want))
            {
                try
                {
                    Rect r = e.Current.BoundingRectangle; if (r.IsEmpty || r.Width <= 1) continue;
                    var m = Info(e, false); m.Remove("password");
                    m["cx"] = r.X + r.Width / 2; m["cy"] = r.Y + r.Height / 2; m["w"] = (int)r.Width; m["h"] = (int)r.Height; found.Add(m); if (found.Count >= 40) break;
                }
                catch (ElementNotAvailableException) { }
            }
            return found;
        }

        public static List<object> All(int max, long hwnd)
        {
            var found = new List<object>(); var clock = Stopwatch.StartNew(); IntPtr fg = hwnd != 0 ? new IntPtr(hwnd) : Native.GetForegroundWindow(); if (fg == IntPtr.Zero) return found;
            var queue = new Queue<AutomationElement>(); queue.Enqueue(AutomationElement.FromHandle(fg)); var walk = TreeWalker.ControlViewWalker;
            while (queue.Count > 0 && found.Count < max && clock.ElapsedMilliseconds < 1500)
            {
                var e = queue.Dequeue();
                try
                {
                    Rect r = e.Current.BoundingRectangle; string role = Role(e);
                    bool useful = role != "pane" && role != "window" && role != "group" && role != "custom" && role != "titlebar" && role != "thumb" && role != "image" && role != "separator";
                    if (useful && !e.Current.IsOffscreen && !r.IsEmpty && r.Width > 1 && (e.Current.Name != "" || role == "edit" || role == "combobox" || role == "document"))
                    {
                        var m = Info(e, role == "edit" || role == "combobox" || role == "slider" || role == "text");
                        if (e.Current.IsPassword) m["note"] = "password field"; m.Remove("password");
                        m["cx"] = r.X + r.Width / 2; m["cy"] = r.Y + r.Height / 2; m["w"] = (int)r.Width; m["h"] = (int)r.Height; found.Add(m);
                    }
                    for (var c = walk.GetFirstChild(e); c != null && clock.ElapsedMilliseconds < 1500; c = walk.GetNextSibling(c)) queue.Enqueue(c);
                }
                catch (ElementNotAvailableException) { }
            }
            return found;
        }
    }
}
