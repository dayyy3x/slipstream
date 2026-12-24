using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;

namespace SkydiveUi
{
    // The more accurate offline recognizer (whisper.cpp), if its files are in the speech folder. It runs in a second copy
    // of this program, so a fault in it cannot take the bar down. Sound goes in and text comes out through private pipes.
    class Ear
    {
        public static string Folder = "";
        static string Model { get { return Path.Combine(Folder, "model.bin"); } }
        static string Engine { get { return Path.Combine(Folder, "engine"); } }
        public static bool Installed { get { try { return Folder != "" && File.Exists(Model) && File.Exists(Path.Combine(Engine, "whisper.dll")); } catch (ArgumentException) { return false; } } }

        Process p; int faults; readonly object gate = new object();
        public bool Usable { get { return faults < 3 && Installed; } }

        public void Wake()
        {
            lock (gate)
            {
                if (p != null && !p.HasExited) return;
                p = Process.Start(new ProcessStartInfo(typeof(Ear).Assembly.Location, "--ear \"" + Folder.TrimEnd('\\', '/') + "\"") { UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true, RedirectStandardOutput = true, StandardOutputEncoding = Encoding.UTF8 });
                // Its threads wait for each other, so on a busy PC at normal priority a second's work can take half a minute.
                try { p.PriorityClass = ProcessPriorityClass.AboveNormal; } catch (InvalidOperationException) { } catch (System.ComponentModel.Win32Exception) { }
            }
        }
        public void Rest() { lock (gate) { if (p == null) return; try { if (!p.HasExited) p.Kill(); } catch (InvalidOperationException) { } catch (System.ComponentModel.Win32Exception) { } p.Dispose(); p = null; } }

        // Null when it could not be used; the caller then keeps what Windows heard.
        public KeyValuePair<string, double>? Read(short[] pcm)
        {
            const int most = 16000 * 25; if (pcm.Length <= most) return Piece(pcm);          // it reads half a minute at a time
            string text = ""; double sum = 0;
            for (int i = 0; i < pcm.Length; i += most) { int n = Math.Min(most, pcm.Length - i); var part = new short[n]; Array.Copy(pcm, i, part, 0, n); var r = Piece(part); if (r == null) return null; text += " " + r.Value.Key; sum += r.Value.Value * n; }
            return new KeyValuePair<string, double>(text, sum / pcm.Length);
        }
        KeyValuePair<string, double>? Piece(short[] pcm)
        {
            if (!Usable) return null;
            try
            {
                Wake(); var q = p; var b = new byte[4 + pcm.Length * 2]; BitConverter.GetBytes(pcm.Length).CopyTo(b, 0); Buffer.BlockCopy(pcm, 0, b, 4, pcm.Length * 2);
                q.StandardInput.BaseStream.Write(b, 0, b.Length); q.StandardInput.BaseStream.Flush();
                var line = Task.Run(() => q.StandardOutput.ReadLine());
                if (!line.Wait(15000) || line.Result == null) throw new IOException("no answer");
                var m = new Msg(Wire.Json.Deserialize<Dictionary<string, object>>(line.Result)); faults = 0;
                return new KeyValuePair<string, double>(m.S("text"), m.D("p"));
            }
            catch (Exception e) { faults++; Wire.Event("log", "message", "speech: " + e.GetType().Name); Rest(); return null; }
        }

        // It writes "you" for silence and bumps, notes sounds in brackets, and can repeat a very short word.
        public static string Clean(string s)
        {
            s = Regex.Replace(s, @"\[[^\]]*\]|\([^)]*\)|\*[^*]*\*|♪", " "); s = Regex.Replace(s, @"\s+", " ").Trim();
            var w = s.Split(' ').Select(Bare).ToArray();
            if (w.Length > 1 && w.Distinct().Count() == 1) s = s.Split(' ')[0].TrimEnd(',');
            var again = Regex.Match(s, @"^(\S+(?: \S+)+?)[,.]?(?: \1[,.]?)+[!?]?$", RegexOptions.IgnoreCase); if (again.Success) s = again.Groups[1].Value;      // it can repeat a very short phrase
            return Bare(s) == "" || Bare(s) == "you" ? "" : char.ToUpper(s[0]) + s.Substring(1);
        }
        public static string Bare(string s) { return Regex.Replace(s.ToLowerInvariant(), @"[^\w' ]", "").Trim(); }

