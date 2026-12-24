using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Collections.Concurrent;
using System.Linq;
using System.Threading;
using System.Speech.Recognition;
using System.Speech.Synthesis;
using System.Windows.Threading;

namespace SkydiveUi
{
    // Offline speech recognition. Windows hears "stop" at once, finds where phrases end and gives the live text; the more
    // accurate recognizer in Ear.cs, if installed, then writes the words that are sent. Slipstream listens but never talks: replies are on-screen text.
    // The microphone opens only after the person turns it on.
    class Voice : IDisposable
    {
        static readonly string[] Words = { "stop", "stop now", "pause", "hold on", "wait", "resume", "continue" };
        readonly Dispatcher ui; SpeechRecognitionEngine ear;
        public bool On, Available;
        public event Action<string> Partial, Command, Problem; public event Action Talking, Began; public event Action<string, double> Final; public event Action<double> Level;
        readonly Ear better = new Ear(); readonly BlockingCollection<Action> work = new BlockingCollection<Action>(); readonly DispatcherTimer rest; int waiting, turn;
        public bool Reading { get { return Volatile.Read(ref waiting) > 0; } }
        public string Kind { get { return better.Usable ? "whisper" : "windows"; } }
        // Live words: while someone talks, the sound so far is read again and again and the text shown. phrase numbers the current one.
        readonly Tap tap = new Tap(); readonly DispatcherTimer live; long from = -1, read; int phrase; bool peeking;
        void Peek()
        {
            if (from < 0 || peeking || Reading || !better.Usable || tap.At - Math.Max(read, from) < 6400 || tap.At - from < 11200) return;
            short[] pcm = tap.Since(Math.Max(from, tap.At - 16000 * 20)); read = tap.At; int mine = phrase; peeking = true;
            try { work.Add(delegate { string s = ""; try { if (mine == Volatile.Read(ref phrase)) { var r = better.Read(pcm); if (r != null && r.Value.Value > .5) s = Ear.Clean(r.Value.Key); } } finally { Post(delegate { peeking = false; if (mine == phrase && s != "" && Partial != null) Partial(s); }); } }); }
            catch (InvalidOperationException) { }
        }
        public void Forget() { Interlocked.Increment(ref turn); }         // drops phrases still being read

        public Voice(Dispatcher d)
        {
            ui = d; rest = new DispatcherTimer(TimeSpan.FromSeconds(60), DispatcherPriority.Background, delegate { if (!On && !Reading) { rest.Stop(); work.Add(better.Rest); } }, d); rest.Stop(); live = new DispatcherTimer(TimeSpan.FromMilliseconds(150), DispatcherPriority.Background, delegate { Peek(); }, d); live.Stop();
            new Thread(delegate() { foreach (var a in work.GetConsumingEnumerable()) try { a(); } catch (Exception e) { Wire.Event("log", "message", "speech: " + e.Message); } better.Rest(); }) { IsBackground = true }.Start();
            try { Available = SpeechRecognitionEngine.InstalledRecognizers().Count > 0; } catch (Exception) { }
        }

        static SpeechRecognitionEngine Engine()
        {
            var all = SpeechRecognitionEngine.InstalledRecognizers();
            var pick = all.FirstOrDefault(r => r.Culture.Equals(CultureInfo.CurrentUICulture)) ?? all.First();
            var e = new SpeechRecognitionEngine(pick);
            e.LoadGrammar(new Grammar(new GrammarBuilder(new Choices(Words)) { Culture = pick.Culture }) { Name = "command", Priority = 10 });
            e.LoadGrammar(new DictationGrammar { Name = "dictation" });
            e.EndSilenceTimeout = TimeSpan.FromMilliseconds(500); e.EndSilenceTimeoutAmbiguous = TimeSpan.FromMilliseconds(650);
            return e;
        }

        public void Toggle()
        {
            if (On) { On = false; rest.Start(); live.Stop(); tap.Stop(); from = -1; phrase++; try { ear.RecognizeAsyncCancel(); ear.SetInputToNull(); } catch (InvalidOperationException) { } if (Level != null) Level(0); return; }
            try
            {
                if (ear == null) { ear = Engine(); Wire_(); }
                rest.Stop(); if (better.Usable) work.Add(better.Wake);
                ear.SetInputToDefaultAudioDevice(); ear.RecognizeAsync(RecognizeMode.Multiple); On = true; if (better.Usable) { tap.Start(); live.Start(); }
            }
            catch (Exception) { On = false; if (Problem != null) Problem(Available ? "No microphone is available. Check Windows sound and privacy settings." : "Windows speech recognition is not installed for this language. You can still type."); }
        }

