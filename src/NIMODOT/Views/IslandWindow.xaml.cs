using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Media;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Threading;
using NIMODOT.Helpers;
using NIMODOT.Models;
using NIMODOT.Services;

namespace NIMODOT.Views;

public class ShelfItem
{
    public string FullPath { get; set; } = "";
    public string DisplayName => Path.GetFileName(FullPath.TrimEnd('\\', '/'));
}

public partial class IslandWindow : Window
{
    private readonly SettingsService _settingsService;
    private readonly SystemMonitorService _monitorService;
    private readonly MediaService _mediaService;
    private readonly DispatcherTimer _clockTimer;
    private readonly DispatcherTimer _eqTimer;
    private readonly DispatcherTimer _focusTimer;
    private readonly DispatcherTimer _collapseDelay;
    private readonly DispatcherTimer _toastTimer;
    private readonly Random _rng = new();

    private bool _isExpanded;
    private bool _pinnedOpen;
    private bool _updatingVolumeSlider;
    private int _focusSecondsRemaining;
    private bool _focusRunning;
    private string _activeTab = "Media";
    private string? _activeToast;
    private readonly ObservableCollection<string> _shelfPaths = new();

    public event Action? OpenSettingsRequested;

    public IslandWindow(
        SettingsService settingsService,
        SystemMonitorService monitorService,
        MediaService mediaService)
    {
        InitializeComponent();

        _settingsService = settingsService;
        _monitorService = monitorService;
        _mediaService = mediaService;

        NimoCompact.Petted += OnPetted;
        NimoExpanded.Petted += OnPetted;

        // Wire live services
        _monitorService.Updated += OnSystemUpdated;
        _mediaService.Updated += OnMediaUpdated;
        _settingsService.SettingsChanged += ApplySettings;

        // Clock
        _clockTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
        _clockTimer.Tick += (_, _) => UpdateClockAndCompactText();
        _clockTimer.Start();

        // Animated mini equalizer
        _eqTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(110) };
        _eqTimer.Tick += (_, _) => AnimateEq();
        _eqTimer.Start();

        // Pomodoro focus timer
        _focusSecondsRemaining = Math.Max(1, _settingsService.Settings.PomodoroMinutes) * 60;
        _focusTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
        _focusTimer.Tick += OnFocusTick;

