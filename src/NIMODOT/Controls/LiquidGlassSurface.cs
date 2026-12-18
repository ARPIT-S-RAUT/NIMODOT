using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using NIMODOT.Services;

namespace NIMODOT.Controls;

public class LiquidGlassSurface : ContentControl
{
    public static readonly DependencyProperty GlassCornerRadiusProperty =
        DependencyProperty.Register(
            nameof(GlassCornerRadius),
            typeof(CornerRadius),
            typeof(LiquidGlassSurface),
            new PropertyMetadata(new CornerRadius(20)));

    public static readonly DependencyProperty EnableSheenProperty =
        DependencyProperty.Register(
            nameof(EnableSheen),
            typeof(bool),
            typeof(LiquidGlassSurface),
            new PropertyMetadata(true));

    public static readonly DependencyProperty EnableSpecularProperty =
        DependencyProperty.Register(
            nameof(EnableSpecular),
            typeof(bool),
            typeof(LiquidGlassSurface),
            new PropertyMetadata(true));

    public CornerRadius GlassCornerRadius
    {
        get => (CornerRadius)GetValue(GlassCornerRadiusProperty);
        set => SetValue(GlassCornerRadiusProperty, value);
    }

    public bool EnableSheen
    {
        get => (bool)GetValue(EnableSheenProperty);
        set => SetValue(EnableSheenProperty, value);
    }

    public bool EnableSpecular
    {
        get => (bool)GetValue(EnableSpecularProperty);
        set => SetValue(EnableSpecularProperty, value);
    }

    private Border? _outerShell;
    private Border? _baseTintLayer;
    private Border? _topCausticLayer;
    private Border? _cursorSheenLayer;
    private Border? _innerRimLayer;
    private RadialGradientBrush? _sheenBrush;

    static LiquidGlassSurface()
    {
        DefaultStyleKeyProperty.OverrideMetadata(
            typeof(LiquidGlassSurface),
            new FrameworkPropertyMetadata(typeof(LiquidGlassSurface)));
    }

    public LiquidGlassSurface()
    {
        MouseMove += OnSurfaceMouseMove;
        MouseLeave += OnSurfaceMouseLeave;
        Loaded += (_, _) =>
        {
            LiquidGlassHelper.ThemeChanged -= ApplyPalette;
            LiquidGlassHelper.ThemeChanged += ApplyPalette;
            ApplyPalette();
        };
        Unloaded += (_, _) => LiquidGlassHelper.ThemeChanged -= ApplyPalette;
    }

    public override void OnApplyTemplate()
    {
        base.OnApplyTemplate();
        _outerShell = GetTemplateChild("PART_OuterShell") as Border;
        _baseTintLayer = GetTemplateChild("PART_BaseTintLayer") as Border;
        _topCausticLayer = GetTemplateChild("PART_TopCausticLayer") as Border;
        _cursorSheenLayer = GetTemplateChild("PART_CursorSheenLayer") as Border;
        _innerRimLayer = GetTemplateChild("PART_InnerRimLayer") as Border;
        ApplyPalette();
    }

    public void ApplyPalette()
    {
        if (_outerShell == null || _baseTintLayer == null || _topCausticLayer == null ||
            _cursorSheenLayer == null || _innerRimLayer == null)
            return;

        var p = LiquidGlassHelper.CurrentPalette;

        _baseTintLayer.Background = new LinearGradientBrush(
            p.BaseTint,
            p.SecondaryTint,
            new System.Windows.Point(0, 0),
            new System.Windows.Point(1, 1));

        _outerShell.BorderBrush = EnableSpecular
            ? new LinearGradientBrush(
                p.SpecularTop,
                p.SpecularBottom,
                new System.Windows.Point(0.2, 0),
                new System.Windows.Point(0.8, 1))
            : new SolidColorBrush(System.Windows.Media.Color.FromArgb(40, 255, 255, 255));

        _innerRimLayer.BorderBrush = new LinearGradientBrush(
            System.Windows.Media.Color.FromArgb((byte)(p.IsLight ? 140 : 48), 255, 255, 255),
            System.Windows.Media.Color.FromArgb(0, 255, 255, 255),
            new System.Windows.Point(0.5, 0),
            new System.Windows.Point(0.5, 0.8));

        _topCausticLayer.Background = new LinearGradientBrush(
            System.Windows.Media.Color.FromArgb((byte)(p.IsLight ? 120 : 52), 255, 255, 255),
            System.Windows.Media.Color.FromArgb(0, 255, 255, 255),
            new System.Windows.Point(0.5, 0),
            new System.Windows.Point(0.5, 1));

        _sheenBrush = new RadialGradientBrush
        {
            RadiusX = 0.52,
            RadiusY = 0.65,
            GradientStops = new GradientStopCollection
            {
                new GradientStop(p.SheenColor, 0.0),
                new GradientStop(System.Windows.Media.Color.FromArgb(0, p.SheenColor.R, p.SheenColor.G, p.SheenColor.B), 1.0)
            }
        };
        _cursorSheenLayer.Background = _sheenBrush;
    }

    private void OnSurfaceMouseMove(object sender, System.Windows.Input.MouseEventArgs e)
    {
        if (_cursorSheenLayer == null) return;
        if (!EnableSheen || _sheenBrush == null || ActualWidth <= 1 || ActualHeight <= 1)
        {
            _cursorSheenLayer.Opacity = 0;
            return;
        }

        var pos = e.GetPosition(this);
        var rel = new System.Windows.Point(pos.X / ActualWidth, pos.Y / ActualHeight);
        _sheenBrush.Center = rel;
        _sheenBrush.GradientOrigin = rel;
        _cursorSheenLayer.Opacity = 0.72;
    }

    private void OnSurfaceMouseLeave(object sender, System.Windows.Input.MouseEventArgs e)
    {
        if (_cursorSheenLayer != null)
            _cursorSheenLayer.Opacity = 0;
    }
}
