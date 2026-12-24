using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;

namespace SkydiveUi
{
    // A harmless native form for desktop-mode smoke tests. Runs as its own process.
    static class PracticeWindow
    {
        static T Named<T>(StackPanel p, string label, T c) where T : Control
        {
            p.Children.Add(new TextBlock { Text = label, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 10, 0, 3) });
            AutomationProperties.SetName(c, label); c.FontSize = 15; p.Children.Add(c); return c;
        }
        public static void Open(Application app)
        {
            var p = new StackPanel { Margin = new Thickness(24) };
            var name = Named(p, "Full name", new TextBox { Padding = new Thickness(4) });
            var color = Named(p, "Color", new ComboBox { ItemsSource = new[] { "Choose", "Red", "Green", "Blue" }, SelectedIndex = 0 });
            var level = Named(p, "Level", new Slider { Minimum = 0, Maximum = 100, IsMoveToPointEnabled = true });
            Named(p, "Password", new PasswordBox { Padding = new Thickness(4) });
            var send = new Button { Content = "Submit", FontSize = 15, Padding = new Thickness(18, 6, 18, 6), Margin = new Thickness(0, 16, 0, 10), HorizontalAlignment = HorizontalAlignment.Left };
            var result = new TextBlock { FontSize = 15 }; p.Children.Add(send); p.Children.Add(result);
            send.Click += delegate { result.Text = "Saved: " + name.Text + ", " + color.SelectedItem + ", level " + (int)level.Value; };
            var w = new Window { Title = "Harness practice window", Content = p, Width = 460, Height = 440, WindowStartupLocation = WindowStartupLocation.CenterScreen, Topmost = true };
            w.Closed += delegate { app.Shutdown(); }; w.Show(); w.Activate();
        }
    }
}