        // Hover collapse debounce
        _collapseDelay = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(360) };
        _collapseDelay.Tick += (_, _) =>
        {
            _collapseDelay.Stop();
            if (!_pinnedOpen && !IsMouseOver)
                SetExpanded(false);
        };

        // Toast message clear
        _toastTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(2.6) };
        _toastTimer.Tick += (_, _) =>
        {
            _toastTimer.Stop();
            _activeToast = null;
            UpdateClockAndCompactText();
        };

        RefreshShelfUI();
        ApplySettings(_settingsService.Settings);
        UpdateClockAndCompactText();
        UpdateFocusUI();
        RepositionOnPrimaryScreen();
    }

    private void OnSourceInitialized(object? sender, EventArgs e)
    {
        var hwnd = new WindowInteropHelper(this).Handle;
        NativeMethods.SetToolWindowStyle(hwnd, noActivate: true);
    }

    public void RepositionOnPrimaryScreen()
    {
        var workArea = SystemParameters.WorkArea;
        var screenWidth = SystemParameters.PrimaryScreenWidth;
        var settings = _settingsService.Settings;

        Left = (screenWidth - Width) / 2.0;
        Top = settings.IslandStyle == IslandStyle.EdgeNotch ? 0 : Math.Max(0, settings.IslandTopOffset);
    }

    public void ApplySettings(AppSettings s)
    {
        Visibility = s.IslandEnabled ? Visibility.Visible : Visibility.Collapsed;

        GlassShell.EnableSheen = s.EnableCursorSheen;
        GlassShell.EnableSpecular = s.EnableSpecularBorder;
        GlassShell.ApplyPalette();

        NimoCompact.Visibility = s.CompanionEnabled ? Visibility.Visible : Visibility.Collapsed;
        NimoExpanded.Visibility = s.CompanionEnabled ? Visibility.Visible : Visibility.Collapsed;
        NimoCompact.ApplySettings(s);
        NimoExpanded.ApplySettings(s);

        ExpandedGreeting.Text = string.IsNullOrWhiteSpace(s.CompanionName) ? "Nimo" : s.CompanionName;
        CompactClock.Visibility = s.IslandShowClock ? Visibility.Visible : Visibility.Collapsed;

        var isNotch = s.IslandStyle == IslandStyle.EdgeNotch;
        Top = isNotch ? 0 : Math.Max(0, s.IslandTopOffset);
        GlassShell.GlassCornerRadius = isNotch
            ? new CornerRadius(0, 0, _isExpanded ? 26 : 20, _isExpanded ? 26 : 20)
            : new CornerRadius(_isExpanded ? 28 : 22);

        UpdateClockAndCompactText();
        RefreshShelfUI();
    }

    private void OnPetted(string message)
    {
        _settingsService.Settings.PetCount++;
        _settingsService.Save(raiseEvent: false);
        ShowToast(message);
    }

    public void ShowToast(string message)
    {
        _activeToast = message;
        UpdateClockAndCompactText();
        _toastTimer.Stop();
        _toastTimer.Start();
    }

    private void OnSystemUpdated(SystemSnapshot snap)
    {
        Dispatcher.Invoke(() =>
        {
            StatCpuText.Text = $"{snap.CpuPercent:0}%";
            StatCpuBar.Value = snap.CpuPercent;
            StatRamText.Text = $"{snap.RamPercent:0}%";
            StatRamBar.Value = snap.RamPercent;
            StatBatText.Text = snap.HasBattery ? $"{snap.BatteryPercent}%" : "AC";
            StatBatSub.Text = snap.HasBattery
                ? (snap.IsCharging ? "Charging" : "On battery")
                : "Desktop power";

            _updatingVolumeSlider = true;
            IslandVolumeSlider.Value = snap.VolumePercent;
            IslandVolumeLabel.Text = snap.IsMuted ? "Mute" : $"{snap.VolumePercent}%";
            MuteBtn.Content = snap.IsMuted ? "\uE74F" : "\uE767";
            _updatingVolumeSlider = false;

            NimoCompact.UpdateContext(_mediaService.Latest.IsPlaying, snap.CpuPercent, snap.IsCharging && snap.HasBattery);
            NimoExpanded.UpdateContext(_mediaService.Latest.IsPlaying, snap.CpuPercent, snap.IsCharging && snap.HasBattery);
            ExpandedMoodText.Text = NimoExpanded.CurrentMoodLabel;
        });
    }

    private void OnMediaUpdated(MediaSnapshot media)
    {
        Dispatcher.Invoke(() =>
        {
            MediaTitleText.Text = media.Title;
            MediaArtistText.Text = media.Artist;
            MediaAppLabel.Text = string.IsNullOrWhiteSpace(media.SourceApp) ? "MEDIA HUB" : media.SourceApp.ToUpperInvariant();
            PlayPauseBtn.Content = media.IsPlaying ? "\uE769" : "\uE768";
            AlbumArtImage.Source = media.Thumbnail;

            var showEq = media.IsPlaying && _settingsService.Settings.IslandShowMediaVisualizer;
            MiniEq.Visibility = showEq ? Visibility.Visible : Visibility.Collapsed;

            NimoCompact.UpdateContext(media.IsPlaying, _monitorService.Latest.CpuPercent, _monitorService.Latest.IsCharging && _monitorService.Latest.HasBattery);
            NimoExpanded.UpdateContext(media.IsPlaying, _monitorService.Latest.CpuPercent, _monitorService.Latest.IsCharging && _monitorService.Latest.HasBattery);
            ExpandedMoodText.Text = NimoExpanded.CurrentMoodLabel;
            UpdateClockAndCompactText();
        });
    }

    private void UpdateClockAndCompactText()
    {
        CompactClock.Text = DateTime.Now.ToString("HH:mm");

        if (!string.IsNullOrEmpty(_activeToast))
        {
            CompactTitle.Text = _activeToast;
            CompactSubtitle.Visibility = Visibility.Collapsed;
            return;
        }

        if (_focusRunning)
        {
            var ts = TimeSpan.FromSeconds(_focusSecondsRemaining);
            CompactTitle.Text = $"Focus {ts:mm\\:ss}";
            CompactSubtitle.Text = "Stay in flow";
            CompactSubtitle.Visibility = Visibility.Visible;
            return;
        }

        var media = _mediaService.Latest;
        if (media.IsPlaying && media.HasSession)
        {
            CompactTitle.Text = media.Title;
            CompactSubtitle.Text = media.Artist;
            CompactSubtitle.Visibility = Visibility.Visible;
        }
        else
        {
            CompactTitle.Text = _settingsService.Settings.CompanionName;
            CompactSubtitle.Text = NimoCompact.CurrentMoodLabel;
            CompactSubtitle.Visibility = _settingsService.Settings.IslandShowSystemPill
                ? Visibility.Visible
                : Visibility.Collapsed;
        }
    }

    private void AnimateEq()
    {
        if (MiniEq.Visibility != Visibility.Visible) return;
        Eq1.Height = 4 + _rng.Next(2, 11);
        Eq2.Height = 5 + _rng.Next(3, 12);
        Eq3.Height = 4 + _rng.Next(2, 10);
        Eq4.Height = 5 + _rng.Next(4, 12);
    }

    private void SetExpanded(bool expand)
    {
        if (_isExpanded == expand) return;
        _isExpanded = expand;

        var isNotch = _settingsService.Settings.IslandStyle == IslandStyle.EdgeNotch;
        var targetWidth = expand ? 520 : 276;
        var targetHeight = expand ? 176 : 44;

        SpringAnimator.AnimateProperty(IslandContainer, WidthProperty, targetWidth, expand ? 380 : 280, SpringAnimator.CreateBackEase(expand ? 0.16 : 0.0));
        SpringAnimator.AnimateProperty(IslandContainer, HeightProperty, targetHeight, expand ? 360 : 260, SpringAnimator.CreateBackEase(expand ? 0.14 : 0.0));

        var corner = isNotch
            ? new CornerRadius(0, 0, expand ? 26 : 20, expand ? 26 : 20)
            : new CornerRadius(expand ? 28 : 22);
        GlassShell.GlassCornerRadius = corner;

        if (expand)
        {
            CompactView.Visibility = Visibility.Collapsed;
            ExpandedView.Visibility = Visibility.Visible;
            ExpandedView.IsHitTestVisible = true;
            SpringAnimator.AnimateProperty(ExpandedView, OpacityProperty, 1.0, 240);
        }
        else
        {
            ExpandedView.IsHitTestVisible = false;
            ExpandedView.Visibility = Visibility.Collapsed;
            ExpandedView.Opacity = 0;
            CompactView.Visibility = Visibility.Visible;
        }
    }

    private void OnIslandMouseEnter(object sender, System.Windows.Input.MouseEventArgs e)
    {
        _collapseDelay.Stop();
        if (_settingsService.Settings.IslandAutoExpandOnHover)
            SetExpanded(true);
    }

    private void OnIslandMouseLeave(object sender, System.Windows.Input.MouseEventArgs e)
    {
        if (!_pinnedOpen)
            _collapseDelay.Start();
    }

    private void OnIslandClick(object sender, MouseButtonEventArgs e)
    {
        if (!_isExpanded)
        {
            _pinnedOpen = true;
            SetExpanded(true);
        }
    }

    private void OnCollapseClick(object sender, RoutedEventArgs e)
    {
        _pinnedOpen = false;
        SetExpanded(false);
    }

    private void OnOpenSettings(object sender, RoutedEventArgs e)
    {
        OpenSettingsRequested?.Invoke();
    }

    private void OnSelectTab(object sender, RoutedEventArgs e)
    {
        if (sender is not System.Windows.Controls.Button btn || btn.Tag is not string tab) return;
        _activeTab = tab;

        TabMedia.Visibility = tab == "Media" ? Visibility.Visible : Visibility.Collapsed;
        TabFocus.Visibility = tab == "Focus" ? Visibility.Visible : Visibility.Collapsed;
        TabShelf.Visibility = tab == "Shelf" ? Visibility.Visible : Visibility.Collapsed;
        TabStats.Visibility = tab == "System" ? Visibility.Visible : Visibility.Collapsed;

        var activeBg = new SolidColorBrush(System.Windows.Media.Color.FromArgb(62, 255, 255, 255));
        var clearBg = System.Windows.Media.Brushes.Transparent;
        TabMediaBtn.Background = tab == "Media" ? activeBg : clearBg;
        TabFocusBtn.Background = tab == "Focus" ? activeBg : clearBg;
        TabShelfBtn.Background = tab == "Shelf" ? activeBg : clearBg;
        TabStatsBtn.Background = tab == "System" ? activeBg : clearBg;
    }

    // Media Controls
    private async void OnPlayPause(object sender, RoutedEventArgs e) => await _mediaService.TogglePlayPauseAsync();
    private async void OnNextTrack(object sender, RoutedEventArgs e) => await _mediaService.NextTrackAsync();
    private async void OnPrevTrack(object sender, RoutedEventArgs e) => await _mediaService.PreviousTrackAsync();
    private void OnMuteToggle(object sender, RoutedEventArgs e) => _monitorService.ToggleMute();

    private void OnVolumeSliderChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (_updatingVolumeSlider || !IsInitialized || _monitorService == null || IslandVolumeLabel == null) return;
        var val = (int)Math.Round(e.NewValue);
        IslandVolumeLabel.Text = $"{val}%";
        _monitorService.SetVolume(val);
    }

    // Focus Timer
    private void OnFocusStartStop(object sender, RoutedEventArgs e)
    {
        _focusRunning = !_focusRunning;
        if (_focusRunning) _focusTimer.Start();
        else _focusTimer.Stop();
        UpdateFocusUI();
        UpdateClockAndCompactText();
    }

    private void OnFocusReset(object sender, RoutedEventArgs e)
    {
        _focusRunning = false;
        _focusTimer.Stop();
        _focusSecondsRemaining = Math.Max(1, _settingsService.Settings.PomodoroMinutes) * 60;
        UpdateFocusUI();
        UpdateClockAndCompactText();
    }

    private void OnFocusPreset(object sender, RoutedEventArgs e)
    {
        if (sender is System.Windows.Controls.Button b && int.TryParse(b.Tag?.ToString(), out int mins))
        {
            _focusRunning = false;
            _focusTimer.Stop();
            _settingsService.Settings.PomodoroMinutes = mins;
            _settingsService.Save(false);
            _focusSecondsRemaining = mins * 60;
            UpdateFocusUI();
        }
    }

    private void OnFocusTick(object? sender, EventArgs e)
    {
        if (_focusSecondsRemaining > 0)
        {
            _focusSecondsRemaining--;
            UpdateFocusUI();
            UpdateClockAndCompactText();
        }
        else
        {
            _focusRunning = false;
            _focusTimer.Stop();
            try { SystemSounds.Asterisk.Play(); } catch { }
            ShowToast("Focus complete!");
            UpdateFocusUI();
        }
    }

    private void UpdateFocusUI()
    {
        var ts = TimeSpan.FromSeconds(Math.Max(0, _focusSecondsRemaining));
        FocusTimerText.Text = ts.ToString(@"mm\:ss");
        FocusToggleBtn.Content = _focusRunning ? "Pause" : "Start";
        FocusStatusText.Text = _focusRunning
            ? "Focus mode active — keep crushing it."
            : "Ready when you are — Nimo will keep watch.";
    }

    // Drag & Drop File Shelf
    private void OnIslandDragEnter(object sender, System.Windows.DragEventArgs e)
    {
        if (e.Data.GetDataPresent(System.Windows.DataFormats.FileDrop))
        {
            e.Effects = System.Windows.DragDropEffects.Copy;
            SetExpanded(true);
            OnSelectTab(TabShelfBtn, new RoutedEventArgs());
        }
    }

    private void OnIslandDragLeave(object sender, System.Windows.DragEventArgs e) { }

    private void OnIslandDrop(object sender, System.Windows.DragEventArgs e)
    {
        if (!e.Data.GetDataPresent(System.Windows.DataFormats.FileDrop)) return;
        if (e.Data.GetData(System.Windows.DataFormats.FileDrop) is string[] files)
        {
            foreach (var f in files)
            {
                if (!_settingsService.Settings.ShelfFiles.Contains(f))
                    _settingsService.Settings.ShelfFiles.Add(f);
            }
            _settingsService.Save(false);
            RefreshShelfUI();
            ShowToast($"Stashed {files.Length} item(s)");
        }
    }

    private void RefreshShelfUI()
    {
        var items = _settingsService.Settings.ShelfFiles
            .Select(p => new ShelfItem { FullPath = p })
            .ToList();
        ShelfItemsControl.ItemsSource = items;
        ShelfEmptyHint.Visibility = items.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
    }

    private void OnShelfItemClick(object sender, MouseButtonEventArgs e)
    {
        if (sender is FrameworkElement el && el.Tag is string path)
        {
            try
            {
                Process.Start(new ProcessStartInfo { FileName = path, UseShellExecute = true });
            }
            catch { }
        }
    }

    private void OnClearShelf(object sender, RoutedEventArgs e)
    {
        _settingsService.Settings.ShelfFiles.Clear();
        _settingsService.Save(false);
        RefreshShelfUI();
    }

    private void OnShowDesktop(object sender, RoutedEventArgs e) => TaskbarService.ShowDesktop();
    private void OnOpenSearch(object sender, RoutedEventArgs e) => TaskbarService.OpenSearch();
}
