// Squad Chatter: the app that hosts the bridge (SquadChatter.exe).
// It finds the add-on, checks what the bridge needs (Python, Ollama, the model, the add-on turned on, who owns party
// chat), runs squadchatter_bridge.py in the background with no console window, and shows what your squad says.
// Opened by the XI: Forever Offline launcher's Mods page ("Open", with --kit/--server) or by its desktop shortcut.
// Built with build.ps1 (C#, .NET Framework 4.8, WPF). MIT, like the rest of Squad Chatter.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using J = System.Collections.Generic.Dictionary<string, object>;

namespace SquadChatterApp {

public static class Program {
 [STAThread]
 public static int Main(string[] args) {
  var options = Options.Parse(args);
  var home = options.FindAddon();
  if (options.Play && home == null) return 1;
  // Create before the mutex so concurrent PLAY requests survive WPF initialization.
  var key = (home ?? "").TrimEnd('\\', '/').ToUpperInvariant();
  using (var hash = System.Security.Cryptography.SHA256.Create())
  using (var play = new EventWaitHandle(false, EventResetMode.AutoReset,
      @"Local\SquadChatterPlay-" + BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(key))))) {
   bool first;
   using (var mutex = new Mutex(true, "Local\\SquadChatterApp", out first)) {
    if (!first) {
     if (options.Play) { play.Set(); return 0; }
     MessageBox.Show("Squad Chatter is already open.", "Squad Chatter", MessageBoxButton.OK, MessageBoxImage.Information);
     return 0;
    }
    var app = new Application { ShutdownMode = ShutdownMode.OnMainWindowClose };
    using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream("Skin.xaml"))
     app.Resources = (ResourceDictionary)XamlReader.Load(s);
    var w = new MainWindow(options, play);
    if (options.Play) { w.ShowActivated = false; w.WindowState = WindowState.Minimized; }
    app.Run(w);
   }
  }
  return 0;
 }
}

// ------------------------------------------------------------------ command line and where the add-on is
public class Options {
 public string Kit, Server, Addon;
 public bool Play;
 public static Options Parse(string[] a) {
  var o = new Options();
  for (int i = 0; i < a.Length; i++) {
   string next = i + 1 < a.Length ? a[i + 1] : null;
   switch (a[i].ToLowerInvariant()) {
    case "--play": o.Play = true; break;
    case "--kit": o.Kit = next; i++; break;
    case "--server": o.Server = next; i++; break;
    case "--addon": o.Addon = next; i++; break;
   }
  }
  return o;
 }

 static bool IsAddon(string d) => !string.IsNullOrEmpty(d) && File.Exists(Path.Combine(d, "squadchatter_bridge.py")) && File.Exists(Path.Combine(d, "squadchatter.lua"));

 static string AshitaFromKit(string kit) {
  if (string.IsNullOrEmpty(kit)) return null;
  try {
   var cfgPath = Path.Combine(kit, "config.json");
   if (File.Exists(cfgPath)) {
    var cfg = new JavaScriptSerializer().Deserialize<J>(File.ReadAllText(cfgPath));
    object v;
    if (cfg != null && cfg.TryGetValue("ashita_dir", out v) && v is string && Directory.Exists((string)v)) return (string)v;
   }
  } catch { }
  return Path.Combine(kit, "Ashita");
 }

 // The installed add-on: an explicit --addon, this exe's own folder when it sits in Ashita\addons, the launcher's Ashita
 // (--kit / --server), this exe's folder (a source checkout), or the usual install folder.
 public string FindAddon() {
  var here = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
  var tries = new List<string>();
  if (!string.IsNullOrEmpty(Addon)) tries.Add(Addon);
  if (string.Equals(Path.GetFileName(Path.GetDirectoryName(here) ?? ""), "addons", StringComparison.OrdinalIgnoreCase)) tries.Add(here);
  var ash = AshitaFromKit(Kit);
  if (ash != null) tries.Add(Path.Combine(ash, "addons", "squadchatter"));
  if (!string.IsNullOrEmpty(Server)) {
   var root = Path.GetDirectoryName(Server.TrimEnd('\\', '/'));
   if (root != null) tries.Add(Path.Combine(root, "Ashita", "addons", "squadchatter"));
  }
  tries.Add(here);
  tries.Add(@"C:\XIForeverOffline\XI Forever Offline\Ashita\addons\squadchatter");
  foreach (var t in tries) if (IsAddon(t)) return Path.GetFullPath(t);
  return null;
 }
}

// ------------------------------------------------------------------ the bridge process
public class Bridge {
 Process proc;
 public string Home, Python;
 public bool Running => proc != null && !proc.HasExited;
 public DateTime Started;
 public event Action<string> Line;
 public event Action<int> Exited;

 public static string FindPython() {
  foreach (var (exe, pre) in new[] { ("py", "-3 "), ("python", ""), ("python3", "") }) {
   try {
    var psi = new ProcessStartInfo(exe, pre + "-c \"import sys;print(sys.executable);print('%d.%d' % sys.version_info[:2])\"") {
     UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true
    };
    using (var p = Process.Start(psi)) {
     var text = p.StandardOutput.ReadToEnd();
     p.WaitForExit(15000);
     var lines = text.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries);
     if (p.ExitCode == 0 && lines.Length >= 2 && File.Exists(lines[0].Trim())) {
      var v = lines[1].Trim().Split('.');
      int major, minor;
      if (int.TryParse(v[0], out major) && int.TryParse(v[1], out minor) && (major > 3 || (major == 3 && minor >= 8)))
       return lines[0].Trim();
     }
    }
   } catch { }
  }
  return null;
 }

 static ProcessStartInfo Start(string python, string home, string args) {
  var psi = new ProcessStartInfo(python, args) {
   UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = home,
   RedirectStandardOutput = true, RedirectStandardError = true,
   StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
  };
  psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
  psi.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
  psi.EnvironmentVariables["SQUADCHATTER_APP"] = "1";
  return psi;
 }

 public static J Status(string python, string home) {
  var psi = Start(python, home, "-B app_status.py --home \"" + home + "\"");
  using (var p = Process.Start(psi)) {
   var text = p.StandardOutput.ReadToEnd();
   p.WaitForExit(30000);
   var line = text.Split(new[] { '\n' }, StringSplitOptions.RemoveEmptyEntries).LastOrDefault(l => l.TrimStart().StartsWith("{"));
   if (line == null) throw new Exception("The status check gave no answer.");
   return new JavaScriptSerializer().Deserialize<J>(line);
  }
 }

 public static bool ExternalRunning(string home) {
  try {
   using (var file = File.Open(Path.Combine(home, "bridge", "running.lock"), FileMode.Open, FileAccess.Read, FileShare.ReadWrite)) {
    file.ReadByte(); // Windows enforces the Python bridge's byte-range lock.
   }
  } catch (IOException e) { return (e.HResult & 65535) == 33; }
  catch (UnauthorizedAccessException) { }
  return false;
 }

 public void Run() {
  if (Running) return;
  proc = new Process { StartInfo = Start(Python, Home, "-u squadchatter_bridge.py"), EnableRaisingEvents = true };
  proc.OutputDataReceived += (s, e) => { if (e.Data != null) Line?.Invoke(e.Data); };
  proc.ErrorDataReceived += (s, e) => { if (e.Data != null) Line?.Invoke("!! " + e.Data); };
  proc.Exited += (s, e) => { int code = -1; try { code = proc.ExitCode; } catch { } Exited?.Invoke(code); };
  try { proc.Start(); }
  catch { proc.Dispose(); proc = null; throw; }
  Started = DateTime.Now;
  proc.BeginOutputReadLine();
  proc.BeginErrorReadLine();
 }

 // The bridge's own way out (bridge/stop.request): it saves its memory and state first. Killed only if it doesn't stop.
 public async Task Stop(int seconds = 12) {
  if (!Running) return;
  try {
   Directory.CreateDirectory(Path.Combine(Home, "bridge"));
   File.WriteAllText(Path.Combine(Home, "bridge", "stop.request"), "");
  } catch { }
  var until = DateTime.Now.AddSeconds(seconds);
  while (Running && DateTime.Now < until) await Task.Delay(200);
  if (Running) { try { proc.Kill(); } catch { } }
 }

 public void StopNow() {
  if (!Running) return;
  try { File.WriteAllText(Path.Combine(Home, "bridge", "stop.request"), ""); } catch { }
  try { if (!proc.WaitForExit(8000)) proc.Kill(); } catch { }
 }
}

