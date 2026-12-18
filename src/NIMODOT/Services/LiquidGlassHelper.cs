using System;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Media;
using NIMODOT.Models;

namespace NIMODOT.Services;

public record GlassPalette(
    System.Windows.Media.Color BaseTint,
    System.Windows.Media.Color SecondaryTint,
    System.Windows.Media.Color SpecularTop,
    System.Windows.Media.Color SpecularBottom,
    System.Windows.Media.Color Accent,
    System.Windows.Media.Color AccentGlow,
    System.Windows.Media.Color TextPrimary,
    System.Windows.Media.Color TextSecondary,
    System.Windows.Media.Color ChipBackground,
    System.Windows.Media.Color SheenColor,
    bool IsLight);

public static class LiquidGlassHelper
{
    public static event Action? ThemeChanged;

    public static GlassPalette CurrentPalette { get; private set; } = GetPalette(GlassTheme.Obsidian, 0.62);

    public static bool IsWindows11 => Environment.OSVersion.Version.Build >= 22000;

    public static GlassPalette GetPalette(GlassTheme theme, double opacity)
    {
        byte alpha = (byte)Math.Clamp((int)(opacity * 255), 55, 240);
        byte alphaSoft = (byte)Math.Clamp((int)(opacity * 190), 30, 200);

        return theme switch
        {
            GlassTheme.FrostedLight => new GlassPalette(
                BaseTint: System.Windows.Media.Color.FromArgb(alpha, 242, 246, 255),
                SecondaryTint: System.Windows.Media.Color.FromArgb(alphaSoft, 224, 234, 250),
                SpecularTop: System.Windows.Media.Color.FromArgb(220, 255, 255, 255),
                SpecularBottom: System.Windows.Media.Color.FromArgb(95, 175, 195, 225),
                Accent: System.Windows.Media.Color.FromRgb(59, 130, 246),
                AccentGlow: System.Windows.Media.Color.FromArgb(110, 59, 130, 246),
                TextPrimary: System.Windows.Media.Color.FromRgb(18, 22, 34),
                TextSecondary: System.Windows.Media.Color.FromArgb(190, 52, 62, 82),
                ChipBackground: System.Windows.Media.Color.FromArgb(110, 255, 255, 255),
                SheenColor: System.Windows.Media.Color.FromArgb(95, 255, 255, 255),
                IsLight: true),

            GlassTheme.Aurora => new GlassPalette(
                BaseTint: System.Windows.Media.Color.FromArgb(alpha, 16, 22, 42),
                SecondaryTint: System.Windows.Media.Color.FromArgb(alphaSoft, 34, 20, 58),
                SpecularTop: System.Windows.Media.Color.FromArgb(150, 147, 232, 255),
                SpecularBottom: System.Windows.Media.Color.FromArgb(80, 192, 132, 252),
                Accent: System.Windows.Media.Color.FromRgb(94, 234, 212),
                AccentGlow: System.Windows.Media.Color.FromArgb(120, 129, 140, 248),
                TextPrimary: System.Windows.Media.Color.FromRgb(243, 247, 255),
                TextSecondary: System.Windows.Media.Color.FromArgb(185, 186, 205, 235),
                ChipBackground: System.Windows.Media.Color.FromArgb(52, 255, 255, 255),
                SheenColor: System.Windows.Media.Color.FromArgb(72, 125, 249, 255),
                IsLight: false),

            GlassTheme.Crimson => new GlassPalette(
                BaseTint: System.Windows.Media.Color.FromArgb(alpha, 24, 14, 18),
                SecondaryTint: System.Windows.Media.Color.FromArgb(alphaSoft, 46, 16, 26),
                SpecularTop: System.Windows.Media.Color.FromArgb(145, 255, 168, 184),
                SpecularBottom: System.Windows.Media.Color.FromArgb(70, 239, 68, 68),
                Accent: System.Windows.Media.Color.FromRgb(244, 63, 94),
                AccentGlow: System.Windows.Media.Color.FromArgb(120, 244, 63, 94),
                TextPrimary: System.Windows.Media.Color.FromRgb(255, 244, 246),
                TextSecondary: System.Windows.Media.Color.FromArgb(190, 224, 186, 196),
                ChipBackground: System.Windows.Media.Color.FromArgb(46, 255, 255, 255),
                SheenColor: System.Windows.Media.Color.FromArgb(70, 251, 113, 133),
                IsLight: false),

            GlassTheme.Emerald => new GlassPalette(
                BaseTint: System.Windows.Media.Color.FromArgb(alpha, 12, 24, 22),
                SecondaryTint: System.Windows.Media.Color.FromArgb(alphaSoft, 16, 40, 34),
                SpecularTop: System.Windows.Media.Color.FromArgb(145, 167, 243, 208),
                SpecularBottom: System.Windows.Media.Color.FromArgb(72, 16, 185, 129),
                Accent: System.Windows.Media.Color.FromRgb(52, 211, 153),
                AccentGlow: System.Windows.Media.Color.FromArgb(115, 16, 185, 129),
                TextPrimary: System.Windows.Media.Color.FromRgb(236, 253, 245),
                TextSecondary: System.Windows.Media.Color.FromArgb(190, 172, 222, 204),
                ChipBackground: System.Windows.Media.Color.FromArgb(46, 255, 255, 255),
                SheenColor: System.Windows.Media.Color.FromArgb(68, 110, 231, 183),
                IsLight: false),

            _ => new GlassPalette( // Obsidian
                BaseTint: System.Windows.Media.Color.FromArgb(alpha, 16, 18, 26),
                SecondaryTint: System.Windows.Media.Color.FromArgb(alphaSoft, 26, 30, 44),
                SpecularTop: System.Windows.Media.Color.FromArgb(145, 255, 255, 255),
                SpecularBottom: System.Windows.Media.Color.FromArgb(52, 255, 255, 255),
                Accent: System.Windows.Media.Color.FromRgb(125, 211, 252),
                AccentGlow: System.Windows.Media.Color.FromArgb(110, 125, 211, 252),
                TextPrimary: System.Windows.Media.Color.FromRgb(245, 247, 252),
                TextSecondary: System.Windows.Media.Color.FromArgb(180, 186, 196, 214),
                ChipBackground: System.Windows.Media.Color.FromArgb(44, 255, 255, 255),
                SheenColor: System.Windows.Media.Color.FromArgb(66, 255, 255, 255),
                IsLight: false)
        };
    }

