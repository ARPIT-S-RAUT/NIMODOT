using System;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Threading;

namespace NIMODOT.Services;

public class SystemSnapshot
{
    public double CpuPercent { get; set; }
    public double RamPercent { get; set; }
    public double RamUsedGb { get; set; }
    public double RamTotalGb { get; set; }
    public bool HasBattery { get; set; }
    public int BatteryPercent { get; set; }
    public bool IsCharging { get; set; }
    public int VolumePercent { get; set; } = 60;
    public bool IsMuted { get; set; }
    public string ActiveWindowTitle { get; set; } = "Desktop";
}

public class SystemMonitorService : IDisposable
{
    private readonly DispatcherTimer _timer;
    private ulong _prevIdle;
    private ulong _prevKernel;
    private ulong _prevUser;
    private bool _hasPrevCpu;
    private readonly IAudioEndpointVolume? _endpointVolume;

    public SystemSnapshot Latest { get; private set; } = new();
    public event Action<SystemSnapshot>? Updated;

    public SystemMonitorService()
    {
        _endpointVolume = TryCreateAudioEndpointVolume();
        Sample();

        _timer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1.2) };
        _timer.Tick += (_, _) => Sample();
        _timer.Start();
    }

    public void Sample()
    {
        var snap = new SystemSnapshot
        {
            CpuPercent = ReadCpuPercent()
        };

        var mem = new NativeMethods.MEMORYSTATUSEX();
        if (NativeMethods.GlobalMemoryStatusEx(mem))
        {
            snap.RamPercent = mem.dwMemoryLoad;
            snap.RamTotalGb = mem.ullTotalPhys / (1024.0 * 1024.0 * 1024.0);
            snap.RamUsedGb = (mem.ullTotalPhys - mem.ullAvailPhys) / (1024.0 * 1024.0 * 1024.0);
        }

        var power = System.Windows.Forms.SystemInformation.PowerStatus;
        if (power.BatteryChargeStatus != System.Windows.Forms.BatteryChargeStatus.NoSystemBattery &&
            power.BatteryChargeStatus != System.Windows.Forms.BatteryChargeStatus.Unknown)
        {
            snap.HasBattery = true;
            snap.BatteryPercent = Math.Clamp((int)Math.Round(power.BatteryLifePercent * 100), 0, 100);
            snap.IsCharging = power.PowerLineStatus == System.Windows.Forms.PowerLineStatus.Online;
        }
        else
        {
            snap.HasBattery = false;
            snap.BatteryPercent = 100;
            snap.IsCharging = true;
        }

        try
        {
            if (_endpointVolume != null)
            {
                _endpointVolume.GetMasterVolumeLevelScalar(out float level);
                _endpointVolume.GetMute(out bool muted);
                snap.VolumePercent = Math.Clamp((int)Math.Round(level * 100f), 0, 100);
                snap.IsMuted = muted;
            }
        }
        catch { }

        snap.ActiveWindowTitle = ReadActiveWindowTitle();

        Latest = snap;
        Updated?.Invoke(snap);
    }

    public void SetVolume(int percent)
    {
        percent = Math.Clamp(percent, 0, 100);
        try
        {
            if (_endpointVolume != null)
            {
                Guid ctx = Guid.Empty;
                _endpointVolume.SetMasterVolumeLevelScalar(percent / 100f, ref ctx);
                if (percent > 0)
                    _endpointVolume.SetMute(false, ref ctx);
                Latest.VolumePercent = percent;
                Latest.IsMuted = percent == 0;
                Updated?.Invoke(Latest);
            }
        }
        catch { }
    }

    public void ToggleMute()
    {
        try
        {
            if (_endpointVolume != null)
            {
                Guid ctx = Guid.Empty;
                _endpointVolume.GetMute(out bool muted);
                _endpointVolume.SetMute(!muted, ref ctx);
                Latest.IsMuted = !muted;
                Updated?.Invoke(Latest);
                return;
            }
        }
        catch { }

        NativeMethods.TapKey(NativeMethods.VK_VOLUME_MUTE);
    }

    public void StepVolume(bool up)
    {
        NativeMethods.TapKey(up ? NativeMethods.VK_VOLUME_UP : NativeMethods.VK_VOLUME_DOWN);
        Sample();
    }

    private double ReadCpuPercent()
    {
        if (!NativeMethods.GetSystemTimes(out var idle, out var kernel, out var user))
            return 0;

        ulong i = idle.ToUInt64();
        ulong k = kernel.ToUInt64();
        ulong u = user.ToUInt64();

        if (!_hasPrevCpu)
        {
            _prevIdle = i;
            _prevKernel = k;
            _prevUser = u;
            _hasPrevCpu = true;
            return 0;
        }

        ulong idleDelta = i - _prevIdle;
        ulong totalDelta = (k - _prevKernel) + (u - _prevUser);

        _prevIdle = i;
        _prevKernel = k;
        _prevUser = u;

        if (totalDelta == 0) return Latest.CpuPercent;
        double busy = 1.0 - (double)idleDelta / totalDelta;
        return Math.Clamp(busy * 100.0, 0, 100);
    }

    private static string ReadActiveWindowTitle()
    {
        var hwnd = NativeMethods.GetForegroundWindow();
        if (hwnd == IntPtr.Zero) return "Desktop";
        int len = NativeMethods.GetWindowTextLength(hwnd);
        if (len <= 0) return "Desktop";
        var sb = new StringBuilder(len + 1);
        NativeMethods.GetWindowText(hwnd, sb, sb.Capacity);
        var title = sb.ToString().Trim();
        return string.IsNullOrWhiteSpace(title) ? "Desktop" : title;
    }

    public void Dispose()
    {
        _timer.Stop();
    }

    // Minimal CoreAudio COM bindings for real Windows volume slider
    private static IAudioEndpointVolume? TryCreateAudioEndpointVolume()
    {
        try
        {
            var enumeratorType = Type.GetTypeFromCLSID(new Guid("BCDE0395-E52F-467C-8E3D-C4579291692E"));
            if (enumeratorType == null) return null;
            var enumerator = (IMMDeviceEnumerator)Activator.CreateInstance(enumeratorType)!;
            enumerator.GetDefaultAudioEndpoint(0 /* eRender */, 1 /* eMultimedia */, out var device);
            var iid = typeof(IAudioEndpointVolume).GUID;
            device.Activate(ref iid, 23 /* CLSCTX_ALL */, IntPtr.Zero, out var obj);
            return obj as IAudioEndpointVolume;
        }
        catch
        {
            return null;
        }
    }

    [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IMMDeviceEnumerator
    {
        int EnumAudioEndpoints(int dataFlow, int stateMask, out IntPtr devices);
        int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice endpoint);
    }

    [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IMMDevice
    {
        int Activate(ref Guid iid, int clsCtx, IntPtr activationParams, [MarshalAs(UnmanagedType.IUnknown)] out object interfacePointer);
    }

    [ComImport, Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IAudioEndpointVolume
    {
        int RegisterControlChangeNotify(IntPtr notify);
        int UnregisterControlChangeNotify(IntPtr notify);
        int GetChannelCount(out int count);
        int SetMasterVolumeLevel(float levelDb, ref Guid eventContext);
        int SetMasterVolumeLevelScalar(float level, ref Guid eventContext);
        int GetMasterVolumeLevel(out float levelDb);
        int GetMasterVolumeLevelScalar(out float level);
        int SetChannelVolumeLevel(uint channel, float levelDb, ref Guid eventContext);
        int SetChannelVolumeLevelScalar(uint channel, float level, ref Guid eventContext);
        int GetChannelVolumeLevel(uint channel, out float levelDb);
        int GetChannelVolumeLevelScalar(uint channel, out float level);
        int SetMute([MarshalAs(UnmanagedType.Bool)] bool isMuted, ref Guid eventContext);
        int GetMute([MarshalAs(UnmanagedType.Bool)] out bool isMuted);
    }
}
