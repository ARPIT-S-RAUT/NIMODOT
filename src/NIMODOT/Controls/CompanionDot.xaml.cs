using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Threading;
using NIMODOT.Models;
using NIMODOT.Services;

namespace NIMODOT.Controls;

public partial class CompanionDot : System.Windows.Controls.UserControl
{
    private readonly DispatcherTimer _lifeTimer;
    private readonly Random _rng = new();
    private double _phase;
    private double _nextBlinkIn = 3.2;
    private bool _isPlayingMusic;
    private bool _isCharging;
    private double _cpuPercent;
    private bool _isSleeping;
    private bool _followCursor = true;
    private bool _reactToMusic = true;
    private CompanionMoodMode _moodMode = CompanionMoodMode.Auto;
    private double _blushTimer;
    private bool _hovered;

    public event Action<string>? Petted;

    public string CurrentMoodLabel { get; private set; } = "Vibing";

    public CompanionDot()
    {
        InitializeComponent();

        _lifeTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(45) };
        _lifeTimer.Tick += OnLifeTick;
        Loaded += (_, _) => _lifeTimer.Start();
        Unloaded += (_, _) => _lifeTimer.Stop();
    }

    public void ApplySettings(AppSettings settings)
    {
        _followCursor = settings.CompanionFollowCursor;
        _reactToMusic = settings.CompanionReactToMusic;
        _isSleeping = settings.CompanionSleeping || settings.CompanionMood == CompanionMoodMode.Sleepy;
        _moodMode = settings.CompanionMood;
        UpdateAppearance();
    }

    public void UpdateContext(bool isPlayingMusic, double cpuPercent, bool isCharging)
    {
        _isPlayingMusic = isPlayingMusic;
        _cpuPercent = cpuPercent;
        _isCharging = isCharging;
        UpdateAppearance();
    }

    private void UpdateAppearance()
    {
        if (_isSleeping)
        {
            CurrentMoodLabel = "Snoozing";
            OpenEyes.Visibility = Visibility.Collapsed;
            ClosedEyes.Visibility = Visibility.Visible;
            SleepBadge.Visibility = Visibility.Visible;
            SetAuraColor(System.Windows.Media.Color.FromArgb(120, 129, 140, 248));
            return;
        }

        OpenEyes.Visibility = Visibility.Visible;
        ClosedEyes.Visibility = _blushTimer > 0 ? Visibility.Visible : Visibility.Collapsed;
        if (_blushTimer > 0)
            OpenEyes.Visibility = Visibility.Collapsed;
        SleepBadge.Visibility = Visibility.Collapsed;

        if (_moodMode == CompanionMoodMode.Happy || _blushTimer > 0)
        {
            CurrentMoodLabel = "Happy!";
            SetAuraColor(System.Windows.Media.Color.FromArgb(190, 244, 114, 182));
        }
        else if (_moodMode == CompanionMoodMode.Focused || (_moodMode == CompanionMoodMode.Auto && _cpuPercent >= 68))
        {
            CurrentMoodLabel = _cpuPercent >= 68 ? "Working hard" : "Focused";
            SetAuraColor(System.Windows.Media.Color.FromArgb(185, 251, 191, 36));
        }
        else if (_isPlayingMusic && _reactToMusic)
        {
            CurrentMoodLabel = "Jamming";
            SetAuraColor(System.Windows.Media.Color.FromArgb(195, 52, 211, 153));
        }
        else if (_isCharging && _moodMode == CompanionMoodMode.Auto)
        {
            CurrentMoodLabel = "Recharging";
            SetAuraColor(System.Windows.Media.Color.FromArgb(170, 94, 234, 212));
        }
        else
        {
            var accent = LiquidGlassHelper.CurrentPalette.Accent;
            CurrentMoodLabel = _moodMode == CompanionMoodMode.Chill ? "Chilling" : "Ready";
            SetAuraColor(System.Windows.Media.Color.FromArgb(165, accent.R, accent.G, accent.B));
        }
    }

    private void SetAuraColor(System.Windows.Media.Color c)
    {
        AuraInner.Color = c;
        AuraOuter.Color = System.Windows.Media.Color.FromArgb(0, c.R, c.G, c.B);
        RimTop.Color = System.Windows.Media.Color.FromArgb(225, c.R, c.G, c.B);
        RimBottom.Color = System.Windows.Media.Color.FromArgb(75, c.R, c.G, c.B);
    }

    private void OnLifeTick(object? sender, EventArgs e)
    {
        const double dt = 0.045;
        _phase += dt * (_isSleeping ? 1.5 : (_isPlayingMusic && _reactToMusic ? 6.8 : 2.6));

        // Breathing / music bounce
        if (_isSleeping)
        {
            SquishScale.ScaleX = 1.0 + Math.Sin(_phase) * 0.035;
            SquishScale.ScaleY = 1.0 - Math.Sin(_phase) * 0.045;
            BounceOffset.Y = Math.Sin(_phase) * 0.8;
            SleepBadge.Opacity = 0.4 + 0.5 * (0.5 + 0.5 * Math.Sin(_phase * 1.2));
        }
        else if (_isPlayingMusic && _reactToMusic)
        {
            var hop = Math.Abs(Math.Sin(_phase));
            BounceOffset.Y = -hop * 2.6;
            SquishScale.ScaleX = 1.0 + (1.0 - hop) * 0.07;
            SquishScale.ScaleY = 1.0 - (1.0 - hop) * 0.06;
        }
        else
        {
            SquishScale.ScaleX = 1.0 + Math.Sin(_phase) * 0.025;
            SquishScale.ScaleY = 1.0 - Math.Sin(_phase) * 0.025;
            BounceOffset.Y = Math.Sin(_phase) * 1.1;
        }

        // Blush fade
        if (_blushTimer > 0)
        {
            _blushTimer -= dt;
            BlushCheeks.Opacity = Math.Clamp(_blushTimer / 0.5, 0, 1);
            if (_blushTimer <= 0)
                UpdateAppearance();
        }
        else if (_hovered && !_isSleeping)
        {
            BlushCheeks.Opacity = 0.4;
        }
        else
        {
            BlushCheeks.Opacity = 0;
        }

        // Natural blink cycle
        if (!_isSleeping && _blushTimer <= 0)
        {
            _nextBlinkIn -= dt;
            if (_nextBlinkIn <= 0)
            {
                TriggerBlink();
                _nextBlinkIn = 2.4 + _rng.NextDouble() * 3.8;
            }
        }

        // Cursor-tracking gaze
        if (_followCursor && !_isSleeping && IsVisible)
        {
            try
            {
                if (NativeMethods.GetCursorPos(out var pt))
                {
                    var center = PointToScreen(new System.Windows.Point(ActualWidth / 2, ActualHeight / 2));
                    var dx = pt.X - center.X;
                    var dy = pt.Y - center.Y;
                    var dist = Math.Sqrt(dx * dx + dy * dy);
                    if (dist > 4)
                    {
                        var reach = Math.Min(1.0, dist / 260.0);
                        GazeOffset.X = GazeOffset.X * 0.72 + (dx / dist) * 3.2 * reach * 0.28;
                        GazeOffset.Y = GazeOffset.Y * 0.72 + (dy / dist) * 2.2 * reach * 0.28;
                    }
                }
            }
            catch { }
        }
        else
        {
            GazeOffset.X *= 0.85;
            GazeOffset.Y *= 0.85;
        }
    }

    private void TriggerBlink()
    {
        var blink = new DoubleAnimationUsingKeyFrames { Duration = TimeSpan.FromMilliseconds(160) };
        blink.KeyFrames.Add(new LinearDoubleKeyFrame(1.0, KeyTime.FromPercent(0)));
        blink.KeyFrames.Add(new LinearDoubleKeyFrame(0.12, KeyTime.FromPercent(0.45)));
        blink.KeyFrames.Add(new LinearDoubleKeyFrame(1.0, KeyTime.FromPercent(1)));
        LeftEyeBlink.BeginAnimation(ScaleTransform.ScaleYProperty, blink);
        RightEyeBlink.BeginAnimation(ScaleTransform.ScaleYProperty, blink);
    }

    private void OnPetClicked(object sender, MouseButtonEventArgs e)
    {
        e.Handled = true;
        _blushTimer = 1.6;
        UpdateAppearance();

        var pop = new DoubleAnimationUsingKeyFrames { Duration = TimeSpan.FromMilliseconds(260) };
        pop.KeyFrames.Add(new LinearDoubleKeyFrame(1.0, KeyTime.FromPercent(0)));
        pop.KeyFrames.Add(new LinearDoubleKeyFrame(1.28, KeyTime.FromPercent(0.35)));
        pop.KeyFrames.Add(new LinearDoubleKeyFrame(0.94, KeyTime.FromPercent(0.7)));
        pop.KeyFrames.Add(new LinearDoubleKeyFrame(1.0, KeyTime.FromPercent(1)));
        SquishScale.BeginAnimation(ScaleTransform.ScaleXProperty, pop);
        SquishScale.BeginAnimation(ScaleTransform.ScaleYProperty, pop);

        var msgs = _isSleeping
            ? new[] { "zzZ… five more mins…", "mrrp…?", "cozy mode~" }
            : new[] { "Hey! That tickles ✨", "You've got this!", "Nimo approves!", "Boop! (•‿•)", "Ready to flow~" };
        Petted?.Invoke(msgs[_rng.Next(msgs.Length)]);
    }

    private void OnPetHoverEnter(object sender, System.Windows.Input.MouseEventArgs e) => _hovered = true;
    private void OnPetHoverLeave(object sender, System.Windows.Input.MouseEventArgs e) => _hovered = false;
}