// ------------------------------------------------------------------ the window
public class MainWindow : Window {
 // Moogle colours: plum night, cream fur, pom-pom red, wing lavender, blush pink.
 const string Ink = "#1A1322", Panel = "#241A2E", PanelHi = "#2E2239", Edge = "#45344F", White = "#FFF4E6", Muted = "#D3C0CE",
  Dim = "#9A86A0", Gold = "#FFD27A", Aqua = "#C9B6FF", Green = "#9BE3B8", Red = "#FF6B7D", Violet = "#F7A8C8", Clear = "#00000000",
  Fur = "#FFF4E6", FurShade = "#EAD9C6", Pom = "#E8475F", PomLight = "#FF8FA0", Wing = "#B9A7E8", Blush = "#F7A8C8", Plum = "#5A3B57";
 static readonly string[] SpeakerColors = { "#FFB3C1", "#C9B6FF", "#FFD27A", "#9BE3B8", "#8FD3FF", "#FFAE8A", "#E3B5FF", "#B8F0D8" };

 static readonly Dictionary<string, Brush> brushes = new Dictionary<string, Brush>();
 static Brush B(string hex) {
  Brush b;
  if (!brushes.TryGetValue(hex, out b)) { b = (Brush)new BrushConverter().ConvertFromString(hex); b.Freeze(); brushes[hex] = b; }
  return b;
 }
 static TextBlock T(string s, double size = 14, string color = White, bool bold = false) =>
  new TextBlock { Text = s, FontSize = size, Foreground = B(color), FontWeight = bold ? FontWeights.SemiBold : FontWeights.Normal,
                  TextWrapping = TextWrapping.Wrap, VerticalAlignment = VerticalAlignment.Center, FontFamily = new FontFamily("Segoe UI") };
 static Border Box(UIElement child, string bg = Panel, double pad = 16, double rad = 12, string edge = Edge) =>
  new Border { Child = child, Background = B(bg), CornerRadius = new CornerRadius(rad), Padding = new Thickness(pad), BorderBrush = B(edge), BorderThickness = new Thickness(edge == Clear ? 0 : 1) };
 static T2 Gap<T2>(T2 e, double l = 0, double t = 0, double r = 0, double b = 0) where T2 : FrameworkElement { e.Margin = new Thickness(l, t, r, b); return e; }
 static StackPanel Stack(params UIElement[] items) { var p = new StackPanel(); foreach (var i in items) if (i != null) p.Children.Add(i); return p; }
 static StackPanel Row(params UIElement[] items) { var p = Stack(items); p.Orientation = Orientation.Horizontal; return p; }
 static Button Btn(string label, Action fn, string style = "normal") {
  var fg = style == "gold" ? "#FFF8F0" : style == "danger" ? Red : White;
  var b = new Button { Content = T(label, 14, fg, true), Margin = new Thickness(0, 0, 8, 0) };
  if (style == "gold") { b.Background = new LinearGradientBrush((Color)ColorConverter.ConvertFromString(PomLight), (Color)ColorConverter.ConvertFromString(Pom), 90); b.BorderBrush = B("#FFB3BF"); }
  if (style == "danger") { b.Background = B("#3A1E2B"); b.BorderBrush = B("#9A4258"); }
  if (style == "small") { b.Padding = new Thickness(10, 5, 10, 5); ((TextBlock)b.Content).FontSize = 12.5; }
  b.Click += (s, e) => fn();
  return b;
 }

 readonly Options opts;
 readonly Bridge bridge = new Bridge();
 string home;
 J status;
 readonly Dictionary<string, string> speakerColor = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
 string player = "";
 int chatCount, logCount;
 bool closing, wantRestart, ready, externalBridge;

 // controls that change
 Button startBtn;
 TextBlock title, subtitle, footer, runState;
 Border runDot;
 StackPanel checks, chatList, emptyHint;
 ScrollViewer chatScroll;
 TextBox logBox;
 CheckBox autoStart, startOnPlay, showSystem;
 readonly Dictionary<string, Button> modeButtons = new Dictionary<string, Button>();
 DispatcherTimer clock;
 // the checklist panel can fold away so the conversation gets the whole window
 ColumnDefinition leftCol, gapCol;
 Border leftBox;
 Button panelBtn;
 bool panelHidden;
 // the Squad Chatter theme: music/mog-tent-by-the-campfire.mp3 ("Mog Tent by the Campfire", by 35Mill_), looped
 const string SongFile = "mog-tent-by-the-campfire.mp3", SongTitle = "Mog Tent by the Campfire";
 MediaPlayer song;
 Button playBtn;
 Slider volume;
 StackPanel musicBar;
 bool musicOn = true, loadingSettings, quietPlay;
 double musicVolume = 0.25;

