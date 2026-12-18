using System;
using System.Windows;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Threading;
using NIMODOT.Models;
using NIMODOT.Services;

namespace NIMODOT.Views;

public partial class WidgetWindow : Window
{
    private readonly WidgetConfig _config;
    private readonly SettingsService _settingsService;
    private readonly SystemMonitorService _monitorService;
    private readonly MediaService _mediaService;
    private readonly DispatcherTimer _clockTimer;
    private bool _loadingNote;

    public WidgetConfig Config => _config;
    public event Action? OpenSettingsRequested;

    public WidgetWindow(
        WidgetConfig config,
        SettingsService settingsService,
        SystemMonitorService monitorService,
        MediaService mediaService)
    {
        InitializeComponent();
        _config = config;
        _settingsService = settingsService;
        _monitorService = monitorService;
        _mediaService = mediaService;

        Left = config.Left;
        Top = config.Top;
        ConfigureType();

        _clockTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
        _clockTimer.Tick += (_, _) => UpdateClock();
        if (config.Type == WidgetType.Clock)
        {
            UpdateClock();
            _clockTimer.Start();
        }

        _monitorService.Updated += OnSystemUpdated;
        _mediaService.Updated += OnMediaUpdated;
        _settingsService.SettingsChanged += ApplySettings;

        OnSystemUpdated(_monitorService.Latest);
        OnMediaUpdated(_mediaService.Latest);
        ApplySettings(_settingsService.Settings);
    }

    private void OnSourceInitialized(object? sender, EventArgs e)
    {
        var hwnd = new WindowInteropHelper(this).Handle;
        NativeMethods.SetToolWindowStyle(hwnd, noActivate: _config.Type != WidgetType.QuickNote);
        NativeMethods.SetWindowPos(hwnd, NativeMethods.HWND_BOTTOM, 0, 0, 0, 0,
            NativeMethods.SWP_NOMOVE | NativeMethods.SWP_NOSIZE | NativeMethods.SWP_NOACTIVATE);
    }

    private void ConfigureType()
    {
        ClockPanel.Visibility = _config.Type == WidgetType.Clock ? Visibility.Visible : Visibility.Collapsed;
        SystemPanel.Visibility = _config.Type == WidgetType.SystemPulse ? Visibility.Visible : Visibility.Collapsed;
        MediaPanel.Visibility = _config.Type == WidgetType.MediaDeck ? Visibility.Visible : Visibility.Collapsed;
        NotePanel.Visibility = _config.Type == WidgetType.QuickNote ? Visibility.Visible : Visibility.Collapsed;

        Height = _config.Type switch
        {
            WidgetType.Clock => 168,
            WidgetType.SystemPulse => 176,
            WidgetType.MediaDeck => 168,
            WidgetType.QuickNote => 196,
            _ => 170
        };

        if (_config.Type == WidgetType.QuickNote)
        {
            _loadingNote = true;
            NoteTextBox.Text = _config.NoteText ?? "";
            _loadingNote = false;
        }
    }

    public void ApplySettings(AppSettings s)
    {
        GlassShell.EnableSheen = s.EnableCursorSheen;
        GlassShell.EnableSpecular = s.EnableSpecularBorder;
        GlassShell.ApplyPalette();

        LockBadge.Visibility = _config.Locked ? Visibility.Visible : Visibility.Collapsed;
        LockMenuItem.Header = _config.Locked ? "Unlock Position" : "Lock Position";
        Visibility = (s.WidgetsEnabled && _config.Enabled) ? Visibility.Visible : Visibility.Collapsed;
    }

    private void UpdateClock()
    {
        var now = DateTime.Now;
        ClockWeekdayText.Text = now.ToString("dddd").ToUpperInvariant();
        ClockTimeText.Text = now.ToString("HH:mm");
        ClockDateText.Text = now.ToString("MMMM d, yyyy");
        ClockGreetingText.Text = now.Hour switch
        {
            < 12 => "Good morning ✦",
            < 17 => "Good afternoon ✦",
            < 21 => "Good evening ✦",
            _ => "Late-night flow ✦"
        };
    }

    private void OnSystemUpdated(SystemSnapshot snap)
    {
        if (_config.Type != WidgetType.SystemPulse) return;
        Dispatcher.Invoke(() =>
        {
            SysCpuValue.Text = $"{snap.CpuPercent:0}%";
            SysCpuBar.Value = snap.CpuPercent;
            SysRamValue.Text = $"{snap.RamUsedGb:0.0} / {snap.RamTotalGb:0} GB";
            SysRamBar.Value = snap.RamPercent;
            SysPowerValue.Text = snap.HasBattery
                ? $"{snap.BatteryPercent}% · {(snap.IsCharging ? "Charging" : "Battery")}"
                : "AC Power";
        });
    }

    private void OnMediaUpdated(MediaSnapshot media)
    {
        if (_config.Type != WidgetType.MediaDeck) return;
        Dispatcher.Invoke(() =>
        {
            WidgetMediaApp.Text = string.IsNullOrWhiteSpace(media.SourceApp) ? "NOW PLAYING" : media.SourceApp.ToUpperInvariant();
            WidgetMediaTitle.Text = media.Title;
            WidgetMediaArtist.Text = media.Artist;
            WidgetPlayBtn.Content = media.IsPlaying ? "\uE769" : "\uE768";
            WidgetAlbumArt.Source = media.Thumbnail;
        });
    }

    private void OnWidgetMouseDown(object sender, MouseButtonEventArgs e)
    {
        if (_config.Locked || e.ChangedButton != MouseButton.Left) return;
        if (IsInsideTextBox(e.OriginalSource as DependencyObject)) return;
        try
        {
            DragMove();
        }
        catch { }
    }

    private static bool IsInsideTextBox(DependencyObject? node)
    {
        while (node != null)
        {
            if (node is System.Windows.Controls.TextBox or System.Windows.Controls.Primitives.ButtonBase)
                return true;
            node = System.Windows.Media.VisualTreeHelper.GetParent(node);
        }
        return false;
    }

    private void OnWidgetMouseUp(object sender, MouseButtonEventArgs e)
    {
        _config.Left = Left;
        _config.Top = Top;
        _settingsService.Save(raiseEvent: false);
    }

    private void OnNoteTextChanged(object sender, System.Windows.Controls.TextChangedEventArgs e)
    {
        if (_loadingNote) return;
        _config.NoteText = NoteTextBox.Text;
        _settingsService.Save(raiseEvent: false);
    }

    private void OnToggleLock(object sender, RoutedEventArgs e)
    {
        _config.Locked = !_config.Locked;
        _settingsService.Save(raiseEvent: true);
    }

    private void OnHideWidget(object sender, RoutedEventArgs e)
    {
        _config.Enabled = false;
        _settingsService.Save(raiseEvent: true);
    }

    private void OnOpenSettings(object sender, RoutedEventArgs e) => OpenSettingsRequested?.Invoke();

    private async void OnPlayPauseClick(object sender, RoutedEventArgs e) => await _mediaService.TogglePlayPauseAsync();
    private async void OnPrevClick(object sender, RoutedEventArgs e) => await _mediaService.PreviousTrackAsync();
    private async void OnNextClick(object sender, RoutedEventArgs e) => await _mediaService.NextTrackAsync();

    protected override void OnClosed(EventArgs e)
    {
        _clockTimer.Stop();
        _monitorService.Updated -= OnSystemUpdated;
        _mediaService.Updated -= OnMediaUpdated;
        _settingsService.SettingsChanged -= ApplySettings;
        base.OnClosed(e);
    }
}
