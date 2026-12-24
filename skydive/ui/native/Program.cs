// Overlay helper: draws, listens, asks and, when the harness has approved it, uses one control through UI Automation.
// It never injects mouse or keyboard input and has no network code.
// Protocol: one JSON object per line on the private stdin/stdout pipes owned by the harness.
using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Runtime.Versioning;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Threading;

[assembly: AssemblyTitle("Slipstream")]
[assembly: AssemblyVersion("0.1.0.0")]
[assembly: TargetFramework(".NETFramework,Version=v4.8", FrameworkDisplayName = ".NET Framework 4.8")]

namespace SkydiveUi
{
    public class Msg : Dictionary<string, object>
    {
        public Msg() { }
        public Msg(IDictionary<string, object> d) : base(d) { }
        public string S(string k, string def = "") { object v; return TryGetValue(k, out v) && v != null ? Convert.ToString(v, System.Globalization.CultureInfo.InvariantCulture) : def; }
        public double D(string k, double def = 0) { object v; return TryGetValue(k, out v) && v != null ? Convert.ToDouble(v, System.Globalization.CultureInfo.InvariantCulture) : def; }
        public bool B(string k, bool def = false) { object v; return TryGetValue(k, out v) && v is bool ? (bool)v : def; }
        public bool Has(string k) { object v; return TryGetValue(k, out v) && v != null; }
    }

    static class Wire
    {
        static readonly object Gate = new object();
        static readonly Stream Out = Console.OpenStandardOutput();
        public static readonly JavaScriptSerializer Json = new JavaScriptSerializer { MaxJsonLength = 8000000 };

        public static void Send(object o)
        {
            byte[] b = new UTF8Encoding(false).GetBytes(Json.Serialize(o) + "\n");
            lock (Gate) { try { Out.Write(b, 0, b.Length); Out.Flush(); } catch (IOException) { } }
        }
        public static void Event(string name, params object[] kv)
        {
            var m = new Dictionary<string, object>(); m["event"] = name;
            for (int i = 0; i + 1 < kv.Length; i += 2) m[(string)kv[i]] = kv[i + 1];
            Send(m);
        }
        public static void Reply(int id, object result)
        {
            if (id <= 0) return;
            var m = new Dictionary<string, object>(); m["id"] = id; m["result"] = result;
            Send(m);
        }
    }

    static class Program
    {
        public static bool App;          // desktop app: logo menu and tray icon
        public static bool Test;         // simulated human input, for automated tests only
        public static bool Capturable;   // leave the overlay visible to screenshots, for visual checks