        // ------------------------------------------------------------ the second copy
        [DllImport("kernel32", CharSet = CharSet.Unicode, SetLastError = true)] static extern bool SetDllDirectory(string d);
        [DllImport("ggml", CallingConvention = CallingConvention.Cdecl)] static extern void ggml_backend_load_all_from_path(byte[] dir);
        [DllImport("whisper", CallingConvention = CallingConvention.Cdecl)] static extern IntPtr whisper_context_default_params_by_ref();
        [DllImport("whisper", CallingConvention = CallingConvention.Cdecl)] static extern IntPtr whisper_full_default_params_by_ref(int strategy);
        [DllImport("whisper", CallingConvention = CallingConvention.Cdecl)] static extern void whisper_free_params(IntPtr p);
        // Large structures are passed by address in the Windows x64 convention.
        [DllImport("whisper", CallingConvention = CallingConvention.Cdecl)] static extern IntPtr whisper_init_from_file_with_params(byte[] path, IntPtr p);
        [DllImport("whisper", CallingConvention = CallingConvention.Cdecl)] static extern int whisper_full(IntPtr c, IntPtr p, float[] s, int n);
        [DllImport("whisper", CallingConvention = CallingConvention.Cdecl)] static extern int whisper_full_n_segments(IntPtr c);
        [DllImport("whisper", CallingConvention = CallingConvention.Cdecl)] static extern IntPtr whisper_full_get_segment_text(IntPtr c, int i);
        [DllImport("whisper", CallingConvention = CallingConvention.Cdecl)] static extern int whisper_full_n_tokens(IntPtr c, int i);
        [DllImport("whisper", CallingConvention = CallingConvention.Cdecl)] static extern float whisper_full_get_token_p(IntPtr c, int i, int j);
        delegate void Log(int level, IntPtr text, IntPtr user);
        [DllImport("whisper", CallingConvention = CallingConvention.Cdecl)] static extern void whisper_log_set(Log l, IntPtr user);
        static readonly Log Quiet = delegate { };

        static byte[] Utf8(string s) { return Encoding.UTF8.GetBytes(s + "\0"); }
        static string Text(IntPtr p) { int n = 0; while (Marshal.ReadByte(p, n) != 0) n++; var b = new byte[n]; Marshal.Copy(p, b, 0, n); return Encoding.UTF8.GetString(b); }

        public static int Serve(string folder)
        {
            Folder = folder; SetDllDirectory(Engine); ggml_backend_load_all_from_path(Utf8(Engine)); whisper_log_set(Quiet, IntPtr.Zero);
            IntPtr cp = whisper_context_default_params_by_ref(); Marshal.WriteByte(cp, 0, 0);          // processor only
            IntPtr c = whisper_init_from_file_with_params(Utf8(Model), cp); if (c == IntPtr.Zero) return 2;
            using (var r = new BinaryReader(Console.OpenStandardInput()))
                while (true)
                {
                    int n; byte[] raw; try { n = r.ReadInt32(); if (n <= 0 || n > 16000 * 300) return 3; raw = r.ReadBytes(n * 2); } catch (EndOfStreamException) { return 0; }
                    if (raw.Length < n * 2) return 0;
                    var s = new float[4800 + n + 8000]; for (int i = 0; i < n; i++) s[4800 + i] = BitConverter.ToInt16(raw, i * 2) / 32768f;
                    IntPtr f = whisper_full_default_params_by_ref(0);       // field positions are those of whisper.h in build b5907
                    Marshal.WriteInt32(f, 4, Math.Max(2, Math.Min(6, Environment.ProcessorCount / 2)));
                    Marshal.WriteByte(f, 21, 1); Marshal.WriteByte(f, 22, 1); Marshal.WriteByte(f, 25, 0); Marshal.WriteByte(f, 27, 0); Marshal.WriteByte(f, 114, 1);
                    Marshal.WriteInt32(f, 56, Math.Min(1500, Math.Max(384, s.Length / 320 + 128)));        // only as much context as there is sound: much faster. Below 384 it stumbles on phrases of two or three words
                    var t = new StringBuilder(); double sum = 0; int all = 0;
                    if (whisper_full(c, f, s, s.Length) == 0)
                        for (int k = 0; k < whisper_full_n_segments(c); k++) { t.Append(Text(whisper_full_get_segment_text(c, k))); for (int j = 0; j < whisper_full_n_tokens(c, k); j++, all++) sum += whisper_full_get_token_p(c, k, j); }
                    whisper_free_params(f);
                    var m = new Dictionary<string, object>(); m["text"] = t.ToString(); m["p"] = all == 0 ? 0 : sum / all; Wire.Send(m);
                }
        }
    }
}