    public static void ApplyGlobalTheme(AppSettings settings)
    {
        CurrentPalette = GetPalette(settings.Theme, settings.GlassOpacity);
        var p = CurrentPalette;

        var res = System.Windows.Application.Current?.Resources;
        if (res != null)
        {
            res["GlassAccentColor"] = p.Accent;
            res["GlassAccentBrush"] = new SolidColorBrush(p.Accent);
            res["GlassTextPrimaryBrush"] = new SolidColorBrush(p.TextPrimary);
            res["GlassTextSecondaryBrush"] = new SolidColorBrush(p.TextSecondary);
            res["GlassChipBrush"] = new SolidColorBrush(p.ChipBackground);
            res["GlassBaseBrush"] = new SolidColorBrush(p.BaseTint);
        }

        ThemeChanged?.Invoke();
    }

    /// <summary>
    /// Applies OS-level DWM blur behind a transparent WPF window.
    /// For shaped floating windows (Dynamic Island pill / Dock / Widgets), we prefer
    /// WPF layered transparency + LiquidGlassSurface specular refraction so rounded corners
    /// never show rectangular acrylic artifacts. Full rectangular windows (Settings Hub)
    /// can safely opt in to full OS AcrylicBlurBehind.
    /// </summary>
    public static void EnableWindowBackdropBlur(Window window, bool enable, bool useAcrylic = false, byte tintAlpha = 0x35)
    {
        try
        {
            var hwnd = new WindowInteropHelper(window).Handle;
            if (hwnd == IntPtr.Zero) return;

            var accent = new NativeMethods.AccentPolicy
            {
                AccentState = !enable
                    ? NativeMethods.AccentState.ACCENT_DISABLED
                    : (useAcrylic
                        ? NativeMethods.AccentState.ACCENT_ENABLE_ACRYLICBLURBEHIND
                        : NativeMethods.AccentState.ACCENT_ENABLE_BLURBEHIND),
                AccentFlags = 2,
                GradientColor = (tintAlpha << 24) | 0x161210 // ABGR subtle dark glass
            };

            var size = Marshal.SizeOf(accent);
            var ptr = Marshal.AllocHGlobal(size);
            try
            {
                Marshal.StructureToPtr(accent, ptr, false);
                var data = new NativeMethods.WindowCompositionAttributeData
                {
                    Attribute = NativeMethods.WCA_ACCENT_POLICY,
                    Data = ptr,
                    SizeOfData = size
                };
                NativeMethods.SetWindowCompositionAttribute(hwnd, ref data);
            }
            finally
            {
                Marshal.FreeHGlobal(ptr);
            }
        }
        catch { }
    }
}
