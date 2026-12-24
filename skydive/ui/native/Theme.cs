using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Media;
using Windows.UI.Composition;
using Windows.UI.Composition.Desktop;
using Vector2 = System.Numerics.Vector2;

namespace SkydiveUi
{
    // Two looks over one layout. Every colour is a named role ("@text") held as an application resource, so a switch
    // repaints what is already on screen. Base colours come from each kit's tokens.json; the rest from its stylesheet.
    static class Theme
    {
        public static readonly string[] Names = { "claude" }; public static string Name = ""; public static bool Frosted; public static event Action Changed;
        public static readonly string[] Ids = { "#A8CFE8", "#C4C5DF", "#BED9CB", "#E6CCA4", "#E9B8B5", "#C9D3A8" };      // the harness's agent colours, in order
        static Dictionary<string, string> roles = new Dictionary<string, string>();
        public static string Role(string key) { return roles[key]; }
        public static string Agent(string color) { int i = Array.IndexOf(Ids, color.ToUpperInvariant()); return i < 0 ? color : "@agent" + i; }

        public static void Use(string name)
        {
            Name = Array.IndexOf(Names, name) < 0 ? Names[0] : name; Look.Load("tokens-claude.json"); Frosted = Frost.Allowed;
            string surface = Look.T("surface").Substring(1); var r = new Dictionary<string, string>();
            foreach (var k in new[] { "text", "muted", "accent", "success", "warning", "error" }) r[k] = Look.T(k);
            r["panel"] = "#F5" + surface; string[] more = {
                "bar", (Frosted ? "#C7" : "#FF") + surface, "barEdge", "#99CFCABD", "edge", "#143D3929", "line", "#1C3D3929", "focus", "#B3D97757", "warnEdge", "#80AA783A",
                "button", "#D97757", "onButton", "#FAF9F5", "primary", "#E9DDD2", "onPrimary", "#3D3929", "primaryHover", "#E0CFC0", "soft", "#123D3929", "softHover", "#203D3929", "hover", "#103D3929",
                "placeholder", "#4F4B42", "notice", "#855719", "usage", "#625B50", "voice", "#8A4A36", "idle", "#A49685", "close", "#E3DFD4", "mark", "#D97757",
                "cursorEdge", "#604638", "tag", "#F4F3EE", "onTag", "#684735" };
            for (int i = 0; i < more.Length; i += 2) r[more[i]] = more[i + 1];
            for (int i = 0; i < Ids.Length; i++) r["agent" + i] = Look.T("agent" + (char)('A' + i));
            roles = r; foreach (var k in r) Application.Current.Resources["@" + k.Key] = Look.B(k.Value);
            if (Changed != null) Changed();
        }

        public static T On<T>(this T e, DependencyProperty p, string c) where T : FrameworkElement { if (c[0] == '@') e.SetResourceReference(p, c); else e.SetValue(p, Look.B(c)); return e; }
        public static FrameworkElementFactory Paint(this FrameworkElementFactory f, DependencyProperty p, string c) { if (c[0] == '@') f.SetResourceReference(p, c); else f.SetValue(p, Look.B(c)); return f; }
        public static Setter Set(DependencyProperty p, string c, string target) { return new Setter(p, new DynamicResourceExtension(c), target); }
    }

    // Blurs what is behind the text bar. Windows does the blurring and clips it to the bar's shape; no picture of the
    // screen is taken here. Needs Windows 11; without it, or if anything fails, the bar is solid.
    class Frost
    {
        [ComImport, Guid("29E691FA-4567-4DCA-B319-D0F207EB6807"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IDesktop { void CreateDesktopWindowTarget(IntPtr h, [MarshalAs(UnmanagedType.Bool)] bool topmost, out IntPtr target); }
        [StructLayout(LayoutKind.Sequential)] struct QueueOptions { public int Size, Thread, Apartment; }
        [DllImport("coremessaging.dll")] static extern int CreateDispatcherQueueController(QueueOptions o, out IntPtr controller);
        [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr h, int a, ref int v, int size);
        [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int how);
        static IntPtr queue; static bool broken; readonly HwndSource host; readonly Compositor maker; readonly DesktopWindowTarget target; readonly SpriteVisual glass; readonly CompositionRoundedRectangleGeometry shape; int x, y, w, h; public bool Shown;

        // Off with Windows' own "Transparency effects" setting and in high contrast.
        public static bool Allowed
        {
            get
            {
                if (broken || SystemParameters.HighContrast || Environment.OSVersion.Version.Build < 22000) return false;
                object v = Microsoft.Win32.Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "EnableTransparency", 1); return !(v is int) || (int)v != 0;
            }
        }
        public static Frost Make()
        {
            try { return new Frost(); }
            catch (Exception e) { broken = true; Wire.Event("log", "message", "no glass effect: " + e.Message); return null; }
        }
        Frost()
        {
            if (queue == IntPtr.Zero) Marshal.ThrowExceptionForHR(CreateDispatcherQueueController(new QueueOptions { Size = 12, Thread = 2, Apartment = 0 }, out queue));
            // Popup; topmost, tool window, click-through, never active, nothing of its own to paint.
            host = new HwndSource(new HwndSourceParameters("Slipstream glass") { WindowStyle = unchecked((int)0x80000000), ExtendedWindowStyle = 0x8 | 0x80 | 0x20 | 0x08000000 | 0x00200000, PositionX = -4000, PositionY = -4000, Width = 10, Height = 10 });
            int on = 1; Marshal.ThrowExceptionForHR(DwmSetWindowAttribute(host.Handle, 17, ref on, 4)); if (!Program.Capturable) Native.SetWindowDisplayAffinity(host.Handle, 0x11);
            maker = new Compositor(); IntPtr p; ((IDesktop)(object)maker).CreateDesktopWindowTarget(host.Handle, false, out p); target = (DesktopWindowTarget)Marshal.GetObjectForIUnknown(p); Marshal.Release(p);
            glass = maker.CreateSpriteVisual(); glass.Brush = maker.CreateHostBackdropBrush(); shape = maker.CreateRoundedRectangleGeometry(); glass.Clip = maker.CreateGeometricClip(shape); target.Root = glass;
        }
        // Directly beneath the bar, just inside its edge.
        public void Under(IntPtr bar, Point a, Point b, double radius)
        {
            int nx = (int)Math.Round(a.X), ny = (int)Math.Round(a.Y), nw = (int)Math.Round(b.X) - nx, nh = (int)Math.Round(b.Y) - ny; if (nw < 8 || nh < 8) return;
            if (Shown && nx == x && ny == y && nw == w && nh == h) return;
            float r = (float)Math.Min(radius, nh / 2.0) - 1; glass.Size = new Vector2(nw, nh); shape.Offset = new Vector2(1, 1); shape.Size = new Vector2(nw - 2, nh - 2); shape.CornerRadius = new Vector2(r, r);
            x = nx; y = ny; w = nw; h = nh; Shown = true; Native.SetWindowPos(host.Handle, bar, x, y, w, h, 0x10 | 0x40);
        }
        public void Off() { if (Shown) { Shown = false; ShowWindow(host.Handle, 0); } }
    }
}
