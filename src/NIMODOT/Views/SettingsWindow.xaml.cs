using System;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using NIMODOT.Models;
using NIMODOT.Services;

namespace NIMODOT.Views;

public partial class SettingsWindow : Window
{
    private readonly SettingsService _settingsService;
    private readonly TaskbarService _taskbarService;
    private bool _loading;

    public event Action? ExitRequested;

    public SettingsWindow(SettingsService settingsService, TaskbarService taskbarService)
    {
        InitializeComponent();
        _settingsService = settingsService;
        _taskbarService = taskbarService;
        LoadFromSettings();
    }

    private void OnSourceInitialized(object? sender, EventArgs e)
    {
        ApplyBackdrop();
    }

    private void ApplyBackdrop()
    {
        var s = _settingsService.Settings;
        GlassShell.EnableSheen = s.EnableCursorSheen;
        GlassShell.EnableSpecular = s.EnableSpecularBorder;
        GlassShell.ApplyPalette();
        BrandNimo.ApplySettings(s);
        // Keep transparent rounded edges clean: only engage OS blur when user enables it
        LiquidGlassHelper.EnableWindowBackdropBlur(this, false);
        if (s.EnableAcrylicBlur)
        {
            var isLight = LiquidGlassHelper.CurrentPalette.IsLight;
            var hwnd = new System.Windows.Interop.WindowInteropHelper(this).Handle;
            if (hwnd != IntPtr.Zero)
                NativeMethods.EnableDarkMode(hwnd, !isLight);
        }
    }

    public void LoadFromSettings()
    {
        _loading = true;
        var s = _settingsService.Settings;

        OpacitySlider.Value = s.GlassOpacity;
        OpacityValueText.Text = $"{s.GlassOpacity * 100:0}%";
        ToggleAcrylic.IsChecked = s.EnableAcrylicBlur;
        ToggleSheen.IsChecked = s.EnableCursorSheen;
        ToggleSpecular.IsChecked = s.EnableSpecularBorder;

        ToggleIslandEnabled.IsChecked = s.IslandEnabled;
        ToggleIslandHover.IsChecked = s.IslandAutoExpandOnHover;
        ToggleIslandClock.IsChecked = s.IslandShowClock;
        ToggleIslandEq.IsChecked = s.IslandShowMediaVisualizer;
        ToggleIslandStatus.IsChecked = s.IslandShowSystemPill;
        IslandOffsetSlider.Value = s.IslandTopOffset;
        IslandOffsetText.Text = $"{s.IslandTopOffset:0} px";

        ToggleCompanionEnabled.IsChecked = s.CompanionEnabled;
        ToggleCompanionGaze.IsChecked = s.CompanionFollowCursor;
        ToggleCompanionMusic.IsChecked = s.CompanionReactToMusic;
        ToggleCompanionSleep.IsChecked = s.CompanionSleeping;
        CompanionNameBox.Text = s.CompanionName;
        PetStatsText.Text = $"Total pets given: {s.PetCount}";

        ToggleWidgetsEnabled.IsChecked = s.WidgetsEnabled;
        ToggleWidgetClock.IsChecked = s.Widgets.FirstOrDefault(w => w.Type == WidgetType.Clock)?.Enabled ?? false;
        ToggleWidgetSystem.IsChecked = s.Widgets.FirstOrDefault(w => w.Type == WidgetType.SystemPulse)?.Enabled ?? false;
        ToggleWidgetMedia.IsChecked = s.Widgets.FirstOrDefault(w => w.Type == WidgetType.MediaDeck)?.Enabled ?? false;
        ToggleWidgetNote.IsChecked = s.Widgets.FirstOrDefault(w => w.Type == WidgetType.QuickNote)?.Enabled ?? false;

        ToggleDockEnabled.IsChecked = s.DockEnabled;
        ToggleDockMag.IsChecked = s.DockHoverMagnification;
        ToggleDockRunning.IsChecked = s.DockShowRunningApps;
        ToggleDockStatus.IsChecked = s.DockShowStatusCapsule;
        ToggleHideTaskbar.IsChecked = s.HideNativeTaskbar;
        DockSizeSlider.Value = s.DockIconSize;
        DockSizeText.Text = $"{s.DockIconSize:0} px";

        ToggleStartup.IsChecked = StartupService.IsEnabled();
        ConfigPathText.Text = $"Config: {_settingsService.SettingsPath}";

        ApplyBackdrop();
        _loading = false;
    }

