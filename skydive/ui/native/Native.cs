using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows;
using System.Windows.Interop;

namespace SkydiveUi
{
    static class Native
    {
        [DllImport("user32.dll")] public static extern int GetWindowLong(IntPtr h, int i);
        [DllImport("user32.dll")] public static extern int SetWindowLong(IntPtr h, int i, int v);
        [DllImport("user32.dll")] public static extern bool SetWindowDisplayAffinity(IntPtr h, uint a);
        [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int w, int hh, uint f);
        [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
        [DllImport("user32.dll")] public static extern int GetSystemMetrics(int i);
        [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(POINT p);
        [DllImport("user32.dll")] public static extern IntPtr GetAncestor(IntPtr h, uint f);
        [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
        [DllImport("user32.dll")] static extern IntPtr SetWindowsHookEx(int id, HookProc p, IntPtr mod, uint tid);
        [DllImport("user32.dll")] static extern bool UnhookWindowsHookEx(IntPtr h);
        [DllImport("user32.dll")] static extern IntPtr CallNextHookEx(IntPtr h, int c, IntPtr w, IntPtr l);
        [DllImport("user32.dll")] static extern int GetMessage(out MSG m, IntPtr h, uint a, uint b);
        [DllImport("user32.dll")] static extern bool PostThreadMessage(uint tid, uint m, IntPtr w, IntPtr l);
        [DllImport("user32.dll")] static extern bool RegisterHotKey(IntPtr h, int id, uint mods, uint vk);
        [DllImport("user32.dll")] static extern short GetAsyncKeyState(int vk);
        [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern IntPtr GetModuleHandle(string n);

        public delegate IntPtr HookProc(int c, IntPtr w, IntPtr l);
        [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X, Y; }
        [StructLayout(LayoutKind.Sequential)] public struct MSG { public IntPtr h; public uint m; public IntPtr w, l; public uint t; public POINT p; }
        [StructLayout(LayoutKind.Sequential)] struct MOUSEHOOK { public POINT pt; public uint data, flags, time; public IntPtr extra; }
        [StructLayout(LayoutKind.Sequential)] struct KEYHOOK { public uint vk, scan, flags, time; public IntPtr extra; }

        // Keeps a window topmost, out of Alt+Tab and out of screenshots.
        public static bool Prepare(Window win, bool clickThrough)
        {
            IntPtr h = new WindowInteropHelper(win).Handle;
            int ex = GetWindowLong(h, -20) | 0x80;                     // WS_EX_TOOLWINDOW
            if (clickThrough) ex |= 0x20 | 0x08000000;                 // WS_EX_TRANSPARENT | NOACTIVATE
            SetWindowLong(h, -20, ex);
            return !Program.Capturable && SetWindowDisplayAffinity(h, 0x11);   // WDA_EXCLUDEFROMCAPTURE
        }

        // Notices that a person used the mouse or keyboard. Which key is never read out or reported.
        public class Hooks
        {
            readonly Func<IntPtr> pill; readonly Action<string> human; readonly Action<int> hotkey;
            HookProc mp, kp; IntPtr mh, kh; uint tid; POINT last; double moved; long moveStart, lastSent;
            public volatile int LastPhysicalClick = Environment.TickCount - 100000;
            volatile int lastPhysicalKey = Environment.TickCount - 100000; public volatile bool LastKeyInjected;
            static bool Recent(int t) { int d = unchecked(Environment.TickCount - t); return d >= 0 && d < 1500; }
            public bool RecentPhysical() { return Recent(LastPhysicalClick) || Recent(lastPhysicalKey); }
            public Hooks(Func<IntPtr> pill, Action<string> human, Action<int> hotkey) { this.pill = pill; this.human = human; this.hotkey = hotkey; }

            public void Run()
            {
                tid = GetCurrentThreadId();
                mp = Mouse; kp = Key;                                  // fields keep the delegates alive
                IntPtr mod = GetModuleHandle(null);
                mh = SetWindowsHookEx(14, mp, mod, 0); kh = SetWindowsHookEx(13, kp, mod, 0);
                RegisterHotKey(IntPtr.Zero, 1, 0x4003, 0x1B);          // Ctrl+Alt+Esc: stop
                RegisterHotKey(IntPtr.Zero, 2, 0x4003, 0x20);          // Ctrl+Alt+Space: talk
                if (mh == IntPtr.Zero || kh == IntPtr.Zero) Wire.Event("log", "message", "input hooks unavailable");
                MSG m;
                while (GetMessage(out m, IntPtr.Zero, 0, 0) > 0) if (m.m == 0x312) hotkey((int)m.w);
                UnhookWindowsHookEx(mh); UnhookWindowsHookEx(kh);
            }
            public void Quit() { PostThreadMessage(tid, 0x12, IntPtr.Zero, IntPtr.Zero); }

            void Report(string kind)
            {
                long now = Stopwatch.GetTimestamp();
                if (now - lastSent < Stopwatch.Frequency / 10) return;
                lastSent = now; human(kind);
            }
            static readonly uint own = (uint)Process.GetCurrentProcess().Id;
            bool OverPill(POINT p) { uint pid; GetWindowThreadProcessId(WindowFromPoint(p), out pid); return pid == own; }      // composer, its menu and note buttons

            IntPtr Mouse(int c, IntPtr w, IntPtr l)
            {
                if (c >= 0)
                {
                    var d = (MOUSEHOOK)Marshal.PtrToStructure(l, typeof(MOUSEHOOK));
                    bool injected = (d.flags & 3) != 0; int m = (int)w;
                    if (m == 0x200)
                    {
                        if (!injected)
                        {
                            long now = Stopwatch.GetTimestamp();
                            if (now - moveStart > Stopwatch.Frequency / 3) { moveStart = now; moved = 0; }
                            else moved += Math.Abs(d.pt.X - last.X) + Math.Abs(d.pt.Y - last.Y);
                            if (moved > 30 && !OverPill(d.pt)) { moved = 0; Report("move"); }   // ignore desk bumps
                        }
                        last = d.pt;
                    }
                    else if (m == 0x201 || m == 0x204 || m == 0x207 || m == 0x20A)
                    {
                        if (injected) { if (m == 0x201) LastPhysicalClick = lastPhysicalKey = Environment.TickCount - 100000; }
                        else { if (m == 0x201) LastPhysicalClick = Environment.TickCount; if (!OverPill(d.pt)) Report("click"); }
                    }
                }
                return CallNextHookEx(mh, c, w, l);
            }

            IntPtr Key(int c, IntPtr w, IntPtr l)
            {
                if (c >= 0 && ((int)w == 0x100 || (int)w == 0x104))
                {
                    var d = (KEYHOOK)Marshal.PtrToStructure(l, typeof(KEYHOOK));
                    LastKeyInjected = (d.flags & 0x12) != 0; if (LastKeyInjected) LastPhysicalClick = Environment.TickCount - 100000; lastPhysicalKey = LastKeyInjected ? Environment.TickCount - 100000 : Environment.TickCount;
                    bool modifier = d.vk >= 0x10 && d.vk <= 0x12 || d.vk >= 0xA0 && d.vk <= 0xA5 || d.vk == 0x5B || d.vk == 0x5C;
                    bool ours = GetAsyncKeyState(0x11) < 0 && GetAsyncKeyState(0x12) < 0 && (d.vk == 0x1B || d.vk == 0x20);
                    if (!LastKeyInjected && !modifier && !ours && GetForegroundWindow() != pill()) Report("key");
                }
                return CallNextHookEx(kh, c, w, l);
            }
        }
    }

    class InputWatch
    {
        readonly Native.Hooks hooks; Thread thread;
        public InputWatch(Pill pill)
        {
            IntPtr h = new WindowInteropHelper(pill).Handle;
            hooks = new Native.Hooks(delegate { return h; },
                delegate(string kind) { Wire.Event("human", "kind", kind); },
                delegate(int id) { pill.Dispatcher.BeginInvoke(new Action(delegate { if (id == 1) pill.Stop(); else pill.ToggleMic(); })); });
            pill.Watch = hooks;
        }
        public void Start() { thread = new Thread(hooks.Run) { IsBackground = true, Priority = ThreadPriority.Highest }; thread.Start(); }
        public void Stop() { hooks.Quit(); }
    }
}