        [STAThread]
        static int Main(string[] args)
        {
            Test = Array.IndexOf(args, "--test") >= 0;
            Look.Still = !SystemParameters.ClientAreaAnimation || Array.IndexOf(args, "--reduce-motion") >= 0;
            App = Array.IndexOf(args, "--app") >= 0;
            Capturable = Array.IndexOf(args, "--capturable") >= 0;
            if (args.Length == 2 && args[0] == "--ear") try { return Ear.Serve(args[1]); } catch (Exception) { return 4; }        // missing or damaged files
            var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
            if (Array.IndexOf(args, "--practice-window") >= 0) { PracticeWindow.Open(app); app.Run(); return 0; }
            if (Array.IndexOf(args, "--speech-selftest") >= 0) return Voice.SelfTest();
            int hear = Array.IndexOf(args, "--speech"); if (hear >= 0 && hear + 1 < args.Length) Ear.Folder = args[hear + 1];

            app.DispatcherUnhandledException += delegate(object s, DispatcherUnhandledExceptionEventArgs e)
            {
                Wire.Event("log", "message", e.Exception.GetType().Name + ": " + e.Exception.Message);
                e.Handled = true;
            };
            int ear = Array.IndexOf(args, "--sound"); if (ear >= 0 && ear + 1 < args.Length) Sound.Use(args[ear + 1]);
            int cast = Array.IndexOf(args, "--characters"); if (cast >= 0 && cast + 1 < args.Length) Buddy.Folder = args[cast + 1];
            int set = Array.IndexOf(args, "--bundled-characters"); if (set >= 0 && set + 1 < args.Length) Buddy.Bundled = args[set + 1];
            int own = Array.IndexOf(args, "--mark"); if (own >= 0 && own + 1 < args.Length) Mark.Use(args[own + 1]);
            int look = Array.IndexOf(args, "--theme"); Theme.Use(look >= 0 && look + 1 < args.Length ? args[look + 1] : "");
            int at = Array.IndexOf(args, "--place"); if (at >= 0 && at + 1 < args.Length) Pill.Saved = args[at + 1];
            var host = new Host();
            var reader = new Thread(delegate()
            {
                using (var r = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false)))
                {
                    string line;
                    while ((line = r.ReadLine()) != null)
                    {
                        if (line.Length == 0) continue;
                        Msg m;
                        try { m = new Msg(Wire.Json.Deserialize<Dictionary<string, object>>(line)); }
                        catch (Exception) { Wire.Event("log", "message", "bad message"); continue; }
                        host.Dispatch(m);
                    }
                }
                // The harness exited or crashed: take the overlay down with it.
                app.Dispatcher.BeginInvoke(new Action(host.Leave));
            }) { IsBackground = true };
            app.Startup += delegate { host.Open(); reader.Start(); };
            app.Run();
            return 0;
        }
    }

    class Host
    {
        Tray tray; EventWaitHandle show; Overlay overlay; Pill pill; Voice voice; InputWatch watch;
        readonly Dispatcher ui = Dispatcher.CurrentDispatcher;

        public void Open()
        {
            overlay = new Overlay(); overlay.Show();
            voice = new Voice(ui);
            pill = new Pill(voice); overlay.Controls = pill.Controls; pill.ClearNotes = delegate { overlay.Clear("", ""); }; pill.Show();
            watch = new InputWatch(pill); watch.Start();
            if (Program.App)
            {
                tray = new Tray(); show = new EventWaitHandle(false, EventResetMode.AutoReset, "Local\\SlipstreamShow");      // opening the shortcut again brings it back
                ThreadPool.RegisterWaitForSingleObject(show, delegate { ui.BeginInvoke(new Action(pill.Unhide)); }, null, -1, false);
            }
            Wire.Event("ready", "pid", System.Diagnostics.Process.GetCurrentProcess().Id,
                "voice", voice.Available, "hidden_from_capture", overlay.Hidden && pill.Hidden);
        }

        // Input watching ends at once; only the visuals take 140 ms to go.
        public void Leave()
        {
            Close(); pill.Leave(); Look.Exit((FrameworkElement)overlay.Content);
            var t = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(Look.Still ? 1 : 170) }; t.Tick += delegate { Application.Current.Shutdown(); }; t.Start();
        }
        public void Close() { if (tray != null) tray.Dispose(); if (watch != null) watch.Stop(); if (voice != null) voice.Dispose(); }

        public void Dispatch(Msg m)
        {
            int id = (int)m.D("id");
            string cmd = m.S("cmd");
            // Accessibility queries can be slow in some apps, so they never block the overlay.
            if (cmd == "element" || cmd == "focused" || cmd == "elements" || cmd == "named" || cmd == "buttons" || cmd == "element_in" || cmd == "act_in")
            {
                Access.Run(delegate
                {
                    object r = cmd == "element" ? Access.At(m.D("x"), m.D("y")) :
                               cmd == "element_in" ? Access.In((long)m.D("window"), m.D("x"), m.D("y")) : cmd == "act_in" ? Access.Act(m) :
                               cmd == "focused" ? Access.Focused() : cmd == "named" ? Access.Named(m.S("name"), (long)m.D("window")) : cmd == "buttons" ? Access.Buttons((long)m.D("window")) : (object)Access.All((int)m.D("max", 120), (long)m.D("window"));
                    Wire.Reply(id, r);
                }, delegate { Wire.Reply(id, null); });
                return;
            }
            ui.BeginInvoke(new Action(delegate
            {
                try { Handle(cmd, m, id); }
                catch (Exception e) { Wire.Event("log", "message", cmd + ": " + e.Message); Wire.Reply(id, null); }
            }));
        }

        void Handle(string cmd, Msg m, int id)
        {
            switch (cmd)
            {
                case "cursor": overlay.Cursor(m, delegate { Wire.Reply(id, true); }); return;
                case "doing": pill.Doing(m.S("text")); break;
                case "ripple": overlay.Ripple(m.S("agent")); break;
                case "text": { double s = overlay.Text(m); if (s < 0) pill.Caption(m.S("text"), m.D("ttl") <= 0, m.D("ttl")); else if (m.B("reply")) { pill.Got(false); Sound.Play("reply"); } Wire.Reply(id, s); return; }   // no safe spot: show it with the task instead
                case "draw": Wire.Reply(id, overlay.Draw(m)); return;
                case "remove": overlay.Remove(m.S("agent")); pill.RemoveRow(m.S("agent")); break;
                case "clear": overlay.Clear(m.S("agent"), m.S("mark")); break;
                case "show": pill.Unhide(); break;
                case "theme": if (m.S("name") != Theme.Name) Theme.Use(m.S("name")); break;
                case "usage": pill.Usage(m.S("text")); break;
                case "surface": Brand.Surface = m.S("mode"); pill.Surface(m.S("mode")); if (tray != null) tray.Update(); break;
                case "tasks": Brand.Tasks.Clear(); foreach (object o in (System.Collections.IEnumerable)m["items"]) { var t = (Dictionary<string, object>)o; Brand.Tasks.Add(new[] { (string)t["id"], (string)t["title"] }); } break;
                case "box": pill.Quick = m.Has("x"); overlay.Frame(m); break;
                case "peel": overlay.Peel(m); break;
                case "over": pill.Over(m.D("x"), m.D("y")); break;
                case "snap": pill.Snapped(); break;
                case "heard": pill.Got(true); break;
                case "say": pill.Caption(m.S("text"), m.B("stay")); break;
                case "task": pill.TaskRow(m); overlay.AgentState(m.S("agent"), m.S("status")); break;
                case "status": pill.Status(m.S("mode"), m.S("hint")); if (m.S("mode") == "stopped" || m.S("mode") == "paused") overlay.Halt(); break;
                case "approve": pill.Approve(m, delegate(string answer) { Wire.Reply(id, answer); }); return;
                case "approve_cancel": pill.CancelApproval(m.S("answer", "deny")); break;
                case "test_input": if (Program.Test) pill.TestInput(m.S("what"), m.S("text")); break;
                case "snapshot": Wire.Reply(id, pill.Snapshot()); return;
                case "stats": Wire.Reply(id, overlay.Stats()); return;
                case "quit": Leave(); return;
                default: Wire.Event("log", "message", "unknown command " + cmd); break;
            }
            Wire.Reply(id, true);
        }
    }
}