    private void OnTitleDrag(object sender, MouseButtonEventArgs e)
    {
        if (e.ChangedButton == MouseButton.Left)
            try { DragMove(); } catch { }
    }

    private void OnCloseClick(object sender, RoutedEventArgs e) => Hide();

    private void OnNavClick(object sender, RoutedEventArgs e)
    {
        if (sender is not System.Windows.Controls.Button btn || btn.Tag is not string tag) return;

        PageAppearance.Visibility = tag == "Appearance" ? Visibility.Visible : Visibility.Collapsed;
        PageIsland.Visibility = tag == "Island" ? Visibility.Visible : Visibility.Collapsed;
        PageCompanion.Visibility = tag == "Companion" ? Visibility.Visible : Visibility.Collapsed;
        PageWidgets.Visibility = tag == "Widgets" ? Visibility.Visible : Visibility.Collapsed;
        PageDock.Visibility = tag == "Dock" ? Visibility.Visible : Visibility.Collapsed;
        PageGeneral.Visibility = tag == "General" ? Visibility.Visible : Visibility.Collapsed;

        SectionTitle.Text = tag switch
        {
            "Appearance" => "Appearance & Liquid Glass",
            "Island" => "Dynamic Island / Notch",
            "Companion" => "NIMODOT Companion",
            "Widgets" => "Desktop Widgets",
            "Dock" => "Custom Glass Dock",
            "General" => "General & About",
            _ => tag
        };

        var activeBg = new SolidColorBrush(System.Windows.Media.Color.FromArgb(46, 255, 255, 255));
        var clear = System.Windows.Media.Brushes.Transparent;
        foreach (var b in new[] { NavAppearance, NavIsland, NavCompanion, NavWidgets, NavDock, NavGeneral })
        {
            bool active = (string)b.Tag == tag;
            b.Background = active ? activeBg : clear;
            b.BorderThickness = active ? new Thickness(1) : new Thickness(0);
        }
    }

    private void OnThemePick(object sender, RoutedEventArgs e)
    {
        if (sender is System.Windows.Controls.Button btn && Enum.TryParse<GlassTheme>(btn.Tag?.ToString(), out var theme))
        {
            _settingsService.Settings.Theme = theme;
            LiquidGlassHelper.ApplyGlobalTheme(_settingsService.Settings);
            _settingsService.Save(true);
            ApplyBackdrop();
        }
    }

    private void OnIslandStylePick(object sender, RoutedEventArgs e)
    {
        if (sender is System.Windows.Controls.Button btn && Enum.TryParse<IslandStyle>(btn.Tag?.ToString(), out var style))
        {
            _settingsService.Settings.IslandStyle = style;
            _settingsService.Save(true);
        }
    }

    private void OnMoodPick(object sender, RoutedEventArgs e)
    {
        if (sender is System.Windows.Controls.Button btn && Enum.TryParse<CompanionMoodMode>(btn.Tag?.ToString(), out var mood))
        {
            _settingsService.Settings.CompanionMood = mood;
            _settingsService.Settings.CompanionSleeping = mood == CompanionMoodMode.Sleepy;
            ToggleCompanionSleep.IsChecked = _settingsService.Settings.CompanionSleeping;
            _settingsService.Save(true);
            BrandNimo.ApplySettings(_settingsService.Settings);
        }
    }

