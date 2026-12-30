// FCC's label helper by the clock (Group 70e.1): its icon, its menu, its window and its questions,
// for fcc-label-helper.ps1 -Tray and for fcc-label-setup.ps1's questions (Derek, 2026-12-24: "Yah, a
// TSR, and making sure I can find and start it again if I do need to kill it for whatever reason").
//
// Windows PowerShell's own compiler builds it as the helper starts (Add-Type), so nothing is
// installed: C# 5, and plain ASCII (that compiler reads a file with no byte order mark as ANSI).
//
// It runs on a thread of its own. A wait on the printer never freezes the icon, and a click here
// never holds a print up. The helper's print loop only tells it how it stands (Stand, Say, Busy)
// and asks it whether a person wants it to quit (Wait, Quitting).
//
// The colours are FCC's dark ones; tests/test_label_tray_70e.py holds each pair of them to WCAG AA.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

public static class FccTray {
  // --- what the helper tells it, from any thread -------------------------------------------
  public class Line { public DateTime At; public string Words; public bool Warn; }
  static readonly object gate = new object();
  static readonly List<Line> lines = new List<Line>();
  static readonly ManualResetEvent asked = new ManualResetEvent(false);
  static readonly ManualResetEvent up = new ManualResetEvent(false);
  static readonly ManualResetEvent gone = new ManualResetEvent(false);
  static string mood = "ready", head = "Starting", detail = "", printer = "";
  static string fcc = "", folder = "", signal = "", failed = null;
  static bool busy, update, installed;    // installed: the set-up put it there (it can be updated and removed)
  static int changes;                     // one more at each change: the timer draws only then
  public const int KeepLines = 200;       // the window's list: the newest ones
  const int LogMax = 400 * 1024;          // the log file, before it is put aside as helper.old.log

  // Tests set FCC_LABEL_HELPER_UNSEEN=1: the icon stays out of the taskbar and the window out of
  // view, so a test run never shows anything on the screen of the person using the PC, and
  // FCC_LABEL_HELPER_ROOT, a folder that stands for this person's own: a test never touches the
  // Start menu, what starts at log-in, or a helper that really runs here.
  public static bool Unseen = Environment.GetEnvironmentVariable("FCC_LABEL_HELPER_UNSEEN") == "1";
  static readonly string testRoot = (Unseen ? Environment.GetEnvironmentVariable("FCC_LABEL_HELPER_ROOT") : null) ?? "";

  // The name one helper goes by on this PC: one runs for one label printer. Its mutex has this name,
  // and the event by which a second start reaches it this and an ending (fcc-label-helper.ps1's
  // Get-SignalName, the same rule). The set-up, which finds it as a process, reaches it by that (OwnName).
  public static string SignalFor(string send, string usbDevice, string printerName) {
    send = (send ?? "").Trim(); if (send.Length == 0) send = "driver";
    var id = (send + "|" + usbDevice + "|" + printerName + (testRoot.Length > 0 ? "|" + testRoot : "")).ToLowerInvariant();
    var b = new StringBuilder(@"Local\FccLabelHelper-");
    using (var sha = SHA1.Create()) foreach (var x in sha.ComputeHash(Encoding.UTF8.GetBytes(id))) b.Append(x.ToString("x2"));
    return b.ToString();
  }

  static string OwnName(int process, string name) { return @"Local\FccLabelHelper-pid-" + process + name; }
  // Whether no helper goes by `signalName` now.
  public static bool Free(string signalName) {
    using (var m = new Mutex(false, signalName)) {
      try { if (!m.WaitOne(0)) return false; } catch (AbandonedMutexException) { }
      m.ReleaseMutex();
      return true;
    }
  }

  // Its log's folder, before its icon is up: what stops it from starting is written there too.
  public static void LogIn(string helperFolder) { folder = helperFolder; }
  public static string LogPath { get { return Path.Combine(folder, "helper.log"); } }
  public static string OldLogPath { get { return Path.Combine(folder, "helper.old.log"); } }

  // How it stands: `newMood` is ready, print, off (the label printer is off) or look (it needs a
  // person); `newHead` a few words; `newDetail` a sentence or two. A mood it doesn't know reads as ready.
  public static void Stand(string newMood, string newHead, string newDetail) {
    lock (gate) {
      if (mood == newMood && head == newHead && detail == newDetail) return;
      mood = newMood; head = newHead; detail = newDetail; changes++;
    }
  }

  // The label printer's name in FCC, as a person says it: "the Computer room printer".
  public static void Printer(string name) { lock (gate) { if (printer != name) { printer = name; changes++; } } }

  // A label is printing: Quit then offers to wait for it.
  public static void Busy(bool now) {
    lock (gate) { if (busy != now) { busy = now; changes++; } }
    if (busyNow != null) { if (now) busyNow.Set(); else busyNow.Reset(); }
  }
  static EventWaitHandle busyNow;         // the same, for the set-up: it never ends a helper that prints

  // FCC has a newer helper than this one.
  public static void Update(bool there) { lock (gate) { if (update != there) { update = there; changes++; } } }

  // One line of what it has been doing: in its window's list and in its log.
  public static void Say(string words, bool warn) {
    var l = new Line { At = DateTime.Now, Words = words, Warn = warn };
    lock (gate) { lines.Add(l); if (lines.Count > KeepLines) lines.RemoveAt(0); changes++; }
    Write(l.At, (warn ? "! " : "") + words);
  }

  // A line for the log alone: the helper's own fuller words (a job's number, its try).
  public static void Note(string words) { Write(DateTime.Now, ". " + words); }

