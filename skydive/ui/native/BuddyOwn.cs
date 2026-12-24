using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace SkydiveUi
{
    // The user's own characters: PNG sheets in the characters folder (see CHARACTERS.md). They join the shuffled deck. One dropped in while the bar is open plays next.
    partial class Buddy
    {
        public int FrameW = 144, FrameH = 36; public static string Folder = "", Bundled = "";          // Bundled: the set that comes with Slipstream
        static readonly Dictionary<string, DateTime> known = new Dictionary<string, DateTime>(); static readonly List<string> mine = new List<string>(), fresh = new List<string>();
        static bool scanned; List<BitmapSource> frames; double fps;
        public bool Own { get { return frames != null; } }

        static void Scan()
        {
            try
            {
                var now = new[] { Folder, Bundled }.Where(d => d != "" && Directory.Exists(d)).SelectMany(d => Directory.GetFiles(d, "*.png").OrderBy(f => f).Take(200)).ToList();
                var added = new List<string>(); foreach (var f in now) { var at = File.GetLastWriteTimeUtc(f); DateTime was; if (!known.TryGetValue(f, out was) || was != at) { known[f] = at; added.Add(f); } }
                if (scanned && added.Count <= 3) fresh.AddRange(added.Where(f => !fresh.Contains(f))); scanned = true;          // a whole set, or what was there at the start, is shuffled in
                fresh.RemoveAll(f => !now.Contains(f)); if (!now.SequenceEqual(mine)) { mine.Clear(); mine.AddRange(now); deck.RemoveAll(i => i >= Scenes); for (int i = 0; deck.Count > 0 && i < mine.Count; i++) if (!fresh.Contains(mine[i])) deck.Insert(dice.Next(deck.Count + 1), Scenes + i); }
            }
            catch (IOException) { } catch (UnauthorizedAccessException) { }
        }
        // Cuts a sheet into frames. A frame is 144 x 36, or the lower 145 x 24; any exact enlargement works: the middle of each big pixel is taken. Null if the size is wrong.
        List<BitmapSource> Cut(string file)
        {
            try
            {
                if (new FileInfo(file).Length > 8 << 20) return null; BitmapSource src;
                using (var s = File.OpenRead(file))
                {
                    var f = BitmapDecoder.Create(s, BitmapCreateOptions.DelayCreation | BitmapCreateOptions.IgnoreColorProfile, BitmapCacheOption.None).Frames[0]; bool low = f.PixelWidth % 145 == 0; FrameW = low ? 145 : 144; FrameH = low ? 24 : 36; int k0 = f.PixelWidth / FrameW;
                    if (k0 < 1 || f.PixelWidth % FrameW != 0 || f.PixelHeight % (FrameH * k0) != 0 || (long)f.PixelWidth * f.PixelHeight > 24000000) return null;
                    src = new FormatConvertedBitmap(f, PixelFormats.Bgra32, null, 0); int k = k0, w = f.PixelWidth, n = Math.Min(120, f.PixelHeight / (FrameH * k)); var line = new byte[w * 4]; var list = new List<BitmapSource>();
                    for (int i = 0; i < n; i++)
                    {
                        var px = new byte[FrameW * FrameH * 4];
                        for (int y = 0; y < FrameH; y++) { src.CopyPixels(new Int32Rect(0, (i * FrameH + y) * k + k / 2, w, 1), line, w * 4, 0); for (int x = 0; x < FrameW; x++) Buffer.BlockCopy(line, (x * k + k / 2) * 4, px, (y * FrameW + x) * 4, 4); }
                        var b = BitmapSource.Create(FrameW, FrameH, 96, 96, PixelFormats.Bgra32, null, px, FrameW * 4); b.Freeze(); list.Add(b);
                    }
                    return list;
                }
            }
            catch (Exception) { return null; }          // a damaged or half-saved picture: the built-in ones play on
        }
        bool Load(int scene)
        {
            frames = null; if (scene < Scenes || scene - Scenes >= mine.Count) return false; string file = mine[scene - Scenes]; frames = Cut(file); if (frames == null) return false;
            var m = Regex.Match(Path.GetFileNameWithoutExtension(file), @"(\d{1,2}(?:\.\d{1,2})?)fps$", RegexOptions.IgnoreCase); fps = m.Success ? Math.Max(1, Math.Min(30, double.Parse(m.Groups[1].Value, System.Globalization.CultureInfo.InvariantCulture))) : 12; return true;
        }
        void DrawOwn(double t, double W, double left)
        {
            double sink = Math.Round(FrameH * (1 - Ease(t / .22) + Ease(1 - left / .22))) * B; d.PushClip(new RectangleGeometry(new Rect(-40, -FrameH * B, W + 80, FrameH * B)));
            d.DrawImage(frames[(int)(t * fps) % frames.Count], new Rect(Math.Round((W - FrameW * B) / 2), -FrameH * B + sink, FrameW * B, FrameH * B)); d.Pop();
        }
    }
}
