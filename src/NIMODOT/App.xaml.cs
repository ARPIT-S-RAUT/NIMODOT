using System;
using System.Collections.Generic;
using System.Threading;
using System.Windows;
using NIMODOT.Services;
using NIMODOT.Views;

namespace NIMODOT;

public partial class App : System.Windows.Application
{
    private Mutex? _singleInstanceMutex;
    private SettingsService? _settingsService;
    private SystemMonitorService? _monitorService;
    private MediaService? _mediaService;
    private TaskbarService? _taskbarService;
    private TrayIconService? _trayService;

    private IslandWindow? _islandWindow;
    private DockWindow? _dockWindow;
    private SettingsWindow? _settingsWindow;
    private readonly List<WidgetWindow> _widgetWindows = new();

    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);

        _singleInstanceMutex = new Mutex(true, @"Local\NIMODOT_SingleInstance_Mutex", out bool isNew);
        if (!isNew)
        {
            Shutdown();
            return;
        }

        // Always restore native taskbar on unexpected crash & log to AppData for diagnostics
        AppDomain.CurrentDomain.UnhandledException += (_, args) =>
        {
            _taskbarService?.RestoreNativeTaskbar();
            LogError("UnhandledException", args.ExceptionObject as Exception);
        };
        DispatcherUnhandledException += (_, args) =>
        {
            _taskbarService?.RestoreNativeTaskbar();
            LogError("DispatcherUnhandledException", args.Exception);
            args.Handled = true;
        };

        _settingsService = new SettingsService();
        LiquidGlassHelper.ApplyGlobalTheme(_settingsService.Settings);

        _monitorService = new SystemMonitorService();
        _mediaService = new MediaService();
        _taskbarService = new TaskbarService();
        _trayService = new TrayIconService();

        // Dynamic Island / Notch
        _islandWindow = new IslandWindow(_settingsService, _monitorService, _mediaService);
        _islandWindow.OpenSettingsRequested += ShowSettings;
        _islandWindow.Show();

        // Desktop Widgets
        foreach (var widgetCfg in _settingsService.Settings.Widgets)
        {
            var win = new WidgetWindow(widgetCfg, _settingsService, _monitorService, _mediaService);
            win.OpenSettingsRequested += ShowSettings;
            win.Show();
            _widgetWindows.Add(win);
        }

        // Custom Liquid Glass Dock / Taskbar
        _dockWindow = new DockWindow(_settingsService, _taskbarService, _monitorService);
        _dockWindow.OpenSettingsRequested += ShowSettings;
        _dockWindow.Show();

        // System Tray Hookups
        _trayService.OpenSettingsRequested += ShowSettings;
        _trayService.ToggleIslandRequested += () =>
        {
            _settingsService.Settings.IslandEnabled = !_settingsService.Settings.IslandEnabled;
            _settingsService.Save(true);
        };
        _trayService.ToggleWidgetsRequested += () =>
        {
            _settingsService.Settings.WidgetsEnabled = !_settingsService.Settings.WidgetsEnabled;
            _settingsService.Save(true);
        };
        _trayService.ToggleDockRequested += () =>
        {
            _settingsService.Settings.DockEnabled = !_settingsService.Settings.DockEnabled;
            _settingsService.Save(true);
        };
        _trayService.ToggleSleepRequested += () =>
        {
            _settingsService.Settings.CompanionSleeping = !_settingsService.Settings.CompanionSleeping;
            _settingsService.Save(true);
            _islandWindow?.ShowToast(_settingsService.Settings.CompanionSleeping ? "zzZ… goodnight!" : "Nimo is awake ✨");
        };
        _trayService.RestoreTaskbarRequested += () =>
        {
            _settingsService.Settings.HideNativeTaskbar = false;
            _taskbarService.RestoreNativeTaskbar();
            _settingsService.Save(true);
        };
        _trayService.ExitRequested += ShutdownCleanly;

        if (!_settingsService.Settings.FirstRunCompleted)
        {
            _settingsService.Settings.FirstRunCompleted = true;
            _settingsService.Save(false);
            _trayService.ShowBalloon("NIMODOT is live ✨", "Hover the top pill to expand Nimo's hub, or double-click the tray icon for Settings.");
            ShowSettings();
        }
    }

    private void ShowSettings()
    {
        if (_settingsService == null || _taskbarService == null) return;

        if (_settingsWindow == null)
        {
            _settingsWindow = new SettingsWindow(_settingsService, _taskbarService);
            _settingsWindow.ExitRequested += ShutdownCleanly;
        }
        else
        {
            _settingsWindow.LoadFromSettings();
        }

        _settingsWindow.Show();
        _settingsWindow.Activate();
    }

    private static void LogError(string kind, Exception? ex)
    {
        try
        {
            var dir = System.IO.Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "NIMODOT");
            System.IO.Directory.CreateDirectory(dir);
            System.IO.File.AppendAllText(
                System.IO.Path.Combine(dir, "error.log"),
                $"[{DateTime.Now:yyyy-MM-dd HH:mm:ss}] {kind}: {ex}\n\n");
        }
        catch { }
    }

    private void ShutdownCleanly()
    {
        try
        {
            _taskbarService?.RestoreNativeTaskbar();
            _trayService?.Dispose();
            _mediaService?.Dispose();
            _monitorService?.Dispose();
            _taskbarService?.Dispose();
            _singleInstanceMutex?.ReleaseMutex();
            _singleInstanceMutex?.Dispose();
        }
        catch { }

        Shutdown();
    }
}