  static void Write(DateTime at, string words) {
    if (folder.Length == 0) return;
    lock (gate) {
      try {
        var f = new FileInfo(LogPath);
        if (f.Exists && f.Length > LogMax) { File.Delete(OldLogPath); File.Move(LogPath, OldLogPath); }
        File.AppendAllText(LogPath, at.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture) + "  "
          + words.Replace("\r", " ").Replace("\n", " ") + "\r\n", new UTF8Encoding(false));
      } catch (Exception) { }             // a log that can't be written never stops a label
    }
  }

  // What it did before this start, from its log: never the log's own fuller words.
  static void ReadBack() {
    var back = new List<Line>();
    foreach (var path in new[] { OldLogPath, LogPath }) {
      try {
        if (!File.Exists(path)) continue;
        foreach (var raw in File.ReadAllLines(path, Encoding.UTF8)) {
          DateTime at;
          if (raw.Length < 22 || !DateTime.TryParseExact(raw.Substring(0, 19), "yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture, DateTimeStyles.None, out at)) continue;
          var words = raw.Substring(19).TrimStart();
          if (words.StartsWith(". ")) continue;
          bool warn = words.StartsWith("! ");
          back.Add(new Line { At = at, Words = warn ? words.Substring(2) : words, Warn = warn });
        }
      } catch (Exception) { }
    }
    int from = Math.Max(0, back.Count - KeepLines / 2);
    lock (gate) { lines.InsertRange(0, back.GetRange(from, back.Count - from)); changes++; }
  }

  // Waits up to `ms` for a person's Quit; true once it was asked for.
  public static bool Wait(int ms) { return asked.WaitOne(ms); }
  public static bool Quitting { get { return asked.WaitOne(0); } }
  // The helper stops now, if it was asked to: from here on it answers no second start, which waits
  // for its turn instead. Until here one takes the Quit back (StartedAgain).
  public static bool Leave() { lock (gate) { if (asked.WaitOne(0)) leaving = true; return leaving; } }
  static bool leaving;
  static void StartedAgain() {
    bool back;
    lock (gate) { if (leaving) return; back = asked.WaitOne(0); if (back) { asked.Reset(); changes++; } }
    if (back) Say("Started again before it had stopped, so it runs on.", false);
    ShowWindow(); Answer("-shown");
  }

  // --- its thread --------------------------------------------------------------------------
  static NotifyIcon icon;
  static ContextMenuStrip menu;
  static ToolStripMenuItem mName, mState, mUpdate, mStart;
  static Control pump;
  static HelperWindow window;
  static System.Windows.Forms.Timer timer;
  static readonly Dictionary<string, Icon> icons = new Dictionary<string, Icon>();
  static readonly List<object> held = new List<object>();     // kept from the collector while it runs
  static int drawn = -1;
  static string marked = "";                                  // the mark in its icon's corner now
  static DateTime drawnOn;                                    // the day: its window's list has days
  static float scale = 1f;

  // Brings the icon up. `helperFolder` holds the helper (its log goes there), `fccUrl` is what Open
  // FCC opens, `signalName` names the event by which a second start reaches this one ("" for none),
  // `show` opens its window at once.
  public static void Start(string helperFolder, string fccUrl, string signalName, bool show) {
    folder = helperFolder; fcc = fccUrl; signal = signalName;
    installed = File.Exists(Path.Combine(folder, "fcc-label-helper.version"));
    ReadBack();
    var t = new Thread(delegate() {
      try { Run(show); } catch (Exception e) { failed = e.Message; }
      up.Set(); gone.Set();
    });
    t.SetApartmentState(ApartmentState.STA); t.IsBackground = true; t.Name = "The label helper's icon"; t.Start();
    if (!up.WaitOne(20000)) throw new Exception("its icon by the clock didn't come up");
    if (failed != null) throw new Exception(failed);
  }

  // Takes the icon away and ends its thread (a killed helper's icon stays until the mouse is over it).
  public static void Stop() {
    if (pump == null || gone.WaitOne(0)) return;
    try { pump.BeginInvoke(new Action(delegate() { CleanUp(); Application.ExitThread(); })); } catch (Exception) { return; }
    gone.WaitOne(3000);
  }

  static void CleanUp() {
    if (timer != null) timer.Stop();
    if (window != null) { window.Leaving = true; window.Close(); }
    if (icon != null) { icon.Visible = false; icon.Dispose(); icon = null; }
  }

  static void Run(bool show) {
    Native.SystemDpi();
    try { Native.SetCurrentProcessExplicitAppUserModelID(AppId); } catch (Exception) { }
    Application.EnableVisualStyles();
    using (var g = Graphics.FromHwnd(IntPtr.Zero)) scale = g.DpiX / 96f;
    Application.ThreadException += delegate(object s, ThreadExceptionEventArgs e) { Trouble(e.Exception); };
    pump = new Control(); pump.CreateControl(); var made = pump.Handle;
    MakeMenu();
    icon = new NotifyIcon { ContextMenuStrip = menu, Text = "FCC label helper" };
    icon.MouseClick += delegate(object s, MouseEventArgs e) { if (e.Button == MouseButtons.Left) ShowWindow(); };
    icon.MouseDoubleClick += delegate(object s, MouseEventArgs e) { if (e.Button == MouseButtons.Left) ShowWindow(); };
    Draw(true);
    icon.Visible = !Unseen;
    timer = new System.Windows.Forms.Timer { Interval = 300 };
    timer.Tick += delegate { Draw(false); };
    timer.Start();
    if (signal.Length > 0) {
      int me = Process.GetCurrentProcess().Id;
      busyNow = new EventWaitHandle(false, EventResetMode.ManualReset, OwnName(me, "-busy"));
      lock (gate) if (busy) busyNow.Set();
      Hear(OwnName(me, "-quit"), delegate { AskedToQuit(); });
      Hear(signal + "-show", delegate { StartedAgain(); });
      if (Unseen) Hear(signal + "-describe", delegate { File.WriteAllText(Path.Combine(folder, "described.txt"), Describe()); Answer("-described"); });
    }
    if (show) ShowWindow();
    up.Set();
    Application.Run();
  }

  // An error of its icon or window goes to its log, once, and it runs on: Windows' own box for one
  // would come back at every tick of the timer.
  static string trouble = "";
  static void Trouble(Exception e) {
    var words = e.GetType().Name + ": " + e.Message;
    if (words == trouble) return;
    trouble = words;
    Note("Its icon or window met an error and went on: " + e);
  }

  static void Hear(string name, Action act) {
    var ev = new EventWaitHandle(false, EventResetMode.AutoReset, name);
    held.Add(ev);
    held.Add(ThreadPool.RegisterWaitForSingleObject(ev, delegate {
      try { pump.BeginInvoke(act); } catch (Exception) { }
    }, null, -1, false));
  }
  static void Answer(string name) {
    try { using (var ev = EventWaitHandle.OpenExisting(signal + name)) ev.Set(); } catch (Exception) { }
  }
  static void AskedToQuit() { lock (gate) changes++; asked.Set(); }

  // A second copy asks the one that runs to show its window: true when it did, within `ms`.
  public static bool ShowOther(string signalName, int ms) {
    try { Native.AllowSetForegroundWindow(-1); } catch (Exception) { }
    using (var shown = new EventWaitHandle(false, EventResetMode.AutoReset, signalName + "-shown")) {
      if (!Tell(signalName, "-show")) return false;
      return shown.WaitOne(ms);
    }
  }
  // The set-up asks the one that runs as `process` to quit, once what it prints is done; false when
  // that one has no icon.
  public static bool QuitOther(int process) { return Tell(OwnName(process, ""), "-quit"); }
  // Whether that one prints now.
  public static bool OtherIsBusy(int process) {
    try { using (var ev = EventWaitHandle.OpenExisting(OwnName(process, "-busy"))) return ev.WaitOne(0); } catch (Exception) { return false; }
  }
  static bool Tell(string signalName, string name) {
    try { using (var ev = EventWaitHandle.OpenExisting(signalName + name)) { ev.Set(); return true; } }
    catch (Exception) { return false; }
  }

  // --- drawing it --------------------------------------------------------------------------
  static void Draw(bool all) {
    string m, h, d, p; bool u; Line[] ls;
    lock (gate) {
      if (!all && changes == drawn && drawnOn == DateTime.Today) return;
      drawn = changes; drawnOn = DateTime.Today; m = mood; h = head; d = detail; p = printer; u = update; ls = lines.ToArray();
    }
    bool newer = u && installed, stopping = asked.WaitOne(0), tell = newer && !stopping;      // it stops for that update, most likely
    if (stopping) { h = "Stopping"; d = busy ? "It stops once the labels it is printing are done." : ""; }
    marked = MarkOf(m, tell);
    icon.Icon = IconFor(m, tell);
    icon.Text = Clip("FCC label helper" + (tell ? " (update ready)" : "") + ": " + h, 63);      // Windows' limit
    mName.Text = Clip(Amp(NameOf(p)), 60);
    mState.Text = Clip(Amp(m == "ready" && h == "Ready" ? "Ready. No labels to print." : m == "print" && d.Length > 0 ? h + ": " + d.Split(':')[0].ToLowerInvariant() : h), 60);
    mState.Tag = m == "look" ? "warn" : m == "off" ? "off" : "state";
    mUpdate.Visible = newer;
    if (window != null && !window.IsDisposed) window.Fill(m, h, d, newer, ls);
  }

  public static string NameOf(string p) {
    var n = (p ?? "").Trim();
    if (n.Length == 0) return "FCC label helper";
    return n.IndexOf("printer", StringComparison.OrdinalIgnoreCase) >= 0 ? n : n + " label printer";
  }
  static string Amp(string s) { return s.Replace("&", "&&"); }
  public static string Clip(string s, int most) { return s.Length <= most ? s : s.Substring(0, most - 1).TrimEnd() + "\u2026"; }

  // The one mark in its icon's corner: what it does now or needs from a person first, then that FCC
  // has a newer helper, which only its menu and its window said until 2026-12-29.
  static string MarkOf(string m, bool newer) { return m == "print" || m == "look" ? m : newer ? "newer" : ""; }

  static Icon IconFor(string m, bool newer) {
    Icon i;
    var k = m + " " + MarkOf(m, newer);
    if (icons.TryGetValue(k, out i)) return i;
    int px = Math.Max(16, SystemInformation.SmallIconSize.Width);
    using (var b = Tag(px, m, newer)) i = Icon.FromHandle(b.GetHicon());
    icons[k] = i;
    return i;
  }

  // FCC's own tag (inv_cmd.js's TAG_ICON: slanted, no string), filling the picture, with a mark in
  // its corner while it prints, needs a person or can be updated; grey while the label printer is off.
  public static Bitmap Tag(int px, string m) { return Tag(px, m, false); }
  public static Bitmap Tag(int px, string m, bool newer) {
    var b = new Bitmap(px, px, PixelFormat.Format32bppArgb);
    using (var g = Graphics.FromImage(b)) {
      g.SmoothingMode = SmoothingMode.AntiAlias; g.PixelOffsetMode = PixelOffsetMode.HighQuality;
      float s = px / 15.4f;
      g.TranslateTransform(px / 2f, px / 2f); g.ScaleTransform(s, s); g.RotateTransform(-45);
      bool off = m == "off";
      using (var p = new GraphicsPath()) {
        p.StartFigure();
        p.AddLine(-4.55f, -4.4f, 5.05f, -4.4f); p.AddLine(5.05f, -4.4f, 9.05f, 0f);
        p.AddLine(9.05f, 0f, 5.05f, 4.4f); p.AddLine(5.05f, 4.4f, -4.55f, 4.4f);
        p.AddArc(-5.55f, 2.4f, 2f, 2f, 90f, 90f); p.AddArc(-5.55f, -4.4f, 2f, 2f, 180f, 90f);
        p.CloseFigure();
        using (var f = new SolidBrush(off ? Color.FromArgb(150, 150, 150) : Color.FromArgb(0xFF, 0xC8, 0x3D))) g.FillPath(f, p);
        using (var e = new Pen(off ? Color.FromArgb(105, 105, 105) : Color.FromArgb(0xE5, 0x7C, 0x00), 1.4f)) { e.LineJoin = LineJoin.Round; g.DrawPath(e, p); }
        using (var hole = new SolidBrush(Color.FromArgb(0x2B, 0x1A, 0x08))) g.FillEllipse(hole, 3.95f, -1.6f, 3.2f, 3.2f);
      }
      g.ResetTransform();
      if (MarkOf(m, newer) == "newer") {
        // An arrow up with a dark edge. In a circle, as the other two are, it can't be told at 16 pixels.
        float w = px * 0.62f, h = px * 0.66f, x = px - w, y = px - h, neck = y + h * 0.52f;
        var arrow = new[] { new PointF(x + w * 0.5f, y), new PointF(x + w, neck), new PointF(x + w * 0.7f, neck), new PointF(x + w * 0.7f, px),
          new PointF(x + w * 0.3f, px), new PointF(x + w * 0.3f, neck), new PointF(x, neck) };
        using (var e = new Pen(Color.FromArgb(20, 20, 20), px * 0.1f)) { e.LineJoin = LineJoin.Round; g.DrawPolygon(e, arrow); }
        using (var f = new SolidBrush(Color.FromArgb(0x4C, 0xD9, 0x73))) g.FillPolygon(f, arrow);
      }
      if (m == "print" || m == "look") {
        float d = px * 0.56f, x = px - d, y = px - d, r = px * 0.04f;
        using (var ring = new SolidBrush(Color.FromArgb(20, 20, 20))) g.FillEllipse(ring, x - r, y - r, d + 2 * r, d + 2 * r);
        using (var f = new SolidBrush(m == "print" ? Color.FromArgb(0x4D, 0xC3, 0xFF) : Color.FromArgb(0xFF, 0x57, 0x22))) g.FillEllipse(f, x, y, d, d);
        if (m == "print") {
          using (var w = new SolidBrush(Color.FromArgb(10, 30, 45)))
            g.FillPolygon(w, new[] { new PointF(x + d * 0.36f, y + d * 0.24f), new PointF(x + d * 0.36f, y + d * 0.76f), new PointF(x + d * 0.78f, y + d * 0.5f) });
        } else {
          g.FillRectangle(Brushes.White, x + d * 0.41f, y + d * 0.18f, d * 0.18f, d * 0.38f);
          g.FillRectangle(Brushes.White, x + d * 0.41f, y + d * 0.66f, d * 0.18f, d * 0.17f);
        }
      }
    }
    return b;
  }

  // The tag as an .ico file, for the Start menu's entry and Windows' list of installed apps.
  public static void SaveIcon(string path) {
    int[] sizes = { 16, 20, 24, 32, 48, 64, 256 };
    var pictures = new List<byte[]>();
    foreach (int px in sizes) using (var b = Tag(px, "ready")) using (var ms = new MemoryStream()) { b.Save(ms, ImageFormat.Png); pictures.Add(ms.ToArray()); }
    using (var ms = new MemoryStream()) using (var w = new BinaryWriter(ms)) {
      w.Write((short)0); w.Write((short)1); w.Write((short)sizes.Length);
      int at = 6 + 16 * sizes.Length;
      for (int i = 0; i < sizes.Length; i++) {
        byte side = (byte)(sizes[i] >= 256 ? 0 : sizes[i]);
        w.Write(side); w.Write(side); w.Write((byte)0); w.Write((byte)0); w.Write((short)1); w.Write((short)32);
        w.Write(pictures[i].Length); w.Write(at); at += pictures[i].Length;
      }
      foreach (var b in pictures) w.Write(b);
      w.Flush(); File.WriteAllBytes(path, ms.ToArray());
    }
  }

  // --- its menu ----------------------------------------------------------------------------
  static ToolStripMenuItem Item(string words, EventHandler act) {
    var i = new ToolStripMenuItem(words) { Padding = new Padding(2, (int)(3 * scale), (int)(10 * scale), (int)(3 * scale)) };
    if (act != null) i.Click += act;
    menu.Items.Add(i);
    return i;
  }

  static void MakeMenu() {
    menu = new ContextMenuStrip { Renderer = new DarkMenu(), Font = new Font("Segoe UI", 10f), ShowImageMargin = false, ShowCheckMargin = true, BackColor = Look.Panel };
    mName = Item("", delegate { ShowWindow(); }); mName.Font = new Font("Segoe UI Semibold", 10f); mName.Tag = "name";
    mState = Item("", delegate { ShowWindow(); }); mState.Tag = "state";
    menu.Items.Add(new ToolStripSeparator());
    mUpdate = Item("Update it: FCC has a newer one", delegate { DoUpdate(); }); mUpdate.Tag = "warn"; mUpdate.Visible = false;
    Item("Open FCC", delegate { OpenFcc(); });
    Item("What it has been doing\u2026", delegate { ShowWindow(); });
    mStart = Item("Start when I log in", delegate { SetStart(!StartsAtLogIn()); });
    var line = new ToolStripSeparator(); menu.Items.Add(line);
    var remove = Item("Remove it from this PC\u2026", delegate { SetUp("-Remove"); });
    Item("Quit\u2026", delegate { AskQuit(); });
    remove.Visible = installed;
    menu.Opening += delegate { mStart.Checked = StartsAtLogIn(); };
  }

  // --- what a person can do ----------------------------------------------------------------
  static void ShowWindow() {
    if (window == null || window.IsDisposed) window = new HelperWindow(scale, installed);
    Draw(true);
    window.SetStart(StartsAtLogIn());
    window.Open(Unseen);
  }

  public static void OpenFcc() {
    try { Process.Start(fcc); }
    catch (Exception e) { Question.Tell(window, "Open FCC", "Windows couldn't open " + fcc + " (" + e.Message + ").", scale); }
  }

  static string LinkIn(string test, Environment.SpecialFolder real) {
    return Path.Combine(Unseen ? Path.Combine(testRoot.Length > 0 ? testRoot : folder, test) : Environment.GetFolderPath(real), LinkName);
  }
  public static string StartUpLink { get { return LinkIn("Startup", Environment.SpecialFolder.Startup); } }
  public static string StartMenuLink { get { return LinkIn("Start menu", Environment.SpecialFolder.Programs); } }
  const string LinkName = "FCC label helper.lnk";
  static bool Same(string a, string b) { return a.Length > 0 && string.Equals(a.TrimEnd('\\'), b.TrimEnd('\\'), StringComparison.OrdinalIgnoreCase); }
  // The folder of the helper a shortcut starts, '' when there is none (or Windows can't read it).
  public static string FolderOf(string link) {
    if (!File.Exists(link)) return "";
    try {
      var l = (IShellLinkW)new ShellLink(); var b = new StringBuilder(1024);
      ((System.Runtime.InteropServices.ComTypes.IPersistFile)l).Load(link, 0);
      l.GetWorkingDirectory(b, b.Capacity);
      return b.ToString().TrimEnd('\\');
    } catch (Exception) { return ""; }
  }
  // The helpers that start at log-in, by their folders.
  public static string[] StartUpFolders() {
    var found = new List<string>();
    try { foreach (var f in Directory.GetFiles(Path.GetDirectoryName(StartUpLink), "FCC label helper*.lnk")) { var at = FolderOf(f); if (at.Length > 0) found.Add(at); } }
    catch (IOException) { } catch (UnauthorizedAccessException) { }
    return found.ToArray();
  }
  // The shortcut that starts the helper in `helperFolder` at log-in, or would: "FCC label helper" is
  // the installed one's, and one from before had it too; a copy put there by hand has a name of its
  // own, since two label printers on one PC have a copy each (a review: one shortcut stood for both).
  static string StartUpLinkOf(string helperFolder) {
    if (File.Exists(Path.Combine(helperFolder, "fcc-label-helper.version")) || Same(FolderOf(StartUpLink), helperFolder)) return StartUpLink;
    return OwnLink(helperFolder);
  }
  // The one that starts it already, else the first free name made of its folder's: two copies may both
  // be called label_helper, in different places.
  static string OwnLink(string helperFolder) {
    var place = Path.GetDirectoryName(StartUpLink);
    if (Directory.Exists(place)) foreach (var f in Directory.GetFiles(place, "FCC label helper (*.lnk")) if (Same(FolderOf(f), helperFolder)) return f;
    var name = Path.GetFileName(helperFolder.TrimEnd('\\'));
    foreach (var c in Path.GetInvalidFileNameChars()) name = name.Replace(c, ' ');      // "E:"
    for (int n = 1; ; n++) {
      var link = Path.Combine(place, "FCC label helper (" + name.Trim() + (n > 1 ? " " + n : "") + ").lnk");
      if (!File.Exists(link)) return link;
    }
  }
  // The set-up is about to write the plain name: another helper that has it, and stays, gets its own.
  public static void KeepStart(string helperFolder) {
    if (Same(FolderOf(StartUpLink), helperFolder) && !SwitchedOff(StartUpLink)) File.Copy(StartUpLink, OwnLink(helperFolder), true);
  }
  // Windows keeps a switch of its own for what starts at log-in (its Settings, Apps, Startup): off
  // there is off here, and switched on here it is on there.
  static string SwitchKey {
    get {
      if (Unseen) return testRoot.Length > 0 ? @"Software\FCC label helper tests\" + Path.GetFileName(testRoot) + @"\Startup" : "";
      return @"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder";
    }
  }
  static bool SwitchedOff(string link) {
    try { using (var k = Registry.CurrentUser.OpenSubKey(SwitchKey)) { var v = k == null ? null : k.GetValue(Path.GetFileName(link)) as byte[]; return v != null && v.Length > 0 && (v[0] & 1) == 1; } }
    catch (Exception) { return false; }
  }
  public static bool StartsAtLogIn() { return StartsAtLogIn(folder); }
  public static bool StartsAtLogIn(string helperFolder) {
    var link = StartUpLinkOf(helperFolder);
    return Same(FolderOf(link), helperFolder) && !SwitchedOff(link);
  }

  public static void StartAtLogIn(string helperFolder, bool on) {
    var link = StartUpLinkOf(helperFolder);
    if (!on) { if (Same(FolderOf(link), helperFolder)) File.Delete(link); return; }
    Directory.CreateDirectory(Path.GetDirectoryName(link));
    Link(link, helperFolder, false);
    if (SwitchedOff(link)) using (var k = Registry.CurrentUser.OpenSubKey(SwitchKey, true)) k.DeleteValue(Path.GetFileName(link), false);
  }

  public static void SetStart(bool on) {
    try { StartAtLogIn(folder, on); }
    catch (Exception e) { Question.Tell(window, "Start when I log in", "Windows didn't let the helper change that: " + e.Message, scale); }
    if (window != null && !window.IsDisposed) window.SetStart(StartsAtLogIn());
  }

  static string PowerShell { get { return Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe"); } }

  // What starts the helper in `helperFolder` with no window but its icon (`show`: its own window as
  // well): conhost, by name, since Windows Terminal, where it is the default, would put the helper in
  // a tab of its own window. Minimized, then hidden by PowerShell itself.
  static readonly string conhost = Path.Combine(Environment.SystemDirectory, "conhost.exe");
  static string LaunchWords(string helperFolder, bool show) {
    return "\"" + PowerShell + "\" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"" + Path.Combine(helperFolder, "fcc-label-helper.ps1") + "\" -Tray" + (show ? " -Show" : "");
  }
  public static Process Launch(string helperFolder, bool show) {
    var exe = Environment.Is64BitOperatingSystem && !Environment.Is64BitProcess      // a 32-bit program's System32 is another folder, with no conhost
      ? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), @"Sysnative\conhost.exe") : conhost;
    return Process.Start(new ProcessStartInfo(exe, LaunchWords(helperFolder, show)) { UseShellExecute = true, WindowStyle = Unseen ? ProcessWindowStyle.Hidden : ProcessWindowStyle.Minimized, WorkingDirectory = helperFolder });
  }

  // The same as a shortcut: the Start menu's entry (`show`), and the one that starts it at log-in.
  // Through Windows' own interface: the script host's (WScript.Shell) loses letters outside the PC's
  // code page, and a person's folder is named for them.
  // The Start menu's entry opens the helper's own .cmd, which starts it the same way. Windows gives the
  // name and the icon of an entry there to every program like the one it starts: one that started
  // conhost had Task Manager call every conhost on the PC "FCC label helper", Docker's too (Derek,
  // 2026-12-29). What starts at log-in gives no names. With the app id the helper takes for itself, the
  // entry's name goes to the helper alone.
  public static void Link(string path, string helperFolder, bool show) {
    var link = (IShellLinkW)new ShellLink();
    var cmd = Path.Combine(helperFolder, "FCC label helper.cmd");
    if (show && File.Exists(cmd)) link.SetPath(cmd);
    else { link.SetPath(conhost); link.SetArguments(LaunchWords(helperFolder, show)); }
    if (show) NameApp(link);
    link.SetWorkingDirectory(helperFolder); link.SetShowCmd(7); link.SetDescription("Prints the labels FCC sends to the label printer on this PC.");
    var ico = Path.Combine(helperFolder, "FCC label helper.ico");
    if (File.Exists(ico)) link.SetIconLocation(ico, 0);
    ((System.Runtime.InteropServices.ComTypes.IPersistFile)link).Save(path, true);
  }

  // The app a program or a shortcut says it is, for Windows (System.AppUserModel.ID).
  const string AppId = "FCC.LabelHelper";
  static void NameApp(IShellLinkW link) {
    var words = Marshal.StringToCoTaskMemUni(AppId);
    try {
      var key = new PropertyKey { Set = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), Id = 5 };
      var value = new PropVariant { Kind = 31, Words = words };      // VT_LPWSTR
      var store = (IPropertyStore)link; store.SetValue(ref key, ref value); store.Commit();
    } catch (Exception) { }                                          // it opens without a name of its own
    finally { Marshal.FreeCoTaskMem(words); }
  }

  // The set-up script does what outlives this helper: it removes it, puts the newer one in its place,
  // or ends a stuck one and starts it again.
  static void SetUp(string what) {
    if ((DateTime.Now - setUpAt).TotalSeconds < 3) return;      // a double click is one press
    setUpAt = DateTime.Now; SetUp(folder, what);
  }
  static DateTime setUpAt;
  public static void SetUp(string helperFolder, string what) {
    try {
      var i = new ProcessStartInfo(PowerShell, "-NoProfile -ExecutionPolicy Bypass -File \"" + Path.Combine(helperFolder, "fcc-label-setup.ps1") + "\" " + what);
      i.UseShellExecute = false; i.CreateNoWindow = true; i.WorkingDirectory = Path.GetTempPath();
      Process.Start(i).Dispose();
    } catch (Exception e) { Question.Tell(window, "FCC label helper", "Windows didn't start the helper's set-up: " + e.Message, scale); }
  }

  public static void DoUpdate() { Say("Getting FCC's newer label helper. This window closes and opens again.", false); SetUp("-Update"); }

  // Quit says how to start it again. While a label prints, it offers to let it finish first: a
  // helper gone part-way leaves FCC unable to tell whether the label printed.
  public static void AskQuit() {
    bool printing; lock (gate) printing = busy;
    string again = "Labels you print wait in FCC until it runs again. To start it again, open the Start menu and type FCC label helper"
      + (StartsAtLogIn() ? ", or log in again." : ".");
    if (!installed) again = "Labels you print wait in FCC until it runs again. To start it again, double-click FCC label helper.cmd in its folder: " + folder;
    if (printing) {
      int a = Question.Ask(window, "Quit the label helper?", "It is printing now. " + again, new[] { "Quit when it's done", "Quit now", "Keep it running" }, 0, 2, scale);
      if (a == 0) AskedToQuit();
      if (a == 1) QuitNow();
      return;
    }
    if (Question.Ask(window, "Quit the label helper?", again, new[] { "Quit", "Keep it running" }, 0, 1, scale) == 0) AskedToQuit();
  }

  static void QuitNow() {
    Say("Quit part-way through a print. FCC will ask whether it printed.", true);
    CleanUp();
    // Its other thread may be deep in a wait on the printer: gone within a few seconds all the same.
    new Thread(delegate() { Thread.Sleep(3000); Process.GetCurrentProcess().Kill(); }) { IsBackground = true }.Start();
    Environment.Exit(0);
  }

  // --- for the tests: what its icon, menu and window show now ------------------------------
  public static string Describe() {
    if (pump == null) return "";
    return (string)pump.Invoke(new Func<string>(delegate() {
      Draw(true);
      var b = new StringBuilder();
      b.Append("mood=" + mood + "\nmark=" + marked + "\ntip=" + icon.Text + "\n");
      foreach (ToolStripItem i in menu.Items) if (i is ToolStripMenuItem && i.Available) b.Append("menu=" + i.Text.Replace("&&", "&") + "\n");
      b.Append("window=" + (window != null && !window.IsDisposed && window.Visible ? "open" : "closed") + "\n");
      if (window != null && !window.IsDisposed) b.Append(window.Describe());
      return b.ToString();
    }));
  }
  public static void Picture(string path) {
    pump.Invoke(new Action(delegate() {
      ShowWindow();
      for (int i = 0; i < 20; i++) { Application.DoEvents(); Thread.Sleep(20); }      // its list scrolls smoothly
      using (var b = Native.Shot(window)) b.Save(path, ImageFormat.Png);
    }));
  }
  public static void MenuPicture(string path) {
    pump.Invoke(new Action(delegate() {
      Draw(true); mStart.Checked = StartsAtLogIn(); menu.CreateControl(); menu.PerformLayout(); menu.Size = menu.GetPreferredSize(Size.Empty);
      using (var b = new Bitmap(menu.Width, menu.Height)) { menu.DrawToBitmap(b, new Rectangle(0, 0, menu.Width, menu.Height)); b.Save(path, ImageFormat.Png); }
    }));
  }
  public static void TestNote(string words) {
    if (testRoot.Length > 0) try { File.AppendAllText(Path.Combine(testRoot, "asked.txt"), words + "\n\n"); } catch (Exception) { }
  }
  public static void CloseWindow() { pump.Invoke(new Action(delegate() { if (window != null) window.Close(); })); }
}

