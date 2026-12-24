using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;

namespace SkydiveUi
{
    // Keeps the last half minute of the microphone while a call is open, so words can be shown while they are being said.
    // It stays in memory and is cleared when the call ends.
    class Tap
    {
        const int Rate = 16000, Keep = Rate * 30, Block = Rate / 10 * 2;
        readonly short[] ring = new short[Keep]; long at; readonly object gate = new object(); volatile bool on; Thread thread;
        public long At { get { lock (gate) return at; } }
        public void Add(byte[] b, int n) { lock (gate) for (int i = 0; i + 1 < n; i += 2) ring[at++ % Keep] = BitConverter.ToInt16(b, i); }
        public short[] Since(long from)
        {
            lock (gate) { from = Math.Max(0, Math.Max(from, at - Keep)); var r = new short[Math.Max(0, at - from)]; for (int i = 0; i < r.Length; i++) r[i] = ring[(from + i) % Keep]; return r; }
        }

        [StructLayout(LayoutKind.Sequential, Pack = 1)] struct Format { public ushort Tag, Channels; public uint Rate, Bytes; public ushort Align, Bits, Extra; }
        [StructLayout(LayoutKind.Sequential)] struct Header { public IntPtr Data; public uint Length, Recorded; public IntPtr User; public uint Flags, Loops; public IntPtr Next, Reserved; }
        [DllImport("winmm")] static extern int waveInOpen(out IntPtr h, uint device, ref Format f, IntPtr callback, IntPtr user, uint flags);
        [DllImport("winmm")] static extern int waveInPrepareHeader(IntPtr h, IntPtr header, int size);
        [DllImport("winmm")] static extern int waveInUnprepareHeader(IntPtr h, IntPtr header, int size);
        [DllImport("winmm")] static extern int waveInAddBuffer(IntPtr h, IntPtr header, int size);
        [DllImport("winmm")] static extern int waveInStart(IntPtr h);
        [DllImport("winmm")] static extern int waveInReset(IntPtr h);
        [DllImport("winmm")] static extern int waveInClose(IntPtr h);

        public void Start() { Stop(); on = true; thread = new Thread(Run) { IsBackground = true }; thread.Start(); }
        public void Stop() { on = false; if (thread != null) thread.Join(1000); thread = null; lock (gate) Array.Clear(ring, 0, Keep); }

        void Run()
        {
            var f = new Format { Tag = 1, Channels = 1, Rate = Rate, Bytes = Rate * 2, Align = 2, Bits = 16 }; IntPtr h; int size = Marshal.SizeOf(typeof(Header)), flags = (int)Marshal.OffsetOf(typeof(Header), "Flags");
            using (var ready = new AutoResetEvent(false))
            {
                int err = waveInOpen(out h, 0xFFFFFFFF, ref f, ready.SafeWaitHandle.DangerousGetHandle(), IntPtr.Zero, 0x50000);       // default microphone; signals an event
                if (err != 0) { Wire.Event("log", "message", "live text off: microphone " + err); return; }
                var all = new List<IntPtr>(); var copy = new byte[Block];
                try
                {
                    for (int i = 0; i < 4; i++)
                    {
                        IntPtr p = Marshal.AllocHGlobal(size + Block); all.Add(p); Marshal.StructureToPtr(new Header { Data = p + size, Length = Block }, p, false);
                        if (waveInPrepareHeader(h, p, size) != 0 || waveInAddBuffer(h, p, size) != 0) return;
                    }
                    if (waveInStart(h) != 0) return;
                    for (int next = 0; on; )
                    {
                        ready.WaitOne(200);
                        while (on && (Marshal.ReadInt32(all[next], flags) & 1) != 0)            // full
                        {
                            var d = (Header)Marshal.PtrToStructure(all[next], typeof(Header)); int n = (int)Math.Min(d.Recorded, (uint)Block); Marshal.Copy(d.Data, copy, 0, n); Add(copy, n);
                            if (waveInAddBuffer(h, all[next], size) != 0) return;           // unplugged
                            next = (next + 1) % all.Count;
                        }
                    }
                }
                finally { waveInReset(h); foreach (var p in all) { waveInUnprepareHeader(h, p, size); Marshal.FreeHGlobal(p); } waveInClose(h); }
            }
        }
    }

    // A recording that arrives at the speed of speech, for automated tests.
    class Playback : Stream
    {
        readonly byte[] b; readonly Tap tap; int at; readonly System.Diagnostics.Stopwatch clock = System.Diagnostics.Stopwatch.StartNew();
        public Playback(byte[] data, Tap t) { b = data; tap = t; }
        public override int Read(byte[] to, int offset, int count)
        {
            int n = Math.Min(Math.Min(count, 3200), b.Length - at); if (n <= 0) return 0;
            int wait = (int)((at + n) / 32 - clock.ElapsedMilliseconds); if (wait > 0) Thread.Sleep(wait);
            Array.Copy(b, at, to, offset, n); at += n; var c = new byte[n]; Array.Copy(to, offset, c, 0, n); tap.Add(c, n); return n;
        }
        public override bool CanRead { get { return true; } } public override bool CanSeek { get { return false; } } public override bool CanWrite { get { return false; } }
        public override long Length { get { return b.Length; } } public override long Position { get { return at; } set { } }
        public override long Seek(long o, SeekOrigin s) { return at; } public override void Flush() { } public override void SetLength(long v) { } public override void Write(byte[] x, int o, int c) { }
    }
}
