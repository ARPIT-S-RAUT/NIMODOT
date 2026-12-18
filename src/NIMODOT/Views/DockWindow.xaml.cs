using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Threading;
using NIMODOT.Models;
using NIMODOT.Services;

namespace NIMODOT.Views;

public partial class DockWindow : Window
{
    private readonly SettingsService _settingsService;
    private readonly TaskbarService _taskbarService;
    private readonly SystemMonitorService _monitorService;
    private readonly DispatcherTimer _refreshTimer;

    public event Action? OpenSettingsRequested;

    public DockWindow(
        SettingsService settingsService,
        TaskbarService taskbarService,
        SystemMonitorService monitorService)
    {
        InitializeComponent();
        _settingsService = settingsService;
        _taskbarService = taskbarService;
        _monitorService = monitorService;

        _settingsService.SettingsChanged += ApplySettings;
        _monitorService.Updated += OnSystemUpdated;
        SizeChanged += (_, _) => Reposition();

        _refreshTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(950) };
        _refreshTimer.Tick += (_, _) =>
        {
            UpdateClock();
            RefreshRunningApps();
        };
        _refreshTimer.Start();

        BuildPinnedApps();
        RefreshRunningApps();
        UpdateClock();
        OnSystemUpdated(_monitorService.Latest);
        ApplySettings(_settingsService.Settings);
    }

    private void OnSourceInitialized(object? sender, EventArgs e)
    {
        var hwnd = new WindowInteropHelper(this).Handle;
        NativeMethods.SetToolWindowStyle(hwnd, noActivate: true);
        Reposition();
    }

    public void Reposition()
    {
        var screenW = SystemParameters.PrimaryScreenWidth;
        var screenH = SystemParameters.PrimaryScreenHeight;
        var margin = _settingsService.Settings.DockBottomMargin;

        Left = (screenW - ActualWidth) / 2.0;
        Top = screenH - ActualHeight - (_settingsService.Settings.HideNativeTaskbar ? margin : Math.Max(margin, 46));
    }

    public void ApplySettings(AppSettings s)
    {
        Visibility = s.DockEnabled ? Visibility.Visible : Visibility.Collapsed;
        GlassShell.EnableSheen = s.EnableCursorSheen;
        GlassShell.EnableSpecular = s.EnableSpecularBorder;
        GlassShell.ApplyPalette();

        StatusCapsule.Visibility = s.DockShowStatusCapsule ? Visibility.Visible : Visibility.Collapsed;
        _taskbarService.SetNativeTaskbarHidden(s.DockEnabled && s.HideNativeTaskbar);

        BuildPinnedApps();
        RefreshRunningApps();
        Dispatcher.BeginInvoke(Reposition, DispatcherPriority.Loaded);
    }

    private void BuildPinnedApps()
    {
        PinnedPanel.Children.Clear();
        var size = Math.Clamp(_settingsService.Settings.DockIconSize, 34, 58);

        foreach (var app in _settingsService.Settings.PinnedApps)
        {
            var accentColor = System.Windows.Media.Color.FromRgb(125, 211, 252);
            try
            {
                if (System.Windows.Media.ColorConverter.ConvertFromString(app.AccentHex) is System.Windows.Media.Color c)
                    accentColor = c;
            }
            catch { }

            var btn = new System.Windows.Controls.Button
            {
                Width = size,
                Height = size,
                Margin = new Thickness(3, 0, 3, 0),
                ToolTip = app.Name,
                Tag = app,
                Cursor = System.Windows.Input.Cursors.Hand,
                Style = (Style)FindResource("GlassIconButton"),
                Padding = new Thickness(0),
                Background = new SolidColorBrush(System.Windows.Media.Color.FromArgb(40, accentColor.R, accentColor.G, accentColor.B)),
                Content = new TextBlock
                {
                    Text = app.IconGlyph,
                    FontFamily = (System.Windows.Media.FontFamily)FindResource("IconFont"),
                    FontSize = size * 0.42,
                    Foreground = new SolidColorBrush(accentColor),
                    HorizontalAlignment = System.Windows.HorizontalAlignment.Center,
                    VerticalAlignment = System.Windows.VerticalAlignment.Center
                },
                RenderTransformOrigin = new System.Windows.Point(0.5, 1.0),
                RenderTransform = new ScaleTransform(1, 1)
            };

            AttachMagnification(btn);
            btn.Click += (_, _) => TaskbarService.Launch(app.ExecutablePath, app.Arguments);
            PinnedPanel.Children.Add(btn);
        }
    }

    private void RefreshRunningApps()
    {
        RunningPanel.Children.Clear();
        if (!_settingsService.Settings.DockShowRunningApps)
        {
            RunningDivider.Visibility = Visibility.Collapsed;
            return;
        }

        var windows = _taskbarService.GetRunningWindows(9);
        RunningDivider.Visibility = windows.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
        var size = Math.Clamp(_settingsService.Settings.DockIconSize, 34, 58);

        foreach (var w in windows)
        {
            var container = new Grid
            {
                Width = size,
                Height = size + 6,
                Margin = new Thickness(3, 0, 3, 0),
                ToolTip = w.Title,
                Cursor = System.Windows.Input.Cursors.Hand,
                RenderTransformOrigin = new System.Windows.Point(0.5, 1.0),
                RenderTransform = new ScaleTransform(1, 1)
            };

            var tile = new Border
            {
                Width = size,
                Height = size,
                VerticalAlignment = VerticalAlignment.Top,
                CornerRadius = new CornerRadius(14),
                Background = new SolidColorBrush(System.Windows.Media.Color.FromArgb((byte)(w.IsActive ? 78 : 34), 255, 255, 255)),
                BorderBrush = new SolidColorBrush(System.Windows.Media.Color.FromArgb((byte)(w.IsActive ? 140 : 48), 255, 255, 255)),
                BorderThickness = new Thickness(1)
            };

            if (w.Icon != null)
            {
                tile.Child = new System.Windows.Controls.Image
                {
                    Source = w.Icon,
                    Width = size * 0.56,
                    Height = size * 0.56,
                    Stretch = Stretch.Uniform
                };
            }
            else
            {
                tile.Child = new TextBlock
                {
                    Text = "\uE737",
                    FontFamily = (System.Windows.Media.FontFamily)FindResource("IconFont"),
                    FontSize = size * 0.4,
                    Foreground = (System.Windows.Media.Brush)FindResource("GlassTextPrimaryBrush"),
                    HorizontalAlignment = System.Windows.HorizontalAlignment.Center,
                    VerticalAlignment = System.Windows.VerticalAlignment.Center
                };
            }

            // Active pill dot indicator
            var dot = new Border
            {
                Width = w.IsActive ? 14 : 5,
                Height = 3.5,
                CornerRadius = new CornerRadius(1.8),
                VerticalAlignment = VerticalAlignment.Bottom,
                HorizontalAlignment = System.Windows.HorizontalAlignment.Center,
                Background = w.IsActive
                    ? (System.Windows.Media.Brush)FindResource("GlassAccentBrush")
                    : new SolidColorBrush(System.Windows.Media.Color.FromArgb(140, 255, 255, 255))
            };

            container.Children.Add(tile);
            container.Children.Add(dot);

            var handle = w.Handle;
            container.MouseLeftButtonDown += (_, _) => TaskbarService.ActivateOrToggleWindow(handle);

            var ctx = new ContextMenu();
            var focusItem = new MenuItem { Header = w.IsMinimized ? "Restore" : "Focus" };
            focusItem.Click += (_, _) => TaskbarService.ActivateOrToggleWindow(handle);
            var closeItem = new MenuItem { Header = "Close Window" };
            closeItem.Click += (_, _) => TaskbarService.CloseWindow(handle);
            ctx.Items.Add(focusItem);
            ctx.Items.Add(closeItem);
            container.ContextMenu = ctx;

            AttachMagnification(container);
            RunningPanel.Children.Add(container);
        }
    }

    private void AttachMagnification(FrameworkElement el)
    {
        el.MouseEnter += (_, _) =>
        {
            if (!_settingsService.Settings.DockHoverMagnification) return;
            AnimateScale(el, 1.24, 150);
        };
        el.MouseLeave += (_, _) => AnimateScale(el, 1.0, 170);
    }

    private static void AnimateScale(FrameworkElement el, double to, double ms)
    {
        if (el.RenderTransform is not ScaleTransform st) return;
        var anim = new DoubleAnimation(to, TimeSpan.FromMilliseconds(ms))
        {
            EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut }
        };
        st.BeginAnimation(ScaleTransform.ScaleXProperty, anim);
        st.BeginAnimation(ScaleTransform.ScaleYProperty, anim);
    }

    private void UpdateClock()
    {
        DockClockText.Text = DateTime.Now.ToString("HH:mm");
        DockDateText.Text = DateTime.Now.ToString("dd MMM");
    }

    private void OnSystemUpdated(SystemSnapshot snap)
    {
        Dispatcher.Invoke(() =>
        {
            DockMuteBtn.Content = snap.IsMuted ? "\uE74F" : "\uE767";
            DockBatPill.Visibility = snap.HasBattery ? Visibility.Visible : Visibility.Collapsed;
            DockBatText.Text = snap.IsCharging ? $"⚡{snap.BatteryPercent}%" : $"{snap.BatteryPercent}%";
        });
    }

    private void OnStartClick(object sender, RoutedEventArgs e) => TaskbarService.OpenStartMenu();
    private void OnSearchClick(object sender, RoutedEventArgs e) => TaskbarService.OpenSearch();
    private void OnMuteClick(object sender, RoutedEventArgs e) => _monitorService.ToggleMute();
    private void OnSettingsClick(object sender, RoutedEventArgs e) => OpenSettingsRequested?.Invoke();

    protected override void OnClosed(EventArgs e)
    {
        _refreshTimer.Stop();
        _settingsService.SettingsChanged -= ApplySettings;
        _monitorService.Updated -= OnSystemUpdated;
        base.OnClosed(e);
    }
}