        void Wire_()
        {
            ear.AudioLevelUpdated += delegate(object s, AudioLevelUpdatedEventArgs e) { Post(delegate { if (Level != null) Level(Math.Min(1, e.AudioLevel / 45.0)); }); };
            ear.SpeechDetected += delegate { Post(delegate { phrase++; from = Math.Max(0, tap.At - 9600); if (Began != null) Began(); }); };        // it notices a little after the first sound
            ear.SpeechHypothesized += delegate(object s, SpeechHypothesizedEventArgs e) { string t = e.Result.Text; Post(delegate { if (Talking != null) Talking(); if (!better.Usable && Partial != null) Partial(t); }); };      // Windows' own guess is often wrong, so it is shown only when it is all there is
            ear.SpeechRecognized += delegate(object s, SpeechRecognizedEventArgs e)
            {
                string t = e.Result.Text; double c = e.Result.Confidence; Post(delegate { phrase++; from = -1; });
                // A clear "stop" or "pause" acts at once. Anything less sure, and "resume", is checked by the better recognizer.
                bool cmd = e.Result.Grammar.Name == "command" && c > (better.Usable ? t == "resume" || t == "continue" ? 2 : .85 : .6);
                if (!cmd && Better(e.Result.Audio, t, c)) return;
                Post(delegate
                {
                    string word = t.StartsWith("stop") ? "stop" : t == "resume" || t == "continue" ? "resume" : "pause";
                    if (cmd) { if (Command != null) Command(word); }
                    else if (t.Length > 1 && Final != null) Final(char.ToUpper(t[0]) + t.Substring(1), c);
                });
            };
            ear.SpeechRecognitionRejected += delegate(object s, SpeechRecognitionRejectedEventArgs e) { Post(delegate { phrase++; from = -1; }); Better(e.Result.Audio, "", 0); };       // Windows gave up; the better one may not
            ear.RecognizeCompleted += delegate(object s, RecognizeCompletedEventArgs e)
            {
                if (e.Error != null) Post(delegate { On = false; if (Problem != null) Problem("The microphone disconnected."); });
            };
        }
        bool Better(RecognizedAudio a, string t, double c)
        {
            if (a == null || work.IsAddingCompleted || !better.Usable || t == "" && a.Duration.TotalSeconds < .3) return false;
            short[] pcm; using (var m = new MemoryStream()) { a.WriteToAudioStream(m); pcm = Mono16k(m.ToArray(), a.Format.SamplesPerSecond, a.Format.ChannelCount, a.Format.BitsPerSample); }
            if (pcm == null) return false;
            int mine = Volatile.Read(ref turn); Interlocked.Increment(ref waiting);
            Action read = delegate
            {
                string text = t; double sure = c;
                try { if (mine == Volatile.Read(ref turn)) { var r = better.Read(pcm); if (r != null) { text = Ear.Clean(r.Value.Key); sure = r.Value.Value; if (t == "" && sure < .75) text = ""; } else if (t == "") { text = "…?"; sure = 0; } } }
                finally
                {
                    Post(delegate
                    {
                        Interlocked.Decrement(ref waiting); if (mine != turn || text.Length < 2) return;
                        string w = Ear.Bare(text);
                        if (w == "stop" || w == "stop now") { if (Command != null) Command("stop"); }
                        else if (w == "pause" || w == "hold on" || w == "wait") { if (Command != null) Command("pause"); }
                        else if ((w == "resume" || w == "continue") && sure > .5) { if (Command != null) Command("resume"); }
                        else if (Final != null) Final(char.ToUpper(text[0]) + text.Substring(1), sure);
                    });
                }
            };
            try { work.Add(read); } catch (InvalidOperationException) { }        // the bar is closing
            return true;
        }

        static short[] Mono16k(byte[] b, int rate, int channels, int bits)
        {
            if (bits != 16 || rate < 8000 || channels < 1) return null;
            int n = b.Length / 2 / channels; var x = new double[n]; if (n < 2) return null;
            for (int i = 0; i < n; i++) { for (int k = 0; k < channels; k++) x[i] += BitConverter.ToInt16(b, (i * channels + k) * 2); x[i] /= channels; }
            if (rate == 16000) return Array.ConvertAll(x, z => (short)z);
            var y = new short[(int)((long)n * 16000 / rate)]; double step = rate / 16000.0;
            for (int i = 0; i < y.Length; i++)
            {
                double at = i * step, sum = 0; int from = (int)at, to = Math.Min(n, Math.Max(from + 1, (int)(at + step)));      // average, so high tones do not fold back
                if (step < 1) { int j = Math.Min(n - 1, from + 1); sum = x[from] + (x[j] - x[from]) * (at - from); } else { for (int j = from; j < to; j++) sum += x[j]; sum /= to - from; }
                y[i] = (short)sum;
            }
            return y;
        }

        // Plays a recording into the same path as the microphone, for automated tests.
        public void Hear(string wav)
        {
            if (ear == null) { ear = Engine(); Wire_(); }
            byte[] b = File.ReadAllBytes(wav); var pcm = new byte[b.Length - 44]; Array.Copy(b, 44, pcm, 0, pcm.Length); live.Start();
            ear.SetInputToAudioStream(new Playback(pcm, tap), new System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, System.Speech.AudioFormat.AudioBitsPerSample.Sixteen, System.Speech.AudioFormat.AudioChannel.Mono)); ear.RecognizeAsync(RecognizeMode.Multiple);
        }

        void Post(Action a) { ui.BeginInvoke(a); }

        public void Dispose() { rest.Stop(); live.Stop(); tap.Stop(); work.CompleteAdding(); better.Rest(); if (ear != null) ear.Dispose(); ear = null; }

        // Synthesizes speech to memory and recognizes it, so the pipeline is testable without a microphone.
        public static int SelfTest()
        {
            var r = new Dictionary<string, object>();
            try
            {
                foreach (string phrase in new[] { "stop", "open the browser and show me the weather" })
                using (var wav = new MemoryStream())
                {
                    using (var m = new SpeechSynthesizer()) { m.SetOutputToWaveStream(wav); m.Speak(phrase); }
                    wav.Position = 0;
                    using (var e = Engine())
                    {
                        e.SetInputToWaveStream(wav); var got = e.Recognize();
                        r[phrase] = got == null ? null : new Dictionary<string, object> { { "text", got.Text }, { "grammar", got.Grammar.Name }, { "confidence", got.Confidence } };
                    }
                }
            }
            catch (Exception e) { r["error"] = e.Message; }
            Wire.Send(r); return r.ContainsKey("error") ? 1 : 0;
        }
    }
}
