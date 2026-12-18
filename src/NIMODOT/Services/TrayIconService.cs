using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using WinForms = System.Windows.Forms;

namespace NIMODOT.Services;

public class TrayIconService : IDisposable
{
    private readonly WinForms.NotifyIcon _notifyIcon;
    private readonly Icon _icon;

    public event Action? OpenSettingsRequested;
    public event Action? ToggleIslandRequested;
    public event Action? ToggleWidgetsRequested;
    public event Action? ToggleDockRequested;
    public event Action? ToggleSleepRequested;
    public event Action? RestoreTaskbarRequested;
    public event Action? ExitRequested;

    public TrayIconService()
    {
        _icon = CreateDotIcon();
        _notifyIcon = new WinForms.NotifyIcon
        {
            Icon = _icon,
            Text = "NIMODOT — Liquid Glass Companion",
            Visible = true,
            ContextMenuStrip = BuildMenu()
        };
        _notifyIcon.DoubleClick += (_, _) => OpenSettingsRequested?.Invoke();
    }

    private WinForms.ContextMenuStrip BuildMenu()
    {
        var menu = new WinForms.ContextMenuStrip();
        menu.Items.Add("Open NIMODOT Settings", null, (_, _) => OpenSettingsRequested?.Invoke());
        menu.Items.Add(new WinForms.ToolStripSeparator());
        menu.Items.Add("Toggle Dynamic Island", null, (_, _) => ToggleIslandRequested?.Invoke());
        menu.Items.Add("Toggle Desktop Widgets", null, (_, _) => ToggleWidgetsRequested?.Invoke());
        menu.Items.Add("Toggle Custom Dock", null, (_, _) => ToggleDockRequested?.Invoke());
        menu.Items.Add("Sleep / Wake Nimo", null, (_, _) => ToggleSleepRequested?.Invoke());
        menu.Items.Add(new WinForms.ToolStripSeparator());
        menu.Items.Add("Restore Windows Taskbar", null, (_, _) => RestoreTaskbarRequested?.Invoke());
        menu.Items.Add(new WinForms.ToolStripSeparator());
        menu.Items.Add("Exit NIMODOT", null, (_, _) => ExitRequested?.Invoke());
        return menu;
    }

    public void ShowBalloon(string title, string text)
    {
        try
        {
            _notifyIcon.ShowBalloonTip(2800, title, text, WinForms.ToolTipIcon.None);
        }
        catch { }
    }

    private static Icon CreateDotIcon()
    {
        using var bmp = new Bitmap(32, 32);
        using var g = Graphics.FromImage(bmp);
        g.SmoothingMode = SmoothingMode.AntiAlias;
        g.Clear(Color.Transparent);

        // Soft outer glow
        using var glowPath = new GraphicsPath();
        glowPath.AddEllipse(1, 1, 30, 30);
        using var glowBrush = new PathGradientBrush(glowPath)
        {
            CenterColor = Color.FromArgb(200, 125, 211, 252),
            SurroundColors = new[] { Color.FromArgb(0, 125, 211, 252) }
        };
        g.FillEllipse(glowBrush, 1, 1, 30, 30);

        // Core obsidian pill/dot
        using var coreBrush = new LinearGradientBrush(
            new Rectangle(5, 5, 22, 22),
            Color.FromArgb(255, 28, 36, 56),
            Color.FromArgb(255, 10, 12, 20),
            LinearGradientMode.ForwardDiagonal);
        g.FillEllipse(coreBrush, 5, 5, 22, 22);

        // Rim specular highlight
        using var rimPen = new Pen(Color.FromArgb(210, 180, 235, 255), 1.6f);
        g.DrawEllipse(rimPen, 5, 5, 22, 22);

        // Two cute bright eyes
        using var eyeBrush = new SolidBrush(Color.FromArgb(255, 224, 247, 255));
        g.FillEllipse(eyeBrush, 10, 13, 4, 5);
        g.FillEllipse(eyeBrush, 18, 13, 4, 5);

        return Icon.FromHandle(bmp.GetHicon());
    }

    public void Dispose()
    {
        _notifyIcon.Visible = false;
        _notifyIcon.Dispose();
        _icon.Dispose();
    }
}
