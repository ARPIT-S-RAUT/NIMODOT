using System;
using System.Windows;
using System.Windows.Media.Animation;

namespace NIMODOT.Helpers;

public static class SpringAnimator
{
    public static readonly IEasingFunction FluidEase = new CubicEase { EasingMode = EasingMode.EaseOut };

    public static IEasingFunction CreateElasticEase(double springiness = 3.5, int oscillations = 1)
    {
        return new ElasticEase
        {
            EasingMode = EasingMode.EaseOut,
            Oscillations = oscillations,
            Springiness = springiness
        };
    }

    public static IEasingFunction CreateBackEase(double amplitude = 0.28)
    {
        return new BackEase
        {
            EasingMode = EasingMode.EaseOut,
            Amplitude = amplitude
        };
    }

    public static void AnimateProperty(
        UIElement target,
        DependencyProperty property,
        double to,
        double durationMs = 340,
        IEasingFunction? easing = null,
        Action? completed = null)
    {
        var anim = new DoubleAnimation
        {
            To = to,
            Duration = TimeSpan.FromMilliseconds(durationMs),
            EasingFunction = easing ?? new QuarticEase { EasingMode = EasingMode.EaseOut }
        };

        if (completed != null)
            anim.Completed += (_, _) => completed();

        target.BeginAnimation(property, anim, HandoffBehavior.SnapshotAndReplace);
    }

    public static void AnimateCornerRadius(
        System.Windows.Controls.Border target,
        CornerRadius to,
        double durationMs = 300)
    {
        // CornerRadius isn't directly animatable with DoubleAnimation; animate smoothly on next frame via composition timer or direct lerp.
        var from = target.CornerRadius;
        var start = Environment.TickCount64;
        var dur = Math.Max(16, durationMs);

        EventHandler? handler = null;
        handler = (_, _) =>
        {
            var elapsed = Environment.TickCount64 - start;
            var t = Math.Clamp(elapsed / dur, 0.0, 1.0);
            // Smooth EaseOutQuart
            var k = 1.0 - Math.Pow(1.0 - t, 4);
            target.CornerRadius = new CornerRadius(
                from.TopLeft + (to.TopLeft - from.TopLeft) * k,
                from.TopRight + (to.TopRight - from.TopRight) * k,
                from.BottomRight + (to.BottomRight - from.BottomRight) * k,
                from.BottomLeft + (to.BottomLeft - from.BottomLeft) * k);

            if (t >= 1.0)
                System.Windows.Media.CompositionTarget.Rendering -= handler;
        };

        System.Windows.Media.CompositionTarget.Rendering += handler;
    }
}