// FCC's dark colours. Each text colour stands on Back, Panel or List.
public static class Look {
  public static readonly Color Back = Color.FromArgb(0x1E, 0x1E, 0x1E), Panel = Color.FromArgb(0x25, 0x25, 0x28), List = Color.FromArgb(0x12, 0x12, 0x12);
  public static readonly Color Text = Color.FromArgb(0xFF, 0xFF, 0xFF), Soft = Color.FromArgb(0xDD, 0xDD, 0xDD), Time = Color.FromArgb(0xAA, 0xAA, 0xAA);
  public static readonly Color Title = Color.FromArgb(0x0D, 0xCA, 0xF0), Good = Color.FromArgb(0x9F, 0xE3, 0xB4), Warn = Color.FromArgb(0xFF, 0xD5, 0x4F), Now = Color.FromArgb(0x6E, 0xDF, 0xF6);
  public static readonly Color Go = Color.FromArgb(0x0B, 0x5E, 0xD7), Plain = Color.FromArgb(0x49, 0x50, 0x57), Edge = Color.FromArgb(0x7A, 0x82, 0x8A), Lit = Color.FromArgb(0x3E, 0x3E, 0x42);

  public static Color Of(string mood) { return mood == "look" ? Warn : mood == "print" ? Now : mood == "off" ? Soft : Good; }

