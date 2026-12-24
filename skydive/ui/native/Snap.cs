using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace SkydiveUi
{
    // The little photographer above the bar when Claude takes a picture of the screen. Decoration only: nothing waits for it.
    // The sheet is assets/snap.png: frames of 145 x 24, stacked, 60 a second.
    class Snap : FrameworkElement
    {
        const int W = 145, H = 24, Fps = 60; const double B = 2, Gap = 12;
        static List<BitmapSource> frames; DateTime from = DateTime.MinValue; bool on; public int Played;
        public bool On { get { return on; } }
        public Snap()
        {
            Width = W * B; Height = H * B; Margin = new Thickness(0, 0, 0, 4); IsHitTestVisible = false; Visibility = Visibility.Collapsed;
            RenderOptions.SetEdgeMode(this, EdgeMode.Aliased); RenderOptions.SetBitmapScalingMode(this, BitmapScalingMode.NearestNeighbor);
        }
        public void Play()
        {
            if (on || Look.Still || (DateTime.Now - from).TotalSeconds < Gap) return;          // a long task takes many pictures
            if (frames == null)
            {
                frames = new List<BitmapSource>();
                using (var s = Brand.Resource("snap.png"))
                {
                    var all = new FormatConvertedBitmap(BitmapDecoder.Create(s, BitmapCreateOptions.IgnoreColorProfile, BitmapCacheOption.OnLoad).Frames[0], PixelFormats.Pbgra32, null, 0); var row = new byte[W * H * 4];
                    for (int y = 0; y + H <= all.PixelHeight; y += H) { all.CopyPixels(new Int32Rect(0, y, W, H), row, W * 4, 0); var f = BitmapSource.Create(W, H, 96, 96, PixelFormats.Pbgra32, null, row, W * 4); f.Freeze(); frames.Add(f); }
                }
            }
            from = DateTime.Now; on = true; Played++; Visibility = Visibility.Visible; CompositionTarget.Rendering += Tick;
        }
        public void End() { if (!on) return; on = false; CompositionTarget.Rendering -= Tick; Visibility = Visibility.Collapsed; }
        int At { get { return (int)((DateTime.Now - from).TotalSeconds * Fps); } }
        void Tick(object s, EventArgs e) { if (At >= frames.Count + 20) End(); else InvalidateVisual(); }       // the finished photo stays a moment
        protected override void OnRender(DrawingContext d) { if (on) d.DrawImage(frames[Math.Min(frames.Count - 1, Math.Max(0, At))], new Rect(0, 0, W * B, H * B)); }
    }
}
