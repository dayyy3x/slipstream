// Slipstream.exe: starts launch.py without a console window and explains any failure.
using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;
using System.Windows.Forms;

[assembly: AssemblyTitle("Slipstream")]
[assembly: AssemblyProduct("Slipstream")]
[assembly: AssemblyVersion("0.6.1.0")]

static class Launcher
{
    [STAThread]
    static int Main()
    {
        string root = AppDomain.CurrentDomain.BaseDirectory, script = Path.Combine(root, "launch.py");
        if (!File.Exists(script)) return Fail("launch.py is missing. Keep Slipstream.exe inside the skydive-harness folder.", 2);
        var tail = new StringBuilder();
        try
        {
            using (var p = new Process())
            {
                p.StartInfo = new ProcessStartInfo("python", "-I \"" + script + "\"") {
                    UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = root, RedirectStandardError = true, StandardErrorEncoding = Encoding.UTF8 };
                p.StartInfo.EnvironmentVariables["PYTHONUTF8"] = "1";
                p.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e) { if (e.Data != null) lock (tail) { tail.AppendLine(e.Data); if (tail.Length > 4000) tail.Remove(0, tail.Length - 4000); } };
                p.Start(); p.BeginErrorReadLine(); p.WaitForExit();
                if (p.ExitCode == 0) return 0;
                string text = tail.ToString().Trim();
                if (p.ExitCode == 9009 || text.Contains("Microsoft Store")) return Fail("Python 3.10 or newer is not installed.", 1);
                if (p.ExitCode != 3 && text.Contains("Traceback")) text = "Slipstream stopped unexpectedly:\n\n" + text.Substring(text.LastIndexOf('\n') + 1);
                return Fail(text == "" ? "Slipstream stopped unexpectedly (code " + p.ExitCode + ")." : text, p.ExitCode);
            }
        }
        catch (Win32Exception) { return Fail("Python 3.10 or newer is not installed, or is not on your PATH.", 1); }
    }
    static int Fail(string message, int code)
    {
        MessageBox.Show(message, "Slipstream", MessageBoxButtons.OK, code == 3 ? MessageBoxIcon.Information : MessageBoxIcon.Error);
        return code;
    }
}