  public static Button Button(string words, Color back, float k) {
    var b = new Button { Text = words, FlatStyle = FlatStyle.Flat, BackColor = back, ForeColor = Text, Font = new Font("Segoe UI Semibold", 10f), UseVisualStyleBackColor = false, UseMnemonic = false };
    b.FlatAppearance.BorderColor = Edge;
    b.FlatAppearance.MouseOverBackColor = ControlPaint.Dark(back, 0.02f);
    int w = TextRenderer.MeasureText(words, b.Font).Width + (int)(30 * k);
    b.Size = new Size(Math.Max(w, (int)(96 * k)), (int)(34 * k));
    // The keyboard's place, plainly: a yellow ring inside its edge.
    b.Paint += delegate(object s, PaintEventArgs e) {
      if (!b.Focused) return;
      using (var p = new Pen(Warn, Math.Max(2f, 2f * k))) e.Graphics.DrawRectangle(p, 3 * k, 3 * k, b.Width - 6 * k - 1, b.Height - 6 * k - 1);
    };
    b.GotFocus += delegate { b.Invalidate(); }; b.LostFocus += delegate { b.Invalidate(); };
    return b;
  }

  public static int Height(string words, Font f, int width) {
    return TextRenderer.MeasureText(words, f, new Size(width, 10000), TextFormatFlags.WordBreak | TextFormatFlags.NoPrefix).Height;
  }
}