    private void OnOpacityChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (_loading || !IsInitialized || _settingsService == null) return;
        _settingsService.Settings.GlassOpacity = Math.Round(e.NewValue, 2);
        OpacityValueText.Text = $"{e.NewValue * 100:0}%";
        LiquidGlassHelper.ApplyGlobalTheme(_settingsService.Settings);
        _settingsService.Save(true);
        ApplyBackdrop();
    }

    private void OnIslandOffsetChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (_loading || !IsInitialized || _settingsService == null) return;
        _settingsService.Settings.IslandTopOffset = Math.Round(e.NewValue);
        IslandOffsetText.Text = $"{e.NewValue:0} px";
        _settingsService.Save(true);
    }

    private void OnDockSizeChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (_loading || !IsInitialized || _settingsService == null) return;
        _settingsService.Settings.DockIconSize = Math.Round(e.NewValue);
        DockSizeText.Text = $"{e.NewValue:0} px";
        _settingsService.Save(true);
    }

    private void OnCompanionNameChanged(object sender, System.Windows.Controls.TextChangedEventArgs e)
    {
        if (_loading) return;
        _settingsService.Settings.CompanionName = CompanionNameBox.Text.Trim();
        _settingsService.Save(true);
    }

    private void OnSettingToggled(object sender, RoutedEventArgs e)
    {
        if (_loading) return;
        var s = _settingsService.Settings;

        s.EnableAcrylicBlur = ToggleAcrylic.IsChecked == true;
        s.EnableCursorSheen = ToggleSheen.IsChecked == true;
        s.EnableSpecularBorder = ToggleSpecular.IsChecked == true;

        s.IslandEnabled = ToggleIslandEnabled.IsChecked == true;
        s.IslandAutoExpandOnHover = ToggleIslandHover.IsChecked == true;
        s.IslandShowClock = ToggleIslandClock.IsChecked == true;
        s.IslandShowMediaVisualizer = ToggleIslandEq.IsChecked == true;
        s.IslandShowSystemPill = ToggleIslandStatus.IsChecked == true;

        s.CompanionEnabled = ToggleCompanionEnabled.IsChecked == true;
        s.CompanionFollowCursor = ToggleCompanionGaze.IsChecked == true;
        s.CompanionReactToMusic = ToggleCompanionMusic.IsChecked == true;
        s.CompanionSleeping = ToggleCompanionSleep.IsChecked == true;

        s.WidgetsEnabled = ToggleWidgetsEnabled.IsChecked == true;

        s.DockEnabled = ToggleDockEnabled.IsChecked == true;
        s.DockHoverMagnification = ToggleDockMag.IsChecked == true;
        s.DockShowRunningApps = ToggleDockRunning.IsChecked == true;
        s.DockShowStatusCapsule = ToggleDockStatus.IsChecked == true;
        s.HideNativeTaskbar = ToggleHideTaskbar.IsChecked == true;

        _settingsService.Save(true);
        ApplyBackdrop();
    }

    private void OnWidgetToggled(object sender, RoutedEventArgs e)
    {
        if (_loading || sender is not System.Windows.Controls.CheckBox cb) return;
        if (Enum.TryParse<WidgetType>(cb.Tag?.ToString(), out var type))
        {
            var cfg = _settingsService.Settings.Widgets.FirstOrDefault(w => w.Type == type);
            if (cfg != null)
            {
                cfg.Enabled = cb.IsChecked == true;
                _settingsService.Save(true);
            }
        }
    }

    private void OnStartupToggled(object sender, RoutedEventArgs e)
    {
        if (_loading) return;
        bool enable = ToggleStartup.IsChecked == true;
        _settingsService.Settings.LaunchAtStartup = enable;
        StartupService.SetEnabled(enable);
        _settingsService.Save(false);
    }

    private void OnRestoreTaskbar(object sender, RoutedEventArgs e)
    {
        _settingsService.Settings.HideNativeTaskbar = false;
        ToggleHideTaskbar.IsChecked = false;
        _taskbarService.RestoreNativeTaskbar();
        _settingsService.Save(true);
    }

    private void OnResetDefaults(object sender, RoutedEventArgs e)
    {
        _taskbarService.RestoreNativeTaskbar();
        _settingsService.ResetDefaults();
        LiquidGlassHelper.ApplyGlobalTheme(_settingsService.Settings);
        LoadFromSettings();
    }

    private void OnExitApp(object sender, RoutedEventArgs e) => ExitRequested?.Invoke();
}
