using System;
using System.IO;
using System.Threading.Tasks;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using Windows.Media.Control;

namespace NIMODOT.Services;

public class MediaSnapshot
{
    public bool HasSession { get; set; }
    public bool IsPlaying { get; set; }
    public string Title { get; set; } = "Nothing playing";
    public string Artist { get; set; } = "Play music or video to see it here";
    public string SourceApp { get; set; } = "";
    public BitmapImage? Thumbnail { get; set; }
}

public class MediaService : IDisposable
{
    private GlobalSystemMediaTransportControlsSessionManager? _manager;
    private readonly DispatcherTimer _pollTimer;
    private string _lastThumbKey = "";

    public MediaSnapshot Latest { get; private set; } = new();
    public event Action<MediaSnapshot>? Updated;

    public MediaService()
    {
        _pollTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1.5) };
        _pollTimer.Tick += async (_, _) => await RefreshAsync();
        _ = InitializeAsync();
    }

    private async Task InitializeAsync()
    {
        try
        {
            _manager = await GlobalSystemMediaTransportControlsSessionManager.RequestAsync();
            if (_manager != null)
            {
                _manager.CurrentSessionChanged += async (_, _) => await RefreshAsync();
            }
            await RefreshAsync();
            _pollTimer.Start();
        }
        catch
        {
            // Fallback silently if GSMTC isn't available
        }
    }

    public async Task RefreshAsync()
    {
        try
        {
            var session = _manager?.GetCurrentSession();
            if (session == null)
            {
                Latest = new MediaSnapshot();
                Updated?.Invoke(Latest);
                return;
            }

            var props = await session.TryGetMediaPropertiesAsync();
            var playback = session.GetPlaybackInfo();
            var isPlaying = playback?.PlaybackStatus == GlobalSystemMediaTransportControlsSessionPlaybackStatus.Playing;
            var title = string.IsNullOrWhiteSpace(props?.Title) ? "Unknown Track" : props.Title.Trim();
            var artist = string.IsNullOrWhiteSpace(props?.Artist) ? (session.SourceAppUserModelId ?? "Media") : props.Artist.Trim();
            var thumbKey = $"{title}|{artist}";

            BitmapImage? thumb = Latest.Thumbnail;
            if (thumbKey != _lastThumbKey)
            {
                _lastThumbKey = thumbKey;
                thumb = await LoadThumbnailAsync(props);
            }

            Latest = new MediaSnapshot
            {
                HasSession = true,
                IsPlaying = isPlaying,
                Title = title,
                Artist = artist,
                SourceApp = CleanAppName(session.SourceAppUserModelId),
                Thumbnail = thumb
            };
            Updated?.Invoke(Latest);
        }
        catch
        {
            // Keep previous snapshot gracefully
        }
    }

    private static async Task<BitmapImage?> LoadThumbnailAsync(GlobalSystemMediaTransportControlsSessionMediaProperties? props)
    {
        try
        {
            if (props?.Thumbnail == null) return null;
            using var streamRef = await props.Thumbnail.OpenReadAsync();
            using var stream = streamRef.AsStreamForRead();
            using var ms = new MemoryStream();
            await stream.CopyToAsync(ms);
            ms.Position = 0;

            var bmp = new BitmapImage();
            bmp.BeginInit();
            bmp.CacheOption = BitmapCacheOption.OnLoad;
            bmp.DecodePixelWidth = 128;
            bmp.StreamSource = ms;
            bmp.EndInit();
            bmp.Freeze();
            return bmp;
        }
        catch
        {
            return null;
        }
    }

    public async Task TogglePlayPauseAsync()
    {
        try
        {
            var session = _manager?.GetCurrentSession();
            if (session != null)
            {
                await session.TryTogglePlayPauseAsync();
                await Task.Delay(180);
                await RefreshAsync();
                return;
            }
        }
        catch { }

        NativeMethods.TapKey(NativeMethods.VK_MEDIA_PLAY_PAUSE);
    }

    public async Task NextTrackAsync()
    {
        try
        {
            var session = _manager?.GetCurrentSession();
            if (session != null)
            {
                await session.TrySkipNextAsync();
                await Task.Delay(250);
                await RefreshAsync();
                return;
            }
        }
        catch { }

        NativeMethods.TapKey(NativeMethods.VK_MEDIA_NEXT_TRACK);
    }

    public async Task PreviousTrackAsync()
    {
        try
        {
            var session = _manager?.GetCurrentSession();
            if (session != null)
            {
                await session.TrySkipPreviousAsync();
                await Task.Delay(250);
                await RefreshAsync();
                return;
            }
        }
        catch { }

        NativeMethods.TapKey(NativeMethods.VK_MEDIA_PREV_TRACK);
    }

    private static string CleanAppName(string? aumid)
    {
        if (string.IsNullOrWhiteSpace(aumid)) return "Media";
        var s = aumid;
        var bang = s.IndexOf('!');
        if (bang > 0) s = s[..bang];
        var dot = s.LastIndexOf('.');
        if (dot >= 0 && dot < s.Length - 1) s = s[(dot + 1)..];
        return s;
    }

    public void Dispose()
    {
        _pollTimer.Stop();
    }
}