// Its window: how it stands, what it has been doing, and what a person can do. Closing it hides
// it: the helper runs on.
public class HelperWindow : Form {
  public bool Leaving;
  readonly float k;
  readonly PictureBox tag; readonly Label head, detail, title, foot; readonly Panel back; readonly RichTextBox list;
  readonly CheckBox start; readonly Button update, open, quit;
  bool setting; string moodShown = ""; FccTray.Line[] shown = new FccTray.Line[0];
  DateTime day;                           // the day its list was drawn for: Yesterday is another line's tomorrow
  bool unseen;

  public HelperWindow(float scale, bool installed) {
    k = scale;
    Text = "FCC label helper"; Font = new Font("Segoe UI", 10f); BackColor = Look.Back; ForeColor = Look.Text;
    AutoScaleMode = AutoScaleMode.None; FormBorderStyle = FormBorderStyle.FixedSingle; MaximizeBox = false; KeyPreview = true;
    StartPosition = FormStartPosition.Manual; ShowInTaskbar = true; ClientSize = new Size(N(580), N(404));
    using (var b = FccTray.Tag(N(32), "ready")) Icon = Icon.FromHandle(b.GetHicon());
    tag = new PictureBox { SizeMode = PictureBoxSizeMode.CenterImage, Bounds = R(14, 14, 48, 48) };
    head = new Label { Font = new Font("Segoe UI Semibold", 14f), AutoEllipsis = true, UseMnemonic = false, Bounds = R(70, 10, 496, 30) };
    detail = new Label { ForeColor = Look.Soft, UseMnemonic = false, Bounds = R(71, 40, 496, 24) };
    title = new Label { Text = "What it has been doing", Font = new Font("Segoe UI Semibold", 10f), ForeColor = Look.Title, Bounds = R(14, 76, 400, 22) };
    back = new Panel { BackColor = Look.List, BorderStyle = BorderStyle.FixedSingle, Bounds = R(14, 100, 552, 176) };
    list = new RichTextBox { ReadOnly = true, BorderStyle = BorderStyle.None, BackColor = Look.List, ForeColor = Look.Text, ScrollBars = RichTextBoxScrollBars.Vertical, DetectUrls = false,
      AccessibleName = "What it has been doing" };
    list.HandleCreated += delegate { Native.DarkBars(list.Handle); };
    back.Controls.Add(list);
    start = new CheckBox { Text = "Start when I log in", UseMnemonic = false, Bounds = R(16, 291, 200, 28) };
    start.CheckedChanged += delegate { if (!setting) FccTray.SetStart(start.Checked); };
    update = Look.Button("Update it", Look.Go, k); update.Click += delegate { FccTray.DoUpdate(); }; update.Visible = false;
    open = Look.Button("Open FCC", Look.Go, k); open.Click += delegate { FccTray.OpenFcc(); };
    quit = Look.Button("Quit\u2026", Look.Plain, k); quit.Click += delegate { FccTray.AskQuit(); };
    foot = new Label { ForeColor = Look.Soft, UseMnemonic = false, Text = "Closing this window doesn't stop it: it stays as the label icon by the clock."
      + (installed ? "\nAfter Quit, start it again from the Start menu: type FCC label helper." : "\nAfter Quit, start it again with FCC label helper.cmd, in its folder.") };
    Controls.AddRange(new Control[] { tag, head, detail, title, back, start, update, open, quit, foot });
    int i = 0; foreach (var c in new Control[] { back, start, update, open, quit }) c.TabIndex = i++;
    Place();
    KeyDown += delegate(object s, KeyEventArgs e) { if (e.KeyCode == Keys.Escape) { e.Handled = true; Close(); } };
    FormClosing += delegate(object s, FormClosingEventArgs e) { if (!Leaving && e.CloseReason == CloseReason.UserClosing) { e.Cancel = true; Hide(); } };
  }
  protected override void OnHandleCreated(EventArgs e) { base.OnHandleCreated(e); Native.DarkFrame(Handle); }

