using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;

namespace SkydiveUi
{
    // How busy each part of the screen is, so a note can go where it covers no words and is easy to read. The picture is looked
    // at once, in memory, and dropped; only a coarse count of edges is kept while one note is placed.
    class Calm
    {
        const int Cell = 8; readonly int[,] sum; readonly Rectangle area; readonly int cols, rows;
        Calm(Rectangle a, byte[] px, int stride)
        {
            area = a; cols = a.Width / Cell; rows = a.Height / Cell; sum = new int[rows + 1, cols + 1];
            for (int r = 0; r < rows; r++) for (int c = 0; c < cols; c++)
            {
                int n = 0;
                for (int y = r * Cell; y < (r + 1) * Cell - 1; y += 2) for (int x = c * Cell; x < (c + 1) * Cell - 1; x += 2)
                { int i = y * stride + x * 4; if (Step(px, i, i + 4) || Step(px, i, i + stride)) n++; }
                sum[r + 1, c + 1] = Math.Min(8, n) + sum[r, c + 1] + sum[r + 1, c] - sum[r, c];
            }
        }
        static bool Step(byte[] p, int a, int b) { return Math.Abs(p[a] - p[b]) + Math.Abs(p[a + 1] - p[b + 1]) + Math.Abs(p[a + 2] - p[b + 2]) > 60; }

        public static Calm Look(Rectangle a)
        {
            try
            {
                using (var b = new Bitmap(a.Width, a.Height, PixelFormat.Format32bppRgb))
                {
                    using (var g = Graphics.FromImage(b)) g.CopyFromScreen(a.Location, System.Drawing.Point.Empty, a.Size);
                    var d = b.LockBits(new Rectangle(0, 0, a.Width, a.Height), ImageLockMode.ReadOnly, b.PixelFormat); var px = new byte[d.Stride * a.Height];
                    try { Marshal.Copy(d.Scan0, px, 0, px.Length); } finally { b.UnlockBits(d); }
                    return new Calm(a, px, d.Stride);
                }
            }
            catch (Exception) { return null; }                                                    // no picture (a locked screen, say): place by distance alone
        }
        // 0 is empty background, 1 is solid text or detail.
        public double Busy(double x, double y, double w, double h)
        {
            int c0 = Fit((x - area.X) / Cell, cols), c1 = Fit((x + w - area.X) / Cell + 1, cols), r0 = Fit((y - area.Y) / Cell, rows), r1 = Fit((y + h - area.Y) / Cell + 1, rows), n = (c1 - c0) * (r1 - r0);
            return n <= 0 ? 0 : Math.Min(1, (sum[r1, c1] - sum[r0, c1] - sum[r1, c0] + sum[r0, c0]) / (n * 2.0));
        }
        static int Fit(double v, int max) { return (int)Math.Max(0, Math.Min(max, v)); }
    }
}
