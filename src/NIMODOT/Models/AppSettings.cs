using System;
using System.Collections.Generic;

namespace NIMODOT.Models;

public enum GlassTheme
{
    Obsidian,
    FrostedLight,
    Aurora,
    Crimson,
    Emerald
}

public enum IslandStyle
{
    FloatingPill,
    EdgeNotch
}

public enum CompanionMoodMode
{
    Auto,
    Happy,
    Focused,
    Chill,
    Sleepy
}

public enum WidgetType
{
    Clock,
    SystemPulse,
    MediaDeck,
    QuickNote
}

public class WidgetConfig
{
    public string Id { get; set; } = Guid.NewGuid().ToString("N");
    public WidgetType Type { get; set; }
    public bool Enabled { get; set; } = true;
    public double Left { get; set; } = 40;
    public double Top { get; set; } = 120;
    public bool Locked { get; set; } = false;
    public string NoteText { get; set; } = "Welcome to NIMODOT ✨\nClick here to jot quick notes — auto-saved locally.";
}

public class PinnedAppConfig
{
    public string Name { get; set; } = "";
    public string ExecutablePath { get; set; } = "";
    public string Arguments { get; set; } = "";
    public string IconGlyph { get; set; } = "\uE71D";
    public string AccentHex { get; set; } = "#7AA2F7";
}

public class AppSettings
{
    // Appearance / Liquid Glass
    public GlassTheme Theme { get; set; } = GlassTheme.Obsidian;
    public double GlassOpacity { get; set; } = 0.62;
    public bool EnableAcrylicBlur { get; set; } = true;
    public bool EnableCursorSheen { get; set; } = true;
    public bool EnableSpecularBorder { get; set; } = true;
    public double CornerRadiusScale { get; set; } = 1.0;

    // Dynamic Island
    public bool IslandEnabled { get; set; } = true;
    public IslandStyle IslandStyle { get; set; } = IslandStyle.FloatingPill;
    public double IslandTopOffset { get; set; } = 10;
    public bool IslandAutoExpandOnHover { get; set; } = true;
    public bool IslandShowClock { get; set; } = true;
    public bool IslandShowMediaVisualizer { get; set; } = true;
    public bool IslandShowSystemPill { get; set; } = true;
    public List<string> ShelfFiles { get; set; } = new();

    // Companion (Nimo dot)
    public bool CompanionEnabled { get; set; } = true;
    public string CompanionName { get; set; } = "Nimo";
    public CompanionMoodMode CompanionMood { get; set; } = CompanionMoodMode.Auto;
    public bool CompanionFollowCursor { get; set; } = true;
    public bool CompanionReactToMusic { get; set; } = true;
    public bool CompanionSleeping { get; set; } = false;
    public int PetCount { get; set; } = 0;

    // Desktop Widgets
    public bool WidgetsEnabled { get; set; } = true;
    public List<WidgetConfig> Widgets { get; set; } = CreateDefaultWidgets();

    // Custom Dock / Taskbar
    public bool DockEnabled { get; set; } = true;
    public double DockIconSize { get; set; } = 44;
    public double DockBottomMargin { get; set; } = 12;
    public bool DockHoverMagnification { get; set; } = true;
    public bool HideNativeTaskbar { get; set; } = false;
    public bool DockShowRunningApps { get; set; } = true;
    public bool DockShowStatusCapsule { get; set; } = true;
    public List<PinnedAppConfig> PinnedApps { get; set; } = CreateDefaultPinnedApps();

    // General
    public bool LaunchAtStartup { get; set; } = false;
    public bool FirstRunCompleted { get; set; } = false;
    public int PomodoroMinutes { get; set; } = 25;

    public static List<WidgetConfig> CreateDefaultWidgets() => new()
    {
        new WidgetConfig { Id = "widget-clock", Type = WidgetType.Clock, Enabled = true, Left = 32, Top = 84 },
        new WidgetConfig { Id = "widget-system", Type = WidgetType.SystemPulse, Enabled = true, Left = 32, Top = 264 },
        new WidgetConfig { Id = "widget-media", Type = WidgetType.MediaDeck, Enabled = true, Left = 32, Top = 456 },
        new WidgetConfig { Id = "widget-note", Type = WidgetType.QuickNote, Enabled = false, Left = 310, Top = 84 }
    };

    public static List<PinnedAppConfig> CreateDefaultPinnedApps() => new()
    {
        new PinnedAppConfig { Name = "Explorer", ExecutablePath = "explorer.exe", IconGlyph = "\uE8B7", AccentHex = "#F5C26B" },
        new PinnedAppConfig { Name = "Terminal", ExecutablePath = "wt.exe", IconGlyph = "\uE756", AccentHex = "#7DD3FC" },
        new PinnedAppConfig { Name = "Browser", ExecutablePath = "msedge.exe", IconGlyph = "\uE774", AccentHex = "#60A5FA" },
        new PinnedAppConfig { Name = "Notepad", ExecutablePath = "notepad.exe", IconGlyph = "\uE70B", AccentHex = "#A78BFA" },
        new PinnedAppConfig { Name = "Settings", ExecutablePath = "ms-settings:", IconGlyph = "\uE713", AccentHex = "#94A3B8" }
    };
}
