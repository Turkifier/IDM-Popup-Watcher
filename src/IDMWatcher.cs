using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace IDMWatcher
{
    public enum PopupKind
    {
        Ignore = 0,
        PricingModal = 1,
        TrialReminder = 2,
        ExpiredAlert = 3
    }

    public enum ActionMode
    {
        Close = 0,
        Hide = 1
    }

    public sealed class ChildInfo
    {
        public int Id;
        public string ControlClass;
        public string Text;
        public IntPtr Hwnd;
    }

    public sealed class WindowInfo
    {
        public IntPtr Hwnd;
        public string ProcessName;
        public string Title;
        public string WindowClass;
        public List<ChildInfo> Children = new List<ChildInfo>();
    }

    public sealed class PopupMatch
    {
        public PopupKind Kind;
        public ChildInfo ActionButton;

        public static string KindName(PopupKind kind)
        {
            switch (kind)
            {
                case PopupKind.PricingModal:
                    return "PRICING_MODAL";
                case PopupKind.TrialReminder:
                    return "TRIAL_REMINDER";
                case PopupKind.ExpiredAlert:
                    return "EXPIRED_ALERT";
                default:
                    return "IGNORE";
            }
        }
    }

    /// <summary>
    /// Pure matching rules grounded in fixtures/idm_popups_captured.json and GEMINI.md.
    /// </summary>
    public static class PopupRuleEngine
    {
        public const string DialogClass = "#32770";
        public const string IeServerClass = "Internet Explorer_Server";
        public const string TitlePrefix = "Internet Download Manager";
        public const string ReminderText = "days left to use Internet Download Manager";
        public const string ExpiredTextA = "Trial period is over";
        public const string ExpiredTextB = "has not been registered for 30 days";
        public const int ReminderNoButtonId = 7;
        public const int ExpiredOkButtonId = 2;
        public const int ExpiredOkFallbackButtonId = 1;

        public static bool IsIdmProcess(string processName)
        {
            return processName != null && processName.StartsWith("IDM", StringComparison.OrdinalIgnoreCase);
        }

        public static PopupMatch Evaluate(WindowInfo window)
        {
            if (window == null || !IsIdmProcess(window.ProcessName))
            {
                return IgnoreMatch();
            }

            if (!string.Equals(window.WindowClass, DialogClass, StringComparison.Ordinal))
            {
                return IgnoreMatch();
            }

            List<ChildInfo> children = window.Children;
            if (children == null)
            {
                return IgnoreMatch();
            }

            if (string.IsNullOrEmpty(window.Title))
            {
                if (HasChildWithClass(children, IeServerClass))
                {
                    PopupMatch pricing = new PopupMatch();
                    pricing.Kind = PopupKind.PricingModal;
                    return pricing;
                }
                return IgnoreMatch();
            }

            if (!window.Title.StartsWith(TitlePrefix, StringComparison.Ordinal))
            {
                return IgnoreMatch();
            }

            if (HasStaticContaining(children, ReminderText))
            {
                ChildInfo noButton = FindButtonById(children, ReminderNoButtonId);
                if (noButton != null)
                {
                    PopupMatch reminder = new PopupMatch();
                    reminder.Kind = PopupKind.TrialReminder;
                    reminder.ActionButton = noButton;
                    return reminder;
                }
            }

            if (HasStaticContaining(children, ExpiredTextA) || HasStaticContaining(children, ExpiredTextB))
            {
                ChildInfo okButton = FindButtonById(children, ExpiredOkButtonId);
                if (okButton == null)
                {
                    okButton = FindButtonById(children, ExpiredOkFallbackButtonId);
                }
                if (okButton != null)
                {
                    PopupMatch expired = new PopupMatch();
                    expired.Kind = PopupKind.ExpiredAlert;
                    expired.ActionButton = okButton;
                    return expired;
                }
            }

            return IgnoreMatch();
        }

        private static PopupMatch IgnoreMatch()
        {
            PopupMatch match = new PopupMatch();
            match.Kind = PopupKind.Ignore;
            return match;
        }

        private static bool HasChildWithClass(List<ChildInfo> children, string controlClass)
        {
            for (int i = 0; i < children.Count; i++)
            {
                ChildInfo child = children[i];
                if (child != null && string.Equals(child.ControlClass, controlClass, StringComparison.Ordinal))
                {
                    return true;
                }
            }
            return false;
        }

        private static bool HasStaticContaining(List<ChildInfo> children, string needle)
        {
            for (int i = 0; i < children.Count; i++)
            {
                ChildInfo child = children[i];
                if (child != null &&
                    string.Equals(child.ControlClass, "Static", StringComparison.Ordinal) &&
                    ContainsText(child.Text, needle))
                {
                    return true;
                }
            }
            return false;
        }

        private static ChildInfo FindButtonById(List<ChildInfo> children, int buttonId)
        {
            for (int i = 0; i < children.Count; i++)
            {
                ChildInfo child = children[i];
                if (child != null &&
                    string.Equals(child.ControlClass, "Button", StringComparison.Ordinal) &&
                    child.Id == buttonId)
                {
                    return child;
                }
            }
            return null;
        }

        private static bool ContainsText(string haystack, string needle)
        {
            return haystack != null &&
                needle != null &&
                haystack.IndexOf(needle, StringComparison.OrdinalIgnoreCase) >= 0;
        }
    }

    public sealed class WatcherOptions
    {
        public ActionMode Mode = ActionMode.Close;
        public bool DryRun;

        public static bool TryParse(string[] args, out WatcherOptions options, out string error)
        {
            options = new WatcherOptions();
            error = null;

            if (args == null || args.Length == 0)
            {
                return true;
            }

            for (int i = 0; i < args.Length; i++)
            {
                string arg = args[i];
                if (string.IsNullOrEmpty(arg))
                {
                    continue;
                }

                if (string.Equals(arg, "--dry-run", StringComparison.Ordinal))
                {
                    options.DryRun = true;
                }
                else if (arg.StartsWith("--mode=", StringComparison.Ordinal))
                {
                    string modeValue = arg.Substring("--mode=".Length);
                    if (string.Equals(modeValue, "close", StringComparison.OrdinalIgnoreCase))
                    {
                        options.Mode = ActionMode.Close;
                    }
                    else if (string.Equals(modeValue, "hide", StringComparison.OrdinalIgnoreCase))
                    {
                        options.Mode = ActionMode.Hide;
                    }
                    else
                    {
                        error = string.Format(CultureInfo.InvariantCulture, "Unsupported mode value: '{0}'. Expected 'close' or 'hide'.", modeValue);
                        return false;
                    }
                }
                else
                {
                    error = string.Format(CultureInfo.InvariantCulture, "Unknown argument: '{0}'. Supported flags: --mode=close, --mode=hide, --dry-run.", arg);
                    return false;
                }
            }

            return true;
        }
    }

    public sealed class ActionDebouncer
    {
        public const int CooldownMs = 500;
        private const int PruneAgeSeconds = 60;
        private const int PruneThreshold = 64;

        private readonly Dictionary<IntPtr, DateTime> _lastActionUtc = new Dictionary<IntPtr, DateTime>();

        public bool IsCoolingDown(IntPtr hwnd, DateTime nowUtc)
        {
            DateTime lastUtc;
            if (!_lastActionUtc.TryGetValue(hwnd, out lastUtc))
            {
                return false;
            }

            double elapsedMs = (nowUtc - lastUtc).TotalMilliseconds;
            return elapsedMs >= 0 && elapsedMs < CooldownMs;
        }

        public void Record(IntPtr hwnd, DateTime nowUtc)
        {
            _lastActionUtc[hwnd] = nowUtc;
            if (_lastActionUtc.Count <= PruneThreshold)
            {
                return;
            }

            List<IntPtr> stale = new List<IntPtr>();
            foreach (KeyValuePair<IntPtr, DateTime> pair in _lastActionUtc)
            {
                if ((nowUtc - pair.Value).TotalSeconds > PruneAgeSeconds)
                {
                    stale.Add(pair.Key);
                }
            }

            for (int i = 0; i < stale.Count; i++)
            {
                _lastActionUtc.Remove(stale[i]);
            }
        }
    }

    public static class FileLogger
    {
        private static readonly object s_lock = new object();
        private static readonly string s_logPath = Path.Combine(Path.GetTempPath(), "IDMWatcher.log");

        public static string LogPath
        {
            get { return s_logPath; }
        }

        public static void Info(string message)
        {
            Write("INFO", message);
        }

        public static void Warn(string message)
        {
            Write("WARN", message);
        }

        public static void Error(string message)
        {
            Write("ERROR", message);
        }

        private static void Write(string level, string message)
        {
            string line = string.Format(
                CultureInfo.InvariantCulture,
                "{0:yyyy-MM-dd HH:mm:ss.fff} [{1}] {2}",
                DateTime.Now,
                level,
                message ?? string.Empty);

            lock (s_lock)
            {
                try
                {
                    File.AppendAllText(s_logPath, line + Environment.NewLine, Encoding.UTF8);
                }
                catch (IOException)
                {
                }
                catch (UnauthorizedAccessException)
                {
                }
            }
        }
    }

    internal static class NativeMethods
    {
        internal const uint EVENT_OBJECT_SHOW = 0x8002;
        internal const uint EVENT_OBJECT_NAMECHANGE = 0x800C;
        internal const uint WINEVENT_OUTOFCONTEXT = 0x0000;
        internal const uint WINEVENT_SKIPOWNPROCESS = 0x0002;

        internal const int OBJID_WINDOW = 0;
        internal const int CHILDID_SELF = 0;
        internal const uint GA_ROOT = 2;

        internal const uint WM_CLOSE = 0x0010;
        internal const uint WM_COMMAND = 0x0111;
        internal const uint WM_GETTEXT = 0x000D;
        internal const int SW_HIDE = 0;
        internal const uint SMTO_ABORTIFHUNG = 0x0002;

        internal delegate void WinEventDelegate(
            IntPtr hWinEventHook,
            uint eventType,
            IntPtr hwnd,
            int idObject,
            int idChild,
            uint dwEventThread,
            uint dwmsEventTime);

        internal delegate bool EnumWindowsProc(IntPtr hwnd, IntPtr lParam);

        [DllImport("user32.dll", SetLastError = true)]
        internal static extern IntPtr SetWinEventHook(
            uint eventMin,
            uint eventMax,
            IntPtr hmodWinEventProc,
            WinEventDelegate lpfnWinEventProc,
            uint idProcess,
            uint idThread,
            uint dwFlags);

        [DllImport("user32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool UnhookWinEvent(IntPtr hWinEventHook);

        [DllImport("user32.dll", SetLastError = true)]
        internal static extern IntPtr GetAncestor(IntPtr hwnd, uint gaFlags);

        [DllImport("user32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);

        [DllImport("user32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool EnumChildWindows(IntPtr hWndParent, EnumWindowsProc lpEnumFunc, IntPtr lParam);

        [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        internal static extern int GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);

        [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        internal static extern int GetWindowText(IntPtr hWnd, StringBuilder lpString, int nMaxCount);

        [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        internal static extern int GetWindowTextLength(IntPtr hWnd);

        [DllImport("user32.dll", SetLastError = true)]
        internal static extern int GetDlgCtrlID(IntPtr hwndCtl);

        [DllImport("user32.dll", SetLastError = true)]
        internal static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);

        [DllImport("user32.dll")]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool IsWindow(IntPtr hWnd);

        [DllImport("user32.dll")]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool IsWindowVisible(IntPtr hWnd);

        [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool PostMessage(IntPtr hWnd, uint msg, IntPtr wParam, IntPtr lParam);

        [DllImport("user32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        internal static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

        [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        internal static extern IntPtr SendMessageTimeout(
            IntPtr hWnd,
            uint msg,
            IntPtr wParam,
            StringBuilder lParam,
            uint fuFlags,
            uint uTimeout,
            out IntPtr lpdwResult);
    }

    public sealed class ActionExecutor
    {
        private const int PricingModalFallbackDelayMs = 300;
        private const int PricingModalCancelCommandId = 2;

        private readonly WatcherOptions _options;

        public ActionExecutor(WatcherOptions options)
        {
            _options = options ?? new WatcherOptions();
        }

        public void Execute(WindowInfo window, PopupMatch match, string source)
        {
            if (window == null || match == null || match.Kind == PopupKind.Ignore)
            {
                return;
            }

            string kindName = PopupMatch.KindName(match.Kind);
            string modeName = _options.Mode == ActionMode.Hide ? "hide" : "close";
            string hwndHex = FormatHwnd(window.Hwnd);

            if (_options.DryRun)
            {
                string buttonNote = match.ActionButton != null
                    ? string.Format(CultureInfo.InvariantCulture, " buttonId={0}", match.ActionButton.Id)
                    : string.Empty;
                FileLogger.Info(string.Format(
                    CultureInfo.InvariantCulture,
                    "[DRY-RUN] would handle kind={0} mode={1} source={2} hwnd={3} process={4} title=\"{5}\"{6}",
                    kindName,
                    modeName,
                    source,
                    hwndHex,
                    window.ProcessName ?? string.Empty,
                    window.Title ?? string.Empty,
                    buttonNote));
                return;
            }

            if (_options.Mode == ActionMode.Hide)
            {
                bool hidden = NativeMethods.ShowWindow(window.Hwnd, NativeMethods.SW_HIDE);
                LogAction(kindName, modeName, source, hwndHex, window, "ShowWindow(SW_HIDE)", hidden);
                return;
            }

            if (match.Kind == PopupKind.PricingModal)
            {
                bool closed = NativeMethods.PostMessage(window.Hwnd, NativeMethods.WM_CLOSE, IntPtr.Zero, IntPtr.Zero);
                LogAction(kindName, modeName, source, hwndHex, window, "PostMessage(WM_CLOSE)", closed);
                SchedulePricingFallback(window.Hwnd, window.ProcessName, window.Title, source);
                return;
            }

            if (match.ActionButton == null)
            {
                FileLogger.Warn(string.Format(
                    CultureInfo.InvariantCulture,
                    "ACTION skipped kind={0} mode={1} source={2} hwnd={3}: missing ActionButton",
                    kindName,
                    modeName,
                    source,
                    hwndHex));
                return;
            }

            int buttonId = match.ActionButton.Id;
            IntPtr buttonHwnd = match.ActionButton.Hwnd;
            bool posted = NativeMethods.PostMessage(
                window.Hwnd,
                NativeMethods.WM_COMMAND,
                (IntPtr)buttonId,
                buttonHwnd);

            string callDesc = string.Format(
                CultureInfo.InvariantCulture,
                "PostMessage(WM_COMMAND, {0}, {1})",
                buttonId,
                FormatHwnd(buttonHwnd));
            LogAction(kindName, modeName, source, hwndHex, window, callDesc, posted);
        }

        private static void SchedulePricingFallback(IntPtr rootHwnd, string processName, string title, string source)
        {
            System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
            timer.Interval = PricingModalFallbackDelayMs;
            timer.Tick += delegate(object sender, EventArgs e)
            {
                timer.Stop();
                timer.Dispose();

                if (NativeMethods.IsWindow(rootHwnd) && NativeMethods.IsWindowVisible(rootHwnd))
                {
                    bool fallbackOk = NativeMethods.PostMessage(
                        rootHwnd,
                        NativeMethods.WM_COMMAND,
                        (IntPtr)PricingModalCancelCommandId,
                        IntPtr.Zero);
                    FileLogger.Info(string.Format(
                        CultureInfo.InvariantCulture,
                        "ACTION kind=PRICING_MODAL mode=close dryRun=False source={0} hwnd={1} process={2} title=\"{3}\" -> PostMessage(WM_COMMAND, 2, fallback) ok={4}",
                        source,
                        FormatHwnd(rootHwnd),
                        processName ?? string.Empty,
                        title ?? string.Empty,
                        fallbackOk));
                }
            };
            timer.Start();
        }

        private void LogAction(
            string kindName,
            string modeName,
            string source,
            string hwndHex,
            WindowInfo window,
            string callDesc,
            bool ok)
        {
            FileLogger.Info(string.Format(
                CultureInfo.InvariantCulture,
                "ACTION kind={0} mode={1} dryRun={2} source={3} hwnd={4} process={5} title=\"{6}\" -> {7} ok={8}",
                kindName,
                modeName,
                _options.DryRun,
                source,
                hwndHex,
                window.ProcessName ?? string.Empty,
                window.Title ?? string.Empty,
                callDesc,
                ok));
        }

        private static string FormatHwnd(IntPtr hwnd)
        {
            return "0x" + hwnd.ToInt64().ToString("X8", CultureInfo.InvariantCulture);
        }
    }

    public sealed class WinEventWatcher : IDisposable
    {
        private const int ChildTextBufferChars = 1024;
        private const uint ChildTextTimeoutMs = 200;

        // Static field keeps the callback delegate rooted for the process lifetime so GC cannot collect it.
        private static NativeMethods.WinEventDelegate s_winEventProc;

        private readonly ActionDebouncer _debouncer;
        private readonly ActionExecutor _executor;
        private readonly EventHandler _appExitHandler;
        private IntPtr _showHook;
        private IntPtr _nameChangeHook;
        private bool _disposed;

        public WinEventWatcher(WatcherOptions options)
        {
            _debouncer = new ActionDebouncer();
            _executor = new ActionExecutor(options);
            s_winEventProc = new NativeMethods.WinEventDelegate(OnWinEvent);
            _appExitHandler = delegate(object sender, EventArgs e)
            {
                Dispose();
            };
            Application.ApplicationExit += _appExitHandler;
        }

        public void Start()
        {
            uint flags = NativeMethods.WINEVENT_OUTOFCONTEXT | NativeMethods.WINEVENT_SKIPOWNPROCESS;
            _showHook = NativeMethods.SetWinEventHook(
                NativeMethods.EVENT_OBJECT_SHOW,
                NativeMethods.EVENT_OBJECT_SHOW,
                IntPtr.Zero,
                s_winEventProc,
                0,
                0,
                flags);
            if (_showHook == IntPtr.Zero)
            {
                FileLogger.Error(string.Format(
                    CultureInfo.InvariantCulture,
                    "SetWinEventHook(EVENT_OBJECT_SHOW) failed with Win32 error {0}.",
                    Marshal.GetLastWin32Error()));
            }

            _nameChangeHook = NativeMethods.SetWinEventHook(
                NativeMethods.EVENT_OBJECT_NAMECHANGE,
                NativeMethods.EVENT_OBJECT_NAMECHANGE,
                IntPtr.Zero,
                s_winEventProc,
                0,
                0,
                flags);
            if (_nameChangeHook == IntPtr.Zero)
            {
                FileLogger.Error(string.Format(
                    CultureInfo.InvariantCulture,
                    "SetWinEventHook(EVENT_OBJECT_NAMECHANGE) failed with Win32 error {0}.",
                    Marshal.GetLastWin32Error()));
            }

            InitialScan();
        }

        public void InitialScan()
        {
            NativeMethods.EnumWindowsProc callback = delegate(IntPtr hwnd, IntPtr lParam)
            {
                try
                {
                    InspectAndAct(hwnd, "startup-scan");
                }
                catch (Exception ex)
                {
                    FileLogger.Error(string.Format(CultureInfo.InvariantCulture, "startup-scan error: {0}", ex.Message));
                }
                return true;
            };

            NativeMethods.EnumWindows(callback, IntPtr.Zero);
            GC.KeepAlive(callback);
        }

        private void OnWinEvent(
            IntPtr hWinEventHook,
            uint eventType,
            IntPtr hwnd,
            int idObject,
            int idChild,
            uint dwEventThread,
            uint dwmsEventTime)
        {
            try
            {
                if (hwnd == IntPtr.Zero ||
                    idObject != NativeMethods.OBJID_WINDOW ||
                    idChild != NativeMethods.CHILDID_SELF)
                {
                    return;
                }

                // Resolve child events (e.g. late-initializing Internet Explorer_Server) to top-level dialog.
                IntPtr root = NativeMethods.GetAncestor(hwnd, NativeMethods.GA_ROOT);
                if (root == IntPtr.Zero)
                {
                    root = hwnd;
                }

                string source = eventType == NativeMethods.EVENT_OBJECT_NAMECHANGE
                    ? "EVENT_OBJECT_NAMECHANGE"
                    : "EVENT_OBJECT_SHOW";
                InspectAndAct(root, source);
            }
            catch (Exception ex)
            {
                FileLogger.Error(string.Format(CultureInfo.InvariantCulture, "OnWinEvent error: {0}", ex.Message));
            }
        }

        private void InspectAndAct(IntPtr root, string source)
        {
            if (root == IntPtr.Zero ||
                !NativeMethods.IsWindow(root) ||
                !NativeMethods.IsWindowVisible(root))
            {
                return;
            }

            DateTime nowUtc = DateTime.UtcNow;
            if (_debouncer.IsCoolingDown(root, nowUtc))
            {
                return;
            }

            string windowClass = GetClassNameSafe(root);
            if (!string.Equals(windowClass, PopupRuleEngine.DialogClass, StringComparison.Ordinal))
            {
                return;
            }

            string processName = GetProcessNameSafe(root);
            if (!PopupRuleEngine.IsIdmProcess(processName))
            {
                return;
            }

            WindowInfo info = new WindowInfo();
            info.Hwnd = root;
            info.ProcessName = processName;
            info.WindowClass = windowClass;
            info.Title = GetWindowTextSafe(root);
            CollectChildren(root, info.Children);

            PopupMatch match = PopupRuleEngine.Evaluate(info);
            if (match.Kind != PopupKind.Ignore)
            {
                _executor.Execute(info, match, source);
                _debouncer.Record(root, DateTime.UtcNow);
            }
        }

        private static string GetProcessNameSafe(IntPtr hwnd)
        {
            uint pid;
            NativeMethods.GetWindowThreadProcessId(hwnd, out pid);
            if (pid == 0)
            {
                return null;
            }

            try
            {
                using (Process process = Process.GetProcessById((int)pid))
                {
                    return process.ProcessName;
                }
            }
            catch (ArgumentException)
            {
                return null;
            }
            catch (InvalidOperationException)
            {
                return null;
            }
        }

        private static string GetClassNameSafe(IntPtr hwnd)
        {
            StringBuilder sb = new StringBuilder(256);
            int len = NativeMethods.GetClassName(hwnd, sb, sb.Capacity);
            return len > 0 ? sb.ToString() : string.Empty;
        }

        private static string GetWindowTextSafe(IntPtr hwnd)
        {
            int length = NativeMethods.GetWindowTextLength(hwnd);
            if (length <= 0)
            {
                return string.Empty;
            }

            StringBuilder sb = new StringBuilder(length + 1);
            int copied = NativeMethods.GetWindowText(hwnd, sb, sb.Capacity);
            return copied > 0 ? sb.ToString() : string.Empty;
        }

        private static void CollectChildren(IntPtr rootHwnd, List<ChildInfo> children)
        {
            NativeMethods.EnumWindowsProc childCallback = delegate(IntPtr childHwnd, IntPtr lParam)
            {
                ChildInfo child = new ChildInfo();
                child.Hwnd = childHwnd;
                child.ControlClass = GetClassNameSafe(childHwnd);
                child.Id = NativeMethods.GetDlgCtrlID(childHwnd);
                if (string.Equals(child.ControlClass, "Static", StringComparison.Ordinal) ||
                    string.Equals(child.ControlClass, "Button", StringComparison.Ordinal))
                {
                    child.Text = GetControlTextSafe(childHwnd);
                }
                else
                {
                    child.Text = string.Empty;
                }
                children.Add(child);
                return true;
            };

            NativeMethods.EnumChildWindows(rootHwnd, childCallback, IntPtr.Zero);
            GC.KeepAlive(childCallback);
        }

        private static string GetControlTextSafe(IntPtr hwnd)
        {
            StringBuilder sb = new StringBuilder(ChildTextBufferChars);
            IntPtr result;
            IntPtr ok = NativeMethods.SendMessageTimeout(
                hwnd,
                NativeMethods.WM_GETTEXT,
                (IntPtr)sb.Capacity,
                sb,
                NativeMethods.SMTO_ABORTIFHUNG,
                ChildTextTimeoutMs,
                out result);

            if (ok == IntPtr.Zero)
            {
                return string.Empty;
            }
            return sb.ToString();
        }

        public void Dispose()
        {
            if (_disposed)
            {
                return;
            }
            _disposed = true;

            Application.ApplicationExit -= _appExitHandler;

            if (_showHook != IntPtr.Zero)
            {
                NativeMethods.UnhookWinEvent(_showHook);
                _showHook = IntPtr.Zero;
            }

            if (_nameChangeHook != IntPtr.Zero)
            {
                NativeMethods.UnhookWinEvent(_nameChangeHook);
                _nameChangeHook = IntPtr.Zero;
            }
        }
    }

    internal static class Program
    {
        private static Mutex s_mutex;

        [STAThread]
        private static int Main(string[] args)
        {
            bool createdNew;
            s_mutex = new Mutex(true, "Local\\IDMWatcher_SingleInstance", out createdNew);
            if (!createdNew)
            {
                FileLogger.Info("Another instance is running; exiting.");
                return 0;
            }

            try
            {
                WatcherOptions options;
                string error;
                if (!WatcherOptions.TryParse(args, out options, out error))
                {
                    FileLogger.Error(error);
                    return 2;
                }

                string modeName = options.Mode == ActionMode.Hide ? "hide" : "close";
                FileLogger.Info(string.Format(
                    CultureInfo.InvariantCulture,
                    "Started mode={0} dryRun={1} logPath={2}",
                    modeName,
                    options.DryRun,
                    FileLogger.LogPath));

                using (WinEventWatcher watcher = new WinEventWatcher(options))
                {
                    watcher.Start();
                    Application.Run();
                }

                return 0;
            }
            finally
            {
                try
                {
                    s_mutex.ReleaseMutex();
                }
                catch (ApplicationException)
                {
                }
                s_mutex.Close();
            }
        }
    }
}