  int N(float v) { return (int)Math.Round(v * k); }
  Rectangle R(int x, int y, int w, int h) { return new Rectangle(N(x), N(y), N(w), N(h)); }

  // The words above the list take the lines they need, and the list the rest.
  void Place() {
    int right = ClientSize.Width - N(14), wide = right - N(71);
    int words = detail.Text.Length == 0 ? N(24) : Math.Min(N(96), Math.Max(N(24), Look.Height(detail.Text, detail.Font, wide) + N(2)));
    detail.SetBounds(N(71), N(40), wide, words);
    int y = N(40) + words + N(12);
    title.Top = y; back.SetBounds(N(14), y + N(24), right - N(14), N(276) - (y + N(24)));
    list.SetBounds(N(10), N(8), back.ClientSize.Width - N(14), back.ClientSize.Height - N(14));
    int x = right; foreach (var b in new[] { quit, open, update }) { if (b == update && !updateOn) continue; x -= b.Width; b.Location = new Point(x, N(288)); x -= N(10); }
    foot.SetBounds(N(14), N(340), right - N(14), N(52));
    ToTheEnd();
  }
  // The list on its last line, once it has taken its new size and words.
  void ToTheEnd() {
    if (!IsHandleCreated) return;
    BeginInvoke(new Action(delegate() {
      if (!list.IsHandleCreated) return;
      list.Refresh();
      Native.SendMessage(list.Handle, 0x115, new IntPtr(7), IntPtr.Zero);     // WM_VSCROLL, SB_BOTTOM
    }));
  }
  bool updateOn;

