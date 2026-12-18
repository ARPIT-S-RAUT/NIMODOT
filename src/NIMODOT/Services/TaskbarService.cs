using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Text;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace NIMODOT.Services;

public class RunningWindowItem
{
    public IntPtr Handle { get; set; }
    public uint ProcessId { get; set; }
    public string Title { get; set; } = "";
    public string ProcessName { get; set; } = "";
    public bool IsActive { get; set; }
    public bool IsMinimized { get; set; }
    public ImageSource? Icon { get; set; }
}

public class TaskbarService : IDisposable
{
    private readonly Dictionary<IntPtr, ImageSource?> _iconCache = new();
    private bool _nativeHiddenByUs;
    private readonly uint _ownPid = (uint)Environment.ProcessId;

    public bool IsNativeTaskbarHidden => _nativeHiddenByUs;

    public void SetNativeTaskbarHidden(bool hide)
    {
        try
        {
            var tray = NativeMethods.FindWindow("Shell_TrayWnd", null);
            var startBtn = NativeMethods.FindWindow("Button", "Start");
            var secondaryTray = NativeMethods.FindWindow("Shell_SecondaryTrayWnd", null);

            int cmd = hide ? NativeMethods.SW_HIDE : NativeMethods.SW_SHOW;

            if (tray != IntPtr.Zero) NativeMethods.ShowWindow(tray, cmd);
            if (startBtn != IntPtr.Zero) NativeMethods.ShowWindow(startBtn, cmd);
            if (secondaryTray != IntPtr.Zero) NativeMethods.ShowWindow(secondaryTray, cmd);

            _nativeHiddenByUs = hide;
        }
        catch { }
    }

    public void RestoreNativeTaskbar()
    {
        try
        {
            var tray = NativeMethods.FindWindow("Shell_TrayWnd", null);
            var startBtn = NativeMethods.FindWindow("Button", "Start");
            var secondaryTray = NativeMethods.FindWindow("Shell_SecondaryTrayWnd", null);

            if (tray != IntPtr.Zero) NativeMethods.ShowWindow(tray, NativeMethods.SW_SHOW);
            if (startBtn != IntPtr.Zero) NativeMethods.ShowWindow(startBtn, NativeMethods.SW_SHOW);
            if (secondaryTray != IntPtr.Zero) NativeMethods.ShowWindow(secondaryTray, NativeMethods.SW_SHOW);
            _nativeHiddenByUs = false;
        }
        catch { }
    }

    public List<RunningWindowItem> GetRunningWindows(int maxCount = 10)
    {
        var list = new List<RunningWindowItem>();
        var activeHwnd = NativeMethods.GetForegroundWindow();
        var seenHwnds = new HashSet<IntPtr>();

        NativeMethods.EnumWindows((hwnd, _) =>
        {
            if (list.Count >= maxCount) return false;
            if (!NativeMethods.IsWindowVisible(hwnd)) return true;

            int exStyle = NativeMethods.GetWindowLong(hwnd, NativeMethods.GWL_EXSTYLE);
            if ((exStyle & NativeMethods.WS_EX_TOOLWINDOW) != 0) return true;

            // Skip cloaked UWP background windows (e.g., hidden Settings, Calculator, Mail)
            try
            {
                if (NativeMethods.DwmGetWindowAttribute(hwnd, NativeMethods.DWMWA_CLOAKED, out int cloaked, sizeof(int)) == 0 && cloaked != 0)
                    return true;
            }
            catch { }

            int len = NativeMethods.GetWindowTextLength(hwnd);
            if (len <= 0) return true;

            NativeMethods.GetWindowThreadProcessId(hwnd, out uint pid);
            if (pid == _ownPid) return true;

            var sb = new StringBuilder(len + 1);
            NativeMethods.GetWindowText(hwnd, sb, sb.Capacity);
            var title = sb.ToString().Trim();
            if (string.IsNullOrWhiteSpace(title) || title == "Program Manager" || title == "Windows Input Experience")
                return true;

            string procName = "";
            try
            {
                using var proc = Process.GetProcessById((int)pid);
                procName = proc.ProcessName;
            }
            catch { }

            seenHwnds.Add(hwnd);
            list.Add(new RunningWindowItem
            {
                Handle = hwnd,
                ProcessId = pid,
                Title = title,
                ProcessName = procName,
                IsActive = hwnd == activeHwnd,
                IsMinimized = NativeMethods.IsIconic(hwnd),
                Icon = GetWindowIcon(hwnd, pid)
            });

            return true;
        }, IntPtr.Zero);

        // Trim dead cache entries
        var dead = new List<IntPtr>();
        foreach (var k in _iconCache.Keys)
            if (!seenHwnds.Contains(k)) dead.Add(k);
        foreach (var k in dead) _iconCache.Remove(k);

        return list;
    }

