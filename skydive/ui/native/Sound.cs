using System;
using System.Runtime.InteropServices;

namespace SkydiveUi
{
    // Short, quiet sound effects made for Slipstream (packaging/make_sounds.py). Never speech. The menu picks a set or turns them off.
    static class Sound
    {
        public static readonly string[] Sets = { "warm", "glass", "wood", "off" };
        public static string Set = "warm", Last = ""; static DateTime at; static GCHandle held;
        [DllImport("winmm.dll")] static extern bool PlaySound(IntPtr data, IntPtr module, uint flags);
        public static string Title { get { return Set == "off" ? "off" : char.ToUpper(Set[0]) + Set.Substring(1); } }
        public static void Use(string s) { if (Array.IndexOf(Sets, s) >= 0) Set = s; }
        public static void Next() { Set = Sets[(Array.IndexOf(Sets, Set) + 1) % Sets.Length]; Wire.Event("sound", "name", Set); Play("reply"); }
        const double Loud = .24;                     // they sit under whatever else is playing
        static void Soften(byte[] b) { for (int i = 44; i + 1 < b.Length; i += 2) { short v = (short)(BitConverter.ToInt16(b, i) * Loud); b[i] = (byte)v; b[i + 1] = (byte)(v >> 8); } }
        public static void Play(string name)
        {
            Last = name; if (Set == "off" || Program.Test) return;
            if ((DateTime.Now - at).TotalMilliseconds < 150 && name != "ask" && name != "stopped") return; at = DateTime.Now;      // no pile-ups; the important ones always play
            using (var s = Brand.Resource("sound-" + Set + "-" + name + ".wav"))
            {
                if (s == null) return; var b = new byte[s.Length]; s.Read(b, 0, b.Length); Soften(b);
                PlaySound(IntPtr.Zero, IntPtr.Zero, 0); if (held.IsAllocated) held.Free(); held = GCHandle.Alloc(b, GCHandleType.Pinned);      // the memory must outlive the sound
                PlaySound(held.AddrOfPinnedObject(), IntPtr.Zero, 0x4 | 0x1 | 0x2);                                                       // from memory, in the background, no default beep
            }
        }
    }
}