  public void Fill(string mood, string newHead, string newDetail, bool newer, FccTray.Line[] lines) {
    if (mood != moodShown) { var was = tag.Image; tag.Image = FccTray.Tag(N(44), mood); if (was != null) was.Dispose(); moodShown = mood; }
    head.Text = newHead; head.ForeColor = Look.Of(mood);
    if (detail.Text != newDetail || updateOn != newer) { detail.Text = newDetail; updateOn = newer; update.Visible = newer; Place(); }
    var today = DateTime.Today;
    if (day == today && lines.Length == shown.Length && (lines.Length == 0 || object.ReferenceEquals(lines[lines.Length - 1], shown[shown.Length - 1]))) return;
    shown = lines; day = today;
    list.SuspendLayout(); list.Clear();
    var on = DateTime.MinValue;
    foreach (var l in lines) {
      if (l.At.Date != on) {
        on = l.At.Date;
        if (on != today || list.TextLength > 0) Add(NewLine + (on == today ? "Today" : on == today.AddDays(-1) ? "Yesterday" : on.ToString("dddd, MMMM d", CultureInfo.CurrentCulture)), Look.Title);
      }
      Add(NewLine + l.At.ToString("t", CultureInfo.CurrentCulture) + "   ", Look.Time); Add(l.Words, l.Warn ? Look.Warn : Look.Text);
    }
    ToTheEnd(); list.ResumeLayout();
  }
  string NewLine { get { return list.TextLength > 0 ? "\n" : ""; } }
  void Add(string words, Color c) { list.SelectionStart = list.TextLength; list.SelectionLength = 0; list.SelectionColor = c; list.AppendText(words); }

  public void SetStart(bool on) { setting = true; start.Checked = on; setting = false; }

  public void Open(bool outOfView) {
    unseen = outOfView;
    if (unseen) { ShowInTaskbar = false; Opacity = 0; Location = new Point(0, 0); }      // drawn, seen by nobody, and no click lands on it
    else if (!Visible) { var a = Screen.FromPoint(Cursor.Position).WorkingArea; Location = new Point(Math.Max(a.Left, a.Right - Width - N(16)), Math.Max(a.Top, a.Bottom - Height - N(16))); }
    Show(); ToTheEnd();
    if (unseen) return;
    if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
    Activate(); Native.SetForegroundWindow(Handle);
    TopMost = true; TopMost = false;      // Windows may refuse the foreground to a program just started: on top all the same
  }
  protected override bool ShowWithoutActivation { get { return unseen; } }
  protected override CreateParams CreateParams {
    get { var p = base.CreateParams; if (FccTray.Unseen) p.ExStyle |= 0x20 | 0x80 | 0x08000000; return p; }      // through to what is under it, no task, never active
  }

  public string Describe() {
    var b = new StringBuilder();
    b.Append("head=" + head.Text + "\ndetail=" + detail.Text + "\nstart=" + (start.Checked ? "on" : "off") + "\nupdate=" + (updateOn ? "yes" : "no") + "\n");
    foreach (var l in list.Text.Split('\n')) if (l.Trim().Length > 0) b.Append("line=" + l.Trim() + "\n");
    b.Append("foot=" + foot.Text.Replace("\n", " ") + "\n");
    return b.ToString();
  }
}

// A question, or words to read, in the helper's own look. The answers read left to right; the one at
// `keyboard` has the keyboard, and Escape or the window's X means the one at `leave`.
public class Question : Form {
  int answer;
  static Question open;                       // the one on the screen: a second waits for its answer
  // The tests' answers, in order (FCC_LABEL_HELPER_ANSWERS, one | between two), and what was asked.
  static readonly Queue<string> scripted = new Queue<string>(FccTray.Unseen ? (Environment.GetEnvironmentVariable("FCC_LABEL_HELPER_ANSWERS") ?? "").Split(new[] { '|' }, StringSplitOptions.RemoveEmptyEntries) : new string[0]);
  public static readonly List<string> Asked = new List<string>();

  Question(string title, string words, string[] answers, int keyboard, int leave, float k) {
    answer = leave;
    Text = "FCC label helper"; Font = new Font("Segoe UI", 10f); BackColor = Look.Back; ForeColor = Look.Text; AutoScaleMode = AutoScaleMode.None;
    FormBorderStyle = FormBorderStyle.FixedDialog; MaximizeBox = false; MinimizeBox = false; KeyPreview = true; TopMost = true; ShowInTaskbar = true;
    using (var b = FccTray.Tag((int)(32 * k), "ready")) Icon = Icon.FromHandle(b.GetHicon());
    int pad = (int)(18 * k), wide = (int)(440 * k);
    var bs = new List<Button>(); int row = 0;
    for (int i = 0; i < answers.Length; i++) {
      int n = i; var b = Look.Button(answers[i], i == leave ? Look.Plain : Look.Go, k);
      b.Click += delegate { answer = n; Close(); };
      bs.Add(b); row += b.Width + (i > 0 ? (int)(10 * k) : 0);
    }
    wide = Math.Max(wide, row);
    var t = new Label { Text = title, Font = new Font("Segoe UI Semibold", 13f), ForeColor = Look.Title, UseMnemonic = false };
    t.SetBounds(pad, pad, wide, Look.Height(title, t.Font, wide) + (int)(4 * k));
    var w = new Label { Text = words, UseMnemonic = false }; w.SetBounds(pad, t.Bottom + (int)(8 * k), wide, Look.Height(words, Font, wide) + (int)(6 * k));
    Controls.Add(t); Controls.Add(w);
    int x = pad + wide - row, y = w.Bottom + (int)(16 * k);
    foreach (var b in bs) { b.Location = new Point(x, y); x += b.Width + (int)(10 * k); Controls.Add(b); }
    ClientSize = new Size(wide + 2 * pad, y + (int)(34 * k) + pad);
    ActiveControl = bs[Math.Max(0, Math.Min(keyboard, bs.Count - 1))];
    KeyDown += delegate(object s, KeyEventArgs e) { if (e.KeyCode == Keys.Escape) { e.Handled = true; answer = leave; Close(); } };
  }
  protected override void OnHandleCreated(EventArgs e) { base.OnHandleCreated(e); Native.DarkFrame(Handle); }

