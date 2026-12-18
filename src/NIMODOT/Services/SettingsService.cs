using System;
using System.IO;
using System.Text.Json;
using System.Text.Json.Serialization;
using NIMODOT.Models;

namespace NIMODOT.Services;

public class SettingsService
{
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        WriteIndented = true,
        Converters = { new JsonStringEnumConverter() }
    };

    private readonly string _settingsDir;
    private readonly string _settingsPath;

    public AppSettings Settings { get; private set; }
    public event Action<AppSettings>? SettingsChanged;

    public SettingsService()
    {
        _settingsDir = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
            "NIMODOT");
        _settingsPath = Path.Combine(_settingsDir, "settings.json");
        Settings = Load();
    }

    public string SettingsPath => _settingsPath;

    private AppSettings Load()
    {
        try
        {
            if (File.Exists(_settingsPath))
            {
                var json = File.ReadAllText(_settingsPath);
                var loaded = JsonSerializer.Deserialize<AppSettings>(json, JsonOptions);
                if (loaded != null)
                {
                    if (loaded.Widgets == null || loaded.Widgets.Count == 0)
                        loaded.Widgets = AppSettings.CreateDefaultWidgets();
                    if (loaded.PinnedApps == null || loaded.PinnedApps.Count == 0)
                        loaded.PinnedApps = AppSettings.CreateDefaultPinnedApps();
                    return loaded;
                }
            }
        }
        catch { }

        return new AppSettings();
    }

    public void Save(bool raiseEvent = true)
    {
        try
        {
            Directory.CreateDirectory(_settingsDir);
            var tmp = _settingsPath + ".tmp";
            var json = JsonSerializer.Serialize(Settings, JsonOptions);
            File.WriteAllText(tmp, json);
            File.Move(tmp, _settingsPath, overwrite: true);
        }
        catch { }

        if (raiseEvent)
            SettingsChanged?.Invoke(Settings);
    }

    public void NotifyChanged() => SettingsChanged?.Invoke(Settings);

    public void ResetDefaults()
    {
        Settings = new AppSettings();
        Save(true);
    }
}