    private ImageSource? GetWindowIcon(IntPtr hwnd, uint pid)
    {
        if (_iconCache.TryGetValue(hwnd, out var cached))
            return cached;

        ImageSource? source = null;
        try
        {
            IntPtr hIcon = IntPtr.Zero;
            NativeMethods.SendMessageTimeout(hwnd, NativeMethods.WM_GETICON, new IntPtr(NativeMethods.ICON_BIG), IntPtr.Zero, 2, 120, out hIcon);
            if (hIcon == IntPtr.Zero)
                NativeMethods.SendMessageTimeout(hwnd, NativeMethods.WM_GETICON, new IntPtr(NativeMethods.ICON_SMALL2), IntPtr.Zero, 2, 120, out hIcon);
            if (hIcon == IntPtr.Zero)
                hIcon = NativeMethods.GetClassLongPtr(hwnd, NativeMethods.GCLP_HICON);
            if (hIcon == IntPtr.Zero)
                hIcon = NativeMethods.GetClassLongPtr(hwnd, NativeMethods.GCLP_HICONSM);

            if (hIcon != IntPtr.Zero)
            {
                source = Imaging.CreateBitmapSourceFromHIcon(hIcon, Int32Rect.Empty, BitmapSizeOptions.FromWidthAndHeight(64, 64));
                source.Freeze();
            }
            else
            {
                using var proc = Process.GetProcessById((int)pid);
                var exe = proc.MainModule?.FileName;
                if (!string.IsNullOrEmpty(exe) && File.Exists(exe))
                {
                    using var ico = Icon.ExtractAssociatedIcon(exe);
                    if (ico != null)
                    {
                        source = Imaging.CreateBitmapSourceFromHIcon(ico.Handle, Int32Rect.Empty, BitmapSizeOptions.FromWidthAndHeight(64, 64));
                        source.Freeze();
                    }
                }
            }
        }
        catch { }

        _iconCache[hwnd] = source;
        return source;
    }

    public static void ActivateOrToggleWindow(IntPtr hwnd)
    {
        if (hwnd == IntPtr.Zero) return;
        try
        {
            var fg = NativeMethods.GetForegroundWindow();
            if (NativeMethods.IsIconic(hwnd))
            {
                NativeMethods.ShowWindow(hwnd, NativeMethods.SW_RESTORE);
                NativeMethods.SetForegroundWindow(hwnd);
            }
            else if (fg == hwnd)
            {
                NativeMethods.ShowWindow(hwnd, NativeMethods.SW_MINIMIZE);
            }
            else
            {
                NativeMethods.SetForegroundWindow(hwnd);
            }
        }
        catch { }
    }

    public static void CloseWindow(IntPtr hwnd)
    {
        if (hwnd == IntPtr.Zero) return;
        NativeMethods.PostMessage(hwnd, NativeMethods.WM_CLOSE, IntPtr.Zero, IntPtr.Zero);
    }

    public static void Launch(string target, string arguments = "")
    {
        try
        {
            Process.Start(new ProcessStartInfo
            {
                FileName = target,
                Arguments = arguments,
                UseShellExecute = true
            });
        }
        catch { }
    }

    public static void OpenStartMenu() => NativeMethods.TapKey(NativeMethods.VK_LWIN);
    public static void OpenSearch() => NativeMethods.TapKeyCombo(NativeMethods.VK_LWIN, NativeMethods.VK_S);
    public static void ShowDesktop() => NativeMethods.TapKeyCombo(NativeMethods.VK_LWIN, NativeMethods.VK_D);

    public void Dispose()
    {
        if (_nativeHiddenByUs)
            RestoreNativeTaskbar();
    }
}