  public static void Script(params string[] answers) { foreach (var a in answers) scripted.Enqueue(a); }

  public static int Ask(Form over, string title, string words, string[] answers, int keyboard, int leave, float k) {
    Asked.Add(title + "\n" + words + "\n" + string.Join(" / ", answers));
    FccTray.TestNote(Asked[Asked.Count - 1]);
    if (scripted.Count > 0) return Array.IndexOf(answers, scripted.Dequeue());
    if (FccTray.Unseen) return leave;
    if (open != null) { open.Activate(); return leave; }
    using (var q = open = new Question(title, words, answers, keyboard, leave, k)) {
      bool on = over != null && !over.IsDisposed && over.Visible;
      q.StartPosition = on ? FormStartPosition.CenterParent : FormStartPosition.CenterScreen;
      try { if (on) q.ShowDialog(over); else q.ShowDialog(); } finally { open = null; }
      return q.answer;
    }
  }
  public static void Tell(Form over, string title, string words, float k) { Ask(over, title, words, new[] { "OK" }, 0, 0, k); }

  // For the set-up script, which has no icon of its own: asks on the thread that calls it.
  public static int Alone(string title, string words, string[] answers, int keyboard, int leave) {
    Native.SystemDpi(); Application.EnableVisualStyles();
    float k; using (var g = Graphics.FromHwnd(IntPtr.Zero)) k = g.DpiX / 96f;
    return Ask(null, title, words, answers, keyboard, leave, k);
  }
}

class DarkMenu : ToolStripProfessionalRenderer {
  class Dark : ProfessionalColorTable {
    public override Color MenuItemSelected { get { return Look.Lit; } }
    public override Color MenuItemBorder { get { return Look.Lit; } }
    public override Color MenuBorder { get { return Look.Edge; } }
    public override Color ToolStripDropDownBackground { get { return Look.Panel; } }
    public override Color ImageMarginGradientBegin { get { return Look.Panel; } }
    public override Color ImageMarginGradientMiddle { get { return Look.Panel; } }
    public override Color ImageMarginGradientEnd { get { return Look.Panel; } }
    public override Color SeparatorDark { get { return Look.Plain; } }
    public override Color SeparatorLight { get { return Look.Panel; } }
  }
  public DarkMenu() : base(new Dark()) { RoundedEdges = false; }
  protected override void OnRenderItemText(ToolStripItemTextRenderEventArgs e) {
    var t = e.Item.Tag as string;
    e.TextColor = t == "state" ? Look.Good : t == "off" ? Look.Soft : t == "warn" ? Look.Warn : t == "name" ? Look.Now : Look.Text;
    base.OnRenderItemText(e);
  }
  protected override void OnRenderItemCheck(ToolStripItemImageRenderEventArgs e) {
    var r = e.ImageRectangle; float u = Math.Min(r.Width, r.Height) / 16f;
    e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
    using (var p = new Pen(Look.Text, 2f * u)) e.Graphics.DrawLines(p, new[] { new PointF(r.X + 3 * u, r.Y + 8 * u), new PointF(r.X + 7 * u, r.Y + 12 * u), new PointF(r.X + 13 * u, r.Y + 4 * u) });
  }
}

[ComImport, Guid("00021401-0000-0000-C000-000000000046")] class ShellLink { }
[ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("000214F9-0000-0000-C000-000000000046")]
interface IShellLinkW {
  void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder path, int most, IntPtr found, uint flags);
  void GetIDList(out IntPtr list); void SetIDList(IntPtr list);
  void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder words, int most); void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string words);
  void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder dir, int most); void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string dir);
  void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder words, int most); void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string words);
  void GetHotkey(out short key); void SetHotkey(short key); void GetShowCmd(out int show); void SetShowCmd(int show);
  void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder path, int most, out int index); void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string path, int index);
  void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string path, uint reserved); void Resolve(IntPtr window, uint flags); void SetPath([MarshalAs(UnmanagedType.LPWStr)] string path);
}

[ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")]
interface IPropertyStore {
  void GetCount(out uint n); void GetAt(uint i, out PropertyKey key);
  void GetValue(ref PropertyKey key, out PropVariant value); void SetValue(ref PropertyKey key, ref PropVariant value); void Commit();
}
[StructLayout(LayoutKind.Sequential, Pack = 4)] struct PropertyKey { public Guid Set; public uint Id; }
[StructLayout(LayoutKind.Sequential)] struct PropVariant { public ushort Kind, A, B, C; public IntPtr Words, More; }

static class Native {
  [DllImport("user32.dll")] static extern IntPtr SetThreadDpiAwarenessContext(IntPtr c);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, int m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool AllowSetForegroundWindow(int pid);
  [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
  [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)] public static extern void SetCurrentProcessExplicitAppUserModelID(string id);
  [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr h, int attr, ref int v, int size);
  [DllImport("dwmapi.dll")] static extern int DwmGetWindowAttribute(IntPtr h, int attr, out RECT r, int size);
  [DllImport("uxtheme.dll", CharSet = CharSet.Unicode)] static extern int SetWindowTheme(IntPtr h, string app, string ids);
  [StructLayout(LayoutKind.Sequential)] struct RECT { public int L, T, R, B; }

  // Sharp at the screen's own scale: PowerShell itself would have Windows stretch its windows.
  public static void SystemDpi() { try { SetThreadDpiAwarenessContext(new IntPtr(-2)); } catch (Exception) { } }
  public static void DarkFrame(IntPtr h) { int on = 1; try { DwmSetWindowAttribute(h, 20, ref on, 4); } catch (Exception) { } }
  public static void DarkBars(IntPtr h) { try { SetWindowTheme(h, "DarkMode_Explorer", null); } catch (Exception) { } }

  // A window as Windows draws it, its frame included, wherever it is (the tests' pictures).
  public static Bitmap Shot(Form f) {
    RECT r; DwmGetWindowAttribute(f.Handle, 9, out r, 16);
    using (var full = new Bitmap(f.Width, f.Height)) {
      using (var g = Graphics.FromImage(full)) { IntPtr dc = g.GetHdc(); PrintWindow(f.Handle, dc, 2); g.ReleaseHdc(dc); }
      return full.Clone(new Rectangle(r.L - f.Left, r.T - f.Top, r.R - r.L, r.B - r.T), full.PixelFormat);
    }
  }
}