 public MainWindow(Options o, EventWaitHandle play) {
  opts = o;
  Title = "Squad Chatter";
  Width = 1120; Height = 780; MinWidth = 860; MinHeight = 560;
  Background = B(Ink);
  WindowStartupLocation = WindowStartupLocation.CenterScreen;
  try {
   using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream("squadchatter.png")) {
    if (s != null) { var img = new BitmapImage(); img.BeginInit(); img.StreamSource = s; img.CacheOption = BitmapCacheOption.OnLoad; img.EndInit(); img.Freeze(); Icon = img; }
   }
  } catch { }
  Content = Build();
  try {
   var face = Moogle(64, false);
   face.Measure(new Size(64, 74)); face.Arrange(new Rect(0, 0, 64, 74)); face.UpdateLayout();
   var bmp = new RenderTargetBitmap(64, 74, 96, 96, PixelFormats.Pbgra32);
   bmp.Render(face); bmp.Freeze();
   Icon = bmp;
  } catch { }
  bridge.Line += l => Dispatcher.BeginInvoke(new Action(() => OnLine(l)));
  bridge.Exited += code => Dispatcher.BeginInvoke(new Action(() => OnExited(code)));
  clock = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
  clock.Tick += (s, e) => {
   UpdateRunState();
   if (ready && play.WaitOne(0) && !closing && !handingOff && startBtn.IsEnabled) StartBridge();
  };
  clock.Start();
  Loaded += async (s, e) => await Startup();
  Closing += OnClosing;
 }

 // ---------------------------------------------------------------- layout
 UIElement Build() {
  var root = new Grid();
  root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
  root.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
  root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

  // header
  title = T("Squad Chatter", 26, White, true);
  title.FontFamily = new FontFamily("Georgia");
  subtitle = T("Looking for the add-on...", 13, Muted);
  subtitle.TextWrapping = TextWrapping.NoWrap;
  subtitle.TextTrimming = TextTrimming.CharacterEllipsis;
  runDot = new Border { Width = 10, Height = 10, CornerRadius = new CornerRadius(5), Background = B(Dim), Margin = new Thickness(0, 0, 8, 0), VerticalAlignment = VerticalAlignment.Center };
  runState = T("Bridge stopped", 14, Muted, true);
  startBtn = Btn("Start the bridge", async () => await Toggle(), "gold");
  startBtn.IsEnabled = false;
  startBtn.Margin = new Thickness(18, 0, 0, 0);
  var kupo = T("kupo!", 15, Blush);
  kupo.FontStyle = FontStyles.Italic;
  kupo.VerticalAlignment = VerticalAlignment.Bottom;
  kupo.Margin = new Thickness(10, 0, 0, 4);
  var headerText = Stack(Row(title, kupo), Gap(subtitle, 0, 2));
  headerText.VerticalAlignment = VerticalAlignment.Center;
  var headerLeft = new DockPanel { LastChildFill = true };
  var mascot = Gap(Moogle(62), 0, 0, 16, 0);
  DockPanel.SetDock(mascot, Dock.Left);
  headerLeft.Children.Add(mascot);
  headerLeft.Children.Add(headerText);
  var headerRight = Row(runDot, runState, startBtn);
  headerRight.VerticalAlignment = VerticalAlignment.Center;
  headerRight.HorizontalAlignment = HorizontalAlignment.Right;
  headerRight.Margin = new Thickness(18, 0, 0, 0);
  var header = new Grid { Margin = new Thickness(24, 18, 24, 14) };
  header.ColumnDefinitions.Add(new ColumnDefinition());
  header.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
  header.Children.Add(headerLeft);
  Grid.SetColumn(headerRight, 1); header.Children.Add(headerRight);
  root.Children.Add(header);

  // body: checklist on the left, the conversation on the right
  var body = new Grid { Margin = new Thickness(24, 0, 24, 0) };
  leftCol = new ColumnDefinition { Width = new GridLength(330) };
  gapCol = new ColumnDefinition { Width = new GridLength(18) };
  body.ColumnDefinitions.Add(leftCol);
  body.ColumnDefinitions.Add(gapCol);
  body.ColumnDefinitions.Add(new ColumnDefinition());
  Grid.SetRow(body, 1); root.Children.Add(body);

  checks = Stack();
  startOnPlay = new CheckBox { Content = T("Open app and start bridge on PLAY", 13, White), IsChecked = true, Margin = new Thickness(0, 10, 0, 0) };
  startOnPlay.Checked += (s, e) => SaveSettings();
  startOnPlay.Unchecked += (s, e) => SaveSettings();
  autoStart = new CheckBox { Content = T("Start bridge when opened manually", 13, White), Margin = new Thickness(0, 10, 0, 0) };
  autoStart.Checked += (s, e) => SaveSettings();
  autoStart.Unchecked += (s, e) => SaveSettings();
  var modeRow = Row();
  foreach (var m in new[] { ("mixed", "Mixed"), ("ai", "AI"), ("script", "Written") }) {
   var key = m.Item1;
   var b = Btn(m.Item2, () => SetMode(key), "small");
   b.ToolTip = key == "mixed" ? "AI lines plus written scenes (recommended)" : key == "ai" ? "Only AI lines" : "Only written scenes and lines: no Ollama needed";
   modeButtons[key] = b;
   modeRow.Children.Add(b);
  }
  var tools = Row(Btn("Open folder", OpenFolder, "small"), Btn("Check again", async () => await Refresh(), "small"));
  var checkScroll = new ScrollViewer { Content = checks, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Padding = new Thickness(0, 0, 4, 0) };
  var settings = Stack(T("HOW YOUR SQUAD TALKS", 12, Dim, true), Gap(modeRow, 0, 8), startOnPlay, autoStart, Gap(tools, 0, 12));
  var left = new Grid();
  left.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
  left.RowDefinitions.Add(new RowDefinition());
  left.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
  left.Children.Add(T("READY TO TALK, KUPO", 12, Dim, true));
  Grid.SetRow(checkScroll, 1); checkScroll.Margin = new Thickness(0, 8, 0, 0); left.Children.Add(checkScroll);
  var settingsBox = Gap(new Border { Child = settings, BorderBrush = B(Edge), BorderThickness = new Thickness(0, 1, 0, 0), Padding = new Thickness(0, 14, 0, 0) }, 0, 8);
  Grid.SetRow(settingsBox, 2); left.Children.Add(settingsBox);
  leftBox = Box(left, Panel, 18);
  body.Children.Add(leftBox);

  // conversation + log tabs
  chatList = Stack();
  emptyHint = Stack(T("Nothing said yet, kupo.", 16, Muted, true),
                    Gap(T("Start the bridge, then play: what your squad, guests and linkshell say shows up here.", 13, Dim), 0, 4));
  emptyHint.Margin = new Thickness(6, 10, 0, 0);
  chatList.Children.Add(emptyHint);
  chatScroll = new ScrollViewer { Content = chatList, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Padding = new Thickness(4, 4, 10, 4) };
  logBox = new TextBox { IsReadOnly = true, FontFamily = new FontFamily("Consolas"), FontSize = 12.5, TextWrapping = TextWrapping.Wrap,
                         VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Background = B("#150F1B"), BorderThickness = new Thickness(0),
                         Foreground = B("#E9DCE6"), VerticalContentAlignment = VerticalAlignment.Top, Padding = new Thickness(10) };
  showSystem = new CheckBox { Content = T("Show narration and system lines", 13, Muted), IsChecked = true, Margin = new Thickness(0) };
  var tabs = new TabControl { Background = B(Clear), BorderThickness = new Thickness(0) };
  tabs.Items.Add(new TabItem { Header = "Conversation", Content = Box(chatScroll, Panel, 12) });
  tabs.Items.Add(new TabItem { Header = "Bridge log", Content = Box(logBox, "#150F1B", 4) });
  tabs.Items.Add(new TabItem { Header = "Updates", Content = BuildUpdates() });
  var right = new Grid();
  right.RowDefinitions.Add(new RowDefinition());
  right.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
  right.Children.Add(tabs);
  panelBtn = Btn("\u25C2  Hide checklist", TogglePanel, "small");
  panelBtn.HorizontalAlignment = HorizontalAlignment.Right;
  panelBtn.VerticalAlignment = VerticalAlignment.Top;
  panelBtn.Margin = new Thickness(0, 2, 0, 0);
  panelBtn.ToolTip = "Fold the checklist away so the conversation fills the window";
  right.Children.Add(panelBtn);
  var guestBtn = Btn("Add target as guest", AddTargetAsGuest, "small");
  guestBtn.ToolTip = "Add your current in-game target (NPC or bot) as a guest (same as /sc guest add)";
  var under = Row(showSystem, Gap(guestBtn, 14), Gap(Btn("Clear", ClearChat, "small"), 6));
  under.Margin = new Thickness(2, 8, 0, 0);
  Grid.SetRow(under, 1); right.Children.Add(under);
  Grid.SetColumn(right, 2); body.Children.Add(right);

  footer = T("", 12.5, Dim);
  footer.TextWrapping = TextWrapping.NoWrap;
  footer.TextTrimming = TextTrimming.CharacterEllipsis;
  var footGrid = new Grid();
  footGrid.ColumnDefinitions.Add(new ColumnDefinition());
  footGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
  footGrid.Children.Add(footer);
  musicBar = BuildMusicBar();
  Grid.SetColumn(musicBar, 1); footGrid.Children.Add(musicBar);
  var foot = new Border { Child = footGrid, Padding = new Thickness(24, 6, 24, 10) };
  Grid.SetRow(foot, 2); root.Children.Add(foot);
  return root;
 }

 Border Check(string state, string head, string detail, Button action = null) {
  string color = state == "ok" ? Green : state == "warn" ? Gold : state == "bad" ? Red : Dim;
  string mark = state == "ok" ? "\u2713" : state == "warn" ? "!" : state == "bad" ? "\u2715" : "\u2022";
  var badge = new Border { Width = 24, Height = 24, CornerRadius = new CornerRadius(12), Background = B("#33263F"), BorderBrush = B(color), BorderThickness = new Thickness(1.2),
                           Child = new TextBlock { Text = mark, Foreground = B(color), FontSize = 13, FontWeight = FontWeights.Bold, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center },
                           VerticalAlignment = VerticalAlignment.Top, Margin = new Thickness(0, 1, 12, 0) };
  var text = Stack(T(head, 14, White, true), detail == null ? null : Gap(T(detail, 12.5, Muted), 0, 2), action == null ? null : Gap(action, 0, 8));
  var g = new Grid();
  g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
  g.ColumnDefinitions.Add(new ColumnDefinition());
  g.Children.Add(badge);
  Grid.SetColumn(text, 1); g.Children.Add(text);
  var card = Gap(Box(g, PanelHi, 10, 10), 0, 0, 0, 6);
  card.Tag = state;
  return card;
 }

 // ---------------------------------------------------------------- the moogle
 System.Windows.Media.Animation.DoubleAnimation bob;
 System.Windows.Media.RotateTransform sway;

 FrameworkElement Moogle(double size, bool animate = true) {
  var c = new Canvas { Width = 64, Height = 74 };
  Func<string, string, System.Windows.Shapes.Path> shape = (data, fill) => new System.Windows.Shapes.Path { Data = Geometry.Parse(data), Fill = B(fill) };
  Func<double, double, double, double, string, System.Windows.Shapes.Ellipse> oval = (x, y, w, h, fill) => {
   var e = new System.Windows.Shapes.Ellipse { Width = w, Height = h, Fill = B(fill) };
   Canvas.SetLeft(e, x); Canvas.SetTop(e, y); return e;
  };
  // wings, then body and head
  c.Children.Add(shape("M15,50 C3,44 0,31 5,25 C9,35 14,40 21,43 Z", Wing));
  c.Children.Add(shape("M49,50 C61,44 64,31 59,25 C55,35 50,40 43,43 Z", Wing));
  c.Children.Add(oval(18, 52, 28, 20, FurShade));
  c.Children.Add(oval(20, 53, 24, 17, Fur));
  c.Children.Add(shape("M14,36 L9,19 L23,28 Z", FurShade));
  c.Children.Add(shape("M50,36 L55,19 L41,28 Z", FurShade));
  c.Children.Add(shape("M15,32 L12,23 L20,28 Z", Blush));
  c.Children.Add(shape("M49,32 L52,23 L44,28 Z", Blush));
  c.Children.Add(oval(9, 24, 46, 36, Fur));
  // closed, happy eyes; blush; the little red nose
  foreach (var eye in new[] { "M20,41 Q24,45 28,41", "M36,41 Q40,45 44,41" })
   c.Children.Add(new System.Windows.Shapes.Path { Data = Geometry.Parse(eye), Stroke = B(Plum), StrokeThickness = 2.2, StrokeStartLineCap = PenLineCap.Round, StrokeEndLineCap = PenLineCap.Round });
  var cheekL = oval(15, 45, 8, 4, Blush); cheekL.Opacity = .7; c.Children.Add(cheekL);
  var cheekR = oval(41, 45, 8, 4, Blush); cheekR.Opacity = .7; c.Children.Add(cheekR);
  c.Children.Add(oval(28.5, 45, 7, 5.5, Pom));
  // antenna and pom-pom, swaying from where it meets the head
  var antenna = new Canvas { Width = 64, Height = 74 };
  antenna.Children.Add(new System.Windows.Shapes.Line { X1 = 32, Y1 = 25, X2 = 32, Y2 = 10, Stroke = B(Plum), StrokeThickness = 2, StrokeEndLineCap = PenLineCap.Round });
  var pom = oval(25, 0, 14, 14, Pom);
  pom.Fill = new RadialGradientBrush((Color)ColorConverter.ConvertFromString(PomLight), (Color)ColorConverter.ConvertFromString(Pom)) { GradientOrigin = new Point(.35, .3) };
  antenna.Children.Add(pom);
  var shine = oval(28.5, 3, 4, 3, "#FFFFFF"); shine.Opacity = .7; antenna.Children.Add(shine);
  c.Children.Add(antenna);
  if (!animate) return new Viewbox { Child = c, Width = size, Height = size * 74 / 64 };
  sway = new RotateTransform(0, 32, 25);
  antenna.RenderTransform = sway;
  bob = new System.Windows.Media.Animation.DoubleAnimation(-9, 9, TimeSpan.FromSeconds(1.7)) {
   AutoReverse = true, RepeatBehavior = System.Windows.Media.Animation.RepeatBehavior.Forever,
   EasingFunction = new System.Windows.Media.Animation.SineEase { EasingMode = System.Windows.Media.Animation.EasingMode.EaseInOut } };
  sway.BeginAnimation(RotateTransform.AngleProperty, bob);
  return new Viewbox { Child = c, Width = size, Height = size * 74 / 64, VerticalAlignment = VerticalAlignment.Center };
 }

 // The pom-pom bobs lazily while the bridge is stopped and perks up while it listens.
 void PomTempo(bool running) {
  if (sway == null) return;
  var speed = TimeSpan.FromSeconds(running ? 0.55 : 1.7);
  if (bob != null && bob.Duration.TimeSpan == speed) return;
  bob = new System.Windows.Media.Animation.DoubleAnimation(running ? -14 : -9, running ? 14 : 9, speed) {
   AutoReverse = true, RepeatBehavior = System.Windows.Media.Animation.RepeatBehavior.Forever,
   EasingFunction = new System.Windows.Media.Animation.SineEase { EasingMode = System.Windows.Media.Animation.EasingMode.EaseInOut } };
  sway.BeginAnimation(RotateTransform.AngleProperty, bob);
 }

 // ---------------------------------------------------------------- start up and status
 async Task Startup() {
  ready = false;
  home = opts.FindAddon();
  if (home == null) {
   subtitle.Text = "The Squad Chatter add-on was not found.";
   checks.Children.Clear();
   checks.Children.Add(Check("bad", "Add-on not found",
    "Install Squad Chatter from the launcher's Mods page (Add from GitHub: 35MillInteractive/squad-chatter), or run its installer.",
    Btn("Pick the add-on folder...", PickFolder, "small")));
   return;
  }
  bridge.Home = home;
  LoadSettings();
  ApplyPanel();
  StartMusic();
  await Refresh();
  ready = true;
  if ((opts.Play || autoStart.IsChecked == true) && !closing && startBtn.IsEnabled) StartBridge();
 }

 void PickFolder() {
  using (var d = new System.Windows.Forms.FolderBrowserDialog { Description = "Pick Ashita\\addons\\squadchatter" }) {
   if (d.ShowDialog() == System.Windows.Forms.DialogResult.OK) { opts.Addon = d.SelectedPath; var _ = Startup(); }
  }
 }

 static object Get(J j, params string[] path) {
  object cur = j;
  foreach (var k in path) {
   var d = cur as J;
   if (d == null || !d.TryGetValue(k, out cur)) return null;
  }
  return cur;
 }
 static string S(J j, params string[] path) => Get(j, path) as string;
 static bool Bo(J j, params string[] path) => Get(j, path) is bool && (bool)Get(j, path);

 async Task Refresh() {
  if (home == null) return;
  checks.Children.Clear();
  checks.Children.Add(Check("wait", "Checking...", "Python, Ollama, the model and your Forever settings."));
  if (bridge.Python == null) bridge.Python = await Task.Run(() => Bridge.FindPython());
  checks.Children.Clear();
  if (bridge.Python == null) {
   subtitle.Text = home;
   checks.Children.Add(Check("bad", "Python 3.8+ not found",
    "The bridge is a Python program. Install Python from python.org (tick \"Add python.exe to PATH\"), then press Check again.",
    Btn("Get Python", () => OpenUrl("https://www.python.org/downloads/"), "small")));
   startBtn.IsEnabled = false;
   return;
  }
  try { status = await Task.Run(() => Bridge.Status(bridge.Python, home)); }
  catch (Exception e) {
   checks.Children.Add(Check("bad", "The status check failed", e.Message));
   status = null;
  }
  ShowStatus();
 }

 void ShowStatus() {
  checks.Children.Clear();
  if (status == null) { startBtn.IsEnabled = bridge.Python != null; return; }
  var version = S(status, "version") ?? "?";
  subtitle.Text = "Version " + version + "   \u00B7   " + home;
  subtitle.ToolTip = home;
  var mode = S(status, "mode") ?? "mixed";
  foreach (var kv in modeButtons) {
   bool on = kv.Key == mode;
   kv.Value.Background = on ? B("#4A2840") : B("#2E2239");
   kv.Value.BorderBrush = on ? B(Red) : B("#574463");
  }

  // add-on turned on in the game
  var on2 = Get(status, "addon_turned_on");
  if (on2 is bool && (bool)on2) checks.Children.Add(Check("ok", "Add-on turned on", "The game loads squadchatter when it starts."));
  else if (on2 is bool) checks.Children.Add(Check("warn", "Add-on not turned on",
   "In the XI: Forever Offline launcher, open the Addons page and switch on squadchatter (or type /addon load squadchatter in the game)."));
  else checks.Children.Add(Check("warn", "Forever folder not found", "Squad Chatter could not find the folder with server and Ashita above " + home + "."));

  checks.Children.Add(Check("ok", "Python " + (S(status, "python") ?? ""), S(status, "python_exe")));

  // Ollama and the model
  bool needAi = mode != "script";
  var model = S(status, "ollama", "model") ?? "llama3.2:3b";
  if (Bo(status, "ollama", "reachable")) {
   checks.Children.Add(Check("ok", "Ollama is running", S(status, "ollama", "url")));
   if (Bo(status, "ollama", "model_ready")) checks.Children.Add(Check("ok", "Model " + model + " ready", "Your squad's AI voice."));
   else checks.Children.Add(Check(needAi ? "warn" : "wait", "Model " + model + " not downloaded",
    "About 2 GB, once. Written scenes work without it.", Btn("Download " + model, () => PullModel(model), "small")));
  } else {
   checks.Children.Add(Check(needAi ? "warn" : "wait", "Ollama is not running",
    needAi ? "AI lines start once Ollama runs. Written scenes and the linkshell work without it." : "Not needed for written scenes.",
    Btn("Get Ollama", () => OpenUrl("https://ollama.com/download"), "small")));
  }

  // who speaks for the squad in party chat
  var owner = S(status, "party_chat", "owner");
  var why = S(status, "party_chat", "why") ?? "";
  if (owner == "squadchatter") checks.Children.Add(Check("ok", "Full Squad Chatter", "Your mates speak through Squad Chatter in party chat (" + why + ")."));
  else if (owner == "forever") checks.Children.Add(Check("warn", "Extras only",
   "Forever's own squad chat is on (" + why + "), so Squad Chatter adds guests, scenes and the linkshell but not party lines. " +
   "For Full Squad Chatter: pick Living world in the launcher and turn off RULES > AI CHAT \"Squad mates talk\"."));

  // content packs (Altonis ships its own)
  var packs = Get(status, "packs") as System.Collections.ArrayList;
  if (packs != null) foreach (var p in packs.OfType<J>()) {
   bool active = p.ContainsKey("active") && p["active"] is bool && (bool)p["active"];
   var name = (p.ContainsKey("name") ? p["name"] as string : null) ?? "Pack";
   var ver = p.ContainsKey("version") ? p["version"] as string : null;
   checks.Children.Add(Check(active ? "ok" : "wait", name + (string.IsNullOrEmpty(ver) ? "" : " " + ver) + (active ? ": on" : ": off"),
    p.ContainsKey("reason") ? p["reason"] as string : null));
  }
  startBtn.IsEnabled = true;
  UpdatePanelButton();
 }

 // ---------------------------------------------------------------- the checklist panel
 void TogglePanel() {
  panelHidden = !panelHidden;
  ApplyPanel();
  SaveSettings();
 }

 void ApplyPanel() {
  leftBox.Visibility = panelHidden ? Visibility.Collapsed : Visibility.Visible;
  leftCol.Width = panelHidden ? new GridLength(0) : new GridLength(330);
  gapCol.Width = panelHidden ? new GridLength(0) : new GridLength(18);
  UpdatePanelButton();
 }

 void UpdatePanelButton() {
  if (panelBtn == null) return;
  int needs = checks.Children.OfType<FrameworkElement>().Count(c => (c.Tag as string) == "warn" || (c.Tag as string) == "bad");
  var label = panelHidden ? "Show checklist  \u25B8" + (needs > 0 ? "   (" + needs + " need" + (needs == 1 ? "s" : "") + " you)" : "") : "\u25C2  Hide checklist";
  var tb = panelBtn.Content as TextBlock;
  if (tb != null) { tb.Text = label; tb.Foreground = B(panelHidden && needs > 0 ? Gold : White); }
 }

 // ---------------------------------------------------------------- music
 StackPanel BuildMusicBar() {
  var note = T("\u266A", 16, Blush, true);
  note.Margin = new Thickness(0, 0, 8, 0);
  var name = T(SongTitle, 12.5, Muted);
  name.TextWrapping = TextWrapping.NoWrap;
  playBtn = Btn("Pause", ToggleMusic, "small");
  playBtn.Margin = new Thickness(12, 0, 10, 0);
  volume = new Slider { Minimum = 0, Maximum = 1, Width = 110, Value = musicVolume, VerticalAlignment = VerticalAlignment.Center, ToolTip = "Volume" };
  volume.ValueChanged += (s, e) => {
   musicVolume = volume.Value;
   if (song != null) song.Volume = musicVolume;
   if (!loadingSettings) SaveSettings();
  };
  var bar = Row(note, name, playBtn, volume);
  bar.VerticalAlignment = VerticalAlignment.Center;
  bar.Visibility = Visibility.Collapsed;          // shown once the song is found
  return bar;
 }

 void StartMusic() {
  var file = home == null ? null : Path.Combine(home, "music", SongFile);
  if (file == null || !File.Exists(file)) { musicBar.Visibility = Visibility.Collapsed; return; }
  if (song == null) {
   song = new MediaPlayer();
   song.MediaEnded += (s, e) => { song.Position = TimeSpan.Zero; song.Play(); };
   song.MediaFailed += (s, e) => { musicOn = false; SetPlayLabel(); playBtn.IsEnabled = false; playBtn.ToolTip = "The song could not be played on this PC."; };
   song.Open(new Uri(file));
  }
  song.Volume = musicVolume;
  musicBar.Visibility = Visibility.Visible;
  quietPlay = opts.Play;
  if (musicOn && !quietPlay) song.Play();
  SetPlayLabel();
 }

 void ToggleMusic() {
  if (song == null) return;
  musicOn = quietPlay || !musicOn;
  quietPlay = false;
  if (musicOn) song.Play(); else song.Pause();
  SetPlayLabel();
  SaveSettings();
 }

 void SetPlayLabel() {
  var tb = playBtn.Content as TextBlock;
  if (tb != null) tb.Text = musicOn && !quietPlay ? "Pause" : "Play";
 }

 // ---------------------------------------------------------------- the bridge
 async Task Toggle() {
  if (bridge.Running) {
   startBtn.IsEnabled = false;
   runState.Text = "Stopping...";
   await bridge.Stop();
   runState.Text = "Bridge stopped";
   startBtn.IsEnabled = true;
   UpdateRunState();
   return;
  }
  StartBridge();
 }

 void StartBridge() {
  if (bridge.Running || bridge.Python == null || home == null) return;
  if (Bridge.ExternalRunning(home)) {
   externalBridge = true;
   AddLog("A separate bridge is already running for this add-on. Leaving it in control.");
   return;
  }
  externalBridge = false;
  AddLog("--- starting the bridge (" + DateTime.Now.ToString("HH:mm:ss") + ") ---");
  try { bridge.Run(); }
  catch (Exception e) { AddLog("!! The bridge could not start: " + e.Message); return; }
  UpdateRunState();
 }

 void OnExited(int code) {
  AddLog("--- the bridge stopped" + (code != 0 ? " (exit code " + code + ")" : "") + " ---");
  if (code != 0 && !closing) AddChat("sys", "", "The bridge stopped unexpectedly (exit code " + code + "). The Bridge log tab says why.");
  else if (!closing && !wantRestart) AddChat("sys", "", "The bridge stopped. Your squad's memory and story were saved.");
  UpdateRunState();
  if (wantRestart && !closing) { wantRestart = false; var _ = Toggle(); }
 }

 void UpdateRunState() {
  bool on = bridge.Running;
  if (!on && externalBridge) {
   externalBridge = Bridge.ExternalRunning(home);
   if (externalBridge) {
    runState.Text = "Bridge running separately";
    runState.Foreground = B(Green);
    runDot.Background = B(Green);
    startBtn.IsEnabled = false;
    return;
   }
   startBtn.IsEnabled = bridge.Python != null;
  }
  runDot.Background = B(on ? Green : Dim);
  PomTempo(on);
  if (on) {
   var t = DateTime.Now - bridge.Started;
   runState.Text = "Listening, kupo  " + ((int)t.TotalHours > 0 ? ((int)t.TotalHours) + ":" : "") + t.ToString(@"mm\:ss");
   runState.Foreground = B(Green);
   SetButton(startBtn, "Stop the bridge", "danger");
  } else {
   if (runState.Text != "Stopping...") runState.Text = "Bridge stopped";
   runState.Foreground = B(Muted);
   SetButton(startBtn, "Start the bridge", "gold");
  }
  footer.Text = (on ? "Listening to the game.   " : "") + chatCount + " line" + (chatCount == 1 ? "" : "s") + " in the conversation, " + logCount + " in the log.";
 }

 static void SetButton(Button b, string label, string style) {
  var fg = style == "gold" ? "#FFF8F0" : style == "danger" ? Red : White;
  var tb = b.Content as TextBlock;
  if (tb != null && tb.Text == label) return;
  b.Content = T(label, 14, fg, true);
  if (style == "gold") { b.Background = new LinearGradientBrush((Color)ColorConverter.ConvertFromString(PomLight), (Color)ColorConverter.ConvertFromString(Pom), 90); b.BorderBrush = B("#FFB3BF"); }
  else { b.Background = B("#3A1E2B"); b.BorderBrush = B("#9A4258"); }
 }

 // ---------------------------------------------------------------- what the bridge says
 static readonly Regex Stamp = new Regex(@"^\[(\d\d:\d\d:\d\d)\]\s(.*)$");
 static readonly Regex Out = new Regex(@"^->\s(party|say|emote|narr|sys|ls\d+)\s(?:([^:]{1,40}):\s)?(.*)$");
 static readonly Regex Heard = new Regex(@"^<-\s([^:]{1,40}):\s(.*)$");
 static readonly Regex Banner = new Regex(@"^SquadChatter bridge \S+ \| mode=");

 void OnLine(string raw) {
  AddLog(raw);
  var m = Stamp.Match(raw);
  var msg = m.Success ? m.Groups[2].Value : raw;
  var o = Out.Match(msg);
  if (o.Success) { AddChat(o.Groups[1].Value, o.Groups[2].Value, o.Groups[3].Value); return; }
  var h = Heard.Match(msg);
  if (h.Success) { player = h.Groups[1].Value; AddChat("you", h.Groups[1].Value, h.Groups[2].Value); return; }
  if (msg.StartsWith("Ready.")) AddChat("sys", "", "The bridge is ready. Play as usual: your squad is listening, kupo!");
  else if (msg.StartsWith("(Ollama not reachable")) AddChat("sys", "", "Ollama isn't reachable, so only written scenes and lines play until it runs.");
 }

 void AddLog(string line) {
  logCount++;
  logBox.AppendText(line + Environment.NewLine);
  if (logBox.LineCount > 4000) logBox.Text = string.Join(Environment.NewLine, logBox.Text.Split('\n').Skip(1000).Select(l => l.TrimEnd('\r')));
  logBox.ScrollToEnd();
 }

 string ColorFor(string speaker) {
  string c;
  if (speakerColor.TryGetValue(speaker, out c)) return c;
  c = SpeakerColors[speakerColor.Count % SpeakerColors.Length];
  speakerColor[speaker] = c;
  return c;
 }

 void AddChat(string kind, string speaker, string text) {
  bool system = kind == "narr" || kind == "sys";
  if (system && showSystem.IsChecked != true) return;
  if (emptyHint.Parent != null) chatList.Children.Remove(emptyHint);
  chatCount++;
  string label, labelColor;
  switch (kind) {
   case "party": label = "Party"; labelColor = Aqua; break;
   case "say": label = "Say"; labelColor = White; break;
   case "emote": label = "Emote"; labelColor = Violet; break;
   case "narr": label = "Story"; labelColor = Gold; break;
   case "sys": label = "Squad Chatter"; labelColor = Dim; break;
   case "you": label = "You"; labelColor = Green; break;
   default: label = kind.StartsWith("ls") ? "Linkshell" : kind; labelColor = Green; break;
  }
  var time = T(DateTime.Now.ToString("HH:mm"), 11.5, Dim);
  time.Width = 42;
  var pill = new Border { Background = B("#33263F"), BorderBrush = B(labelColor), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(9),
                          Padding = new Thickness(8, 1, 8, 2), Margin = new Thickness(0, 0, 10, 0), VerticalAlignment = VerticalAlignment.Top,
                          Child = T(label, 11.5, labelColor, true) };
  var words = new TextBlock { TextWrapping = TextWrapping.Wrap, FontSize = 14.5, Foreground = B(system ? Muted : White), FontFamily = new FontFamily("Segoe UI") };
  if (!string.IsNullOrEmpty(speaker) && kind != "sys") {
   words.Inlines.Add(new System.Windows.Documents.Run(speaker) { Foreground = B(kind == "you" ? Green : ColorFor(speaker)), FontWeight = FontWeights.SemiBold });
   words.Inlines.Add(new System.Windows.Documents.Run(kind == "emote" ? " " : ":  "));
  }
  words.Inlines.Add(new System.Windows.Documents.Run(text) { FontStyle = system || kind == "emote" ? FontStyles.Italic : FontStyles.Normal });
  var g = new Grid { Margin = new Thickness(0, 0, 0, 2) };
  g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
  g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
  g.ColumnDefinitions.Add(new ColumnDefinition());
  time.VerticalAlignment = VerticalAlignment.Top; time.Margin = new Thickness(0, 3, 0, 0);
  g.Children.Add(time);
  Grid.SetColumn(pill, 1); g.Children.Add(pill);
  Grid.SetColumn(words, 2); g.Children.Add(words);
  var card = new Border { Child = g, Padding = new Thickness(10, 8, 10, 8), CornerRadius = new CornerRadius(9),
                          Background = B(kind == "you" ? "#33212E" : system ? Clear : "#2B2036"), Margin = new Thickness(0, 0, 0, 6) };
  chatList.Children.Add(card);
  if (chatList.Children.Count > 600) chatList.Children.RemoveAt(0);
  chatScroll.ScrollToEnd();
 }

 void AddTargetAsGuest() {
  if (home == null) return;
  try {
   var bdir = Path.Combine(home, "bridge");
   Directory.CreateDirectory(bdir);
   File.AppendAllText(Path.Combine(bdir, "outbox.jsonl"), "{\"t\":\"cmd\",\"line\":\"guest add_target\"}\n", Encoding.UTF8);
   footer.Text = bridge.Running ? "Asked the game to add your current target as a guest." : "Start the bridge first, then click Add target as guest.";
  } catch (Exception ex) {
   footer.Text = "Could not send guest command: " + ex.Message;
  }
 }

 void ClearChat() {
  chatList.Children.Clear();
  chatList.Children.Add(emptyHint);
  chatCount = 0;
  logBox.Clear();
  logCount = 0;
  UpdateRunState();
 }

 // ---------------------------------------------------------------- settings and actions
 string SettingsPath => home == null ? null : Path.Combine(home, "app_settings.json");

 void LoadSettings() {
  try {
   if (SettingsPath != null && File.Exists(SettingsPath)) {
    var j = new JavaScriptSerializer().Deserialize<J>(File.ReadAllText(SettingsPath));
    Func<string, bool, bool> flag = (k, d) => j != null && j.ContainsKey(k) && j[k] is bool ? (bool)j[k] : d;
    loadingSettings = true;
    startOnPlay.IsChecked = flag("start_on_play", true);
    autoStart.IsChecked = flag("auto_start", false);
    panelHidden = flag("panel_hidden", false);
    musicOn = flag("music_on", true);
    if (j != null && j.ContainsKey("music_volume")) { try { musicVolume = Math.Max(0, Math.Min(1, Convert.ToDouble(j["music_volume"]))); } catch { } }
    volume.Value = musicVolume;
   }
  } catch { }
  loadingSettings = false;
 }

 void SaveSettings() {
  if (SettingsPath == null || loadingSettings) return;
  var j = new J { { "start_on_play", startOnPlay.IsChecked == true }, { "auto_start", autoStart.IsChecked == true }, { "panel_hidden", panelHidden },
                  { "music_on", musicOn }, { "music_volume", Math.Round(musicVolume, 2) } };
  try { File.WriteAllText(SettingsPath, new JavaScriptSerializer().Serialize(j)); } catch { }
 }

 // Changes only "mode" in config.json, keeping the rest of the file as it is.
 async void SetMode(string mode) {
  if (home == null) return;
  var path = Path.Combine(home, "config.json");
  try {
   var text = File.ReadAllText(path);
   var re = new Regex("(\"mode\"\\s*:\\s*\")([a-z]*)(\")");
   if (!re.IsMatch(text)) { MessageBox.Show(this, "config.json has no \"mode\" setting to change.", "Squad Chatter"); return; }
   var updated = re.Replace(text, "${1}" + mode + "${3}", 1);
   if (updated != text) File.WriteAllText(path, updated, new UTF8Encoding(false));
  } catch (Exception e) { MessageBox.Show(this, "config.json could not be changed: " + e.Message, "Squad Chatter"); return; }
  if (status != null) status["mode"] = mode;
  ShowStatus();
  if (bridge.Running) {
   AddChat("sys", "", "Restarting the bridge so the new setting takes effect...");
   wantRestart = true;
   await bridge.Stop();
  }
 }

 void PullModel(string model) {
  AddLog("--- ollama pull " + model + " ---");
  AddChat("sys", "", "Downloading " + model + ". This takes a few minutes; progress is in the Bridge log.");
  Task.Run(() => {
   try {
    var psi = new ProcessStartInfo("ollama", "pull " + model) { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true };
    using (var p = Process.Start(psi)) {
     string last = null;
     var lastShown = DateTime.MinValue;
     Action<string> show = s => {
      if (string.IsNullOrWhiteSpace(s)) return;
      var clean = Regex.Replace(s, @"\x1B\[[0-9;?]*[A-Za-z]", "").Trim();
      if (clean.Length == 0 || clean == last) return;
      last = clean;
      if ((DateTime.Now - lastShown).TotalSeconds < 2 && !clean.Contains("success")) return;
      lastShown = DateTime.Now;
      Dispatcher.BeginInvoke(new Action(() => AddLog("ollama: " + clean)));
     };
     p.OutputDataReceived += (s, e) => show(e.Data);
     p.ErrorDataReceived += (s, e) => { if (e.Data != null) foreach (var piece in e.Data.Split('\r')) show(piece); };
     p.BeginOutputReadLine(); p.BeginErrorReadLine();
     p.WaitForExit();
     Dispatcher.BeginInvoke(new Action(async () => {
      AddChat("sys", "", p.ExitCode == 0 ? model + " is ready." : "The download did not finish (exit code " + p.ExitCode + ").");
      await Refresh();
     }));
    }
   } catch (Exception e) {
    Dispatcher.BeginInvoke(new Action(() => AddChat("sys", "", "Ollama could not be started (" + e.Message + "). Install it from ollama.com first.")));
   }
  });
 }

 // Updates are opt-in. Only the confirmed helper runs after this window closes.
 Button checkUpdate, installUpdate;
 TextBlock updateText, releaseText;
 string updateVersion, updateSha, updateHome;
 bool handingOff;
 const string Releases = "https://github.com/35MillInteractive/squad-chatter/releases/latest";

 UIElement BuildUpdates() {
  updateText = T("Check GitHub for the latest stable version of Squad Chatter.", 15, Muted);
  releaseText = T("", 14, White);
  checkUpdate = Btn("Check for updates", async () => await CheckUpdate(), "small");
  installUpdate = Btn("Install and restart", InstallUpdate, "gold");
  installUpdate.Visibility = Visibility.Collapsed;
  var rows = Stack(T("Squad Chatter updates", 20, Gold, true), Gap(updateText, 0, 7, 0, 13),
      Row(checkUpdate, Btn("Release notes", () => OpenUrl(Releases), "small")),
      Gap(releaseText, 0, 18, 0, 14), installUpdate,
      Gap(T("Your settings, squad sheets, linkshell and stories stay with you. Close the game, servers and Forever before installing. The app will reopen when the update finishes.", 13, Muted), 0, 14));
  installUpdate.HorizontalAlignment = HorizontalAlignment.Left;
  return Box(new ScrollViewer { Content = rows, VerticalScrollBarVisibility = ScrollBarVisibility.Auto }, Panel, 18);
 }

 ProcessStartInfo UpdateJob(string args) {
  if (String.IsNullOrEmpty(home) || String.IsNullOrEmpty(bridge.Python)) throw new InvalidOperationException();
  var script = Path.Combine(home, "sc_update.py");
  if (!File.Exists(script)) throw new FileNotFoundException();
  return new ProcessStartInfo(bridge.Python, "-I -B -X utf8 \"" + script + "\" " + args) {
   WorkingDirectory = Path.GetTempPath(), CreateNoWindow = true, UseShellExecute = false
  };
 }

 async Task CheckUpdate() {
  checkUpdate.IsEnabled = false;
  installUpdate.Visibility = Visibility.Collapsed;
  updateText.Text = "Checking GitHub…";
  releaseText.Text = "";
  try {
   var forHome = home;
   var job = UpdateJob("--check");
   job.RedirectStandardOutput = true;
   job.StandardOutputEncoding = Encoding.UTF8;
   var reply = await Task.Run(() => {
    using (var p = Process.Start(job)) {
     var output = p.StandardOutput.ReadToEndAsync();
     if (!p.WaitForExit(85000)) throw new TimeoutException();
     return new JavaScriptSerializer().Deserialize<J>(output.GetAwaiter().GetResult());
    }
   });
   if (forHome != home) throw new InvalidOperationException();
   if (S(reply, "error") != null) { updateText.Text = S(reply, "error"); return; }
   updateHome = forHome;
   updateVersion = S(reply, "version");
   updateSha = S(reply, "checksum");
   string current = S(reply, "current");
   if (String.IsNullOrEmpty(current)) throw new InvalidDataException();
   if (updateSha == null && updateVersion == current) {
    updateText.Text = "You’re up to date · " + current;
    return;
   }
   if (!Regex.IsMatch(updateVersion ?? "", @"^\d+\.\d+\.\d+$") ||
       !Regex.IsMatch(updateSha ?? "", @"^[a-f0-9]{64}$")) throw new InvalidDataException();
   updateText.Text = "Installed " + current + "   →   Available " + updateVersion;
   releaseText.Text = S(reply, "notes") ?? "";
   installUpdate.Visibility = Visibility.Visible;
  } catch {
   updateText.Text = "Couldn’t check for updates. Check Python and your connection, or use Forever’s Mods page.";
  } finally { checkUpdate.IsEnabled = true; }
 }

 async void InstallUpdate() {
  if (handingOff || updateHome != home || !IsLoaded) return;
  if (MessageBox.Show(this, "Close Forever, the game and all servers before continuing.\n\nStop your bridge, verify and install Squad Chatter " +
      updateVersion + " and reopen the app?", "Update Squad Chatter", MessageBoxButton.YesNo,
      MessageBoxImage.Question, MessageBoxResult.No) != MessageBoxResult.Yes) return;
  handingOff = true;
  IsEnabled = false;
  wantRestart = false;
  try {
   var args = "--apply " + updateVersion + " " + updateSha + " " + Process.GetCurrentProcess().Id;
   if (!String.IsNullOrWhiteSpace(opts.Kit)) args += " --kit \"" + Path.GetFullPath(opts.Kit).TrimEnd('\\','/') + "\"";
   var job = UpdateJob(args);
   if (bridge.Running) {
    updateText.Text = "Saving your story and stopping the bridge…";
    File.WriteAllText(Path.Combine(home, "bridge", "stop.request"), "");
    for (int i = 0; i < 75 && bridge.Running; ++i) await Task.Delay(200);
    if (bridge.Running || !IsLoaded) throw new InvalidOperationException();
   }
   SaveSettings();
   using (var worker = Process.Start(job)) {
    if (worker == null) throw new InvalidOperationException();
   }
   closing = true;
   Close();
  } catch {
   handingOff = false; IsEnabled = true;
   updateText.Text = "Couldn’t start the updater. Stop the bridge and try again.";
  }
 }

 void OpenFolder() { if (home != null) try { Process.Start("explorer.exe", "\"" + home + "\""); } catch { } }
 static void OpenUrl(string url) { try { Process.Start(new ProcessStartInfo(url) { UseShellExecute = true }); } catch { } }

 void OnClosing(object sender, System.ComponentModel.CancelEventArgs e) {
  if (!bridge.Running) return;
  closing = true;
  Cursor = Cursors.Wait;
  bridge.StopNow();
 }
}
}
