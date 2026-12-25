"""Pydantic v2 schemas for settings, widgets, telemetry, media, and API payloads."""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

ThemeId = Literal[
    "obsidian",
    "frosted_light",
    "aurora",
    "crimson",
    "emerald",
    "cyber_neon",
    "stealth_rgb",
    "valorant_pulse",
    "matrix_acid",
    "sunset_gold",
    "dusk_peaks",
    "crimson_ridge",
    "pastel_horizon",
    "venu_sapphire",
    "notchify_oled",
    "classic",
    "instrument",
    "frosted_glass",
    "neon",
    "paper",
    "terminal",
    "brutalist",
    "aurora_prism",
    "prism_glass",
    "material",
    "mica",
    "dot_matrix",
    "hardware",
    "frutiger_aero",
    "retro_98",
    "pocket",
]

IslandStyle = Literal["floating_pill", "edge_notch", "glass_dock", "compact_bar"]
NotchSize = Literal["compact", "standard", "wide"]
CompanionMood = Literal["auto", "happy", "focused", "gaming", "chill", "sleepy"]
WidgetType = Literal["clock", "mond_clock", "system_pulse", "media_deck", "quick_note", "gaming_fps", "focus_ring", "week_calendar"]
VisualizerTheme = Literal["bars", "wave", "mirror", "dots", "orbit"]
TaskbarStyle = Literal["clear", "acrylic", "blur", "opaque", "normal"]


class WidgetConfig(BaseModel):
    id: str
    type: WidgetType
    enabled: bool = True
    left: int = 36
    top: int = 96
    locked: bool = False
    note_text: str = "Welcome to NIMODOT v0.2\nAuto-saved to SQLite!"


class PinnedApp(BaseModel):
    id: str
    name: str
    path: str
    arguments: str = ""
    glyph: str = "📁"
    accent: str = "#7DD3FC"
    sort_order: int = 0


class AppSettings(BaseModel):
    # Appearance / Liquid Glass
    theme: ThemeId = "obsidian"
    glass_opacity: float = Field(default=0.92, ge=0.30, le=0.98)
    enable_cursor_sheen: bool = True
    enable_specular_border: bool = True
    enable_animations: bool = True
    animation_speed: float = Field(default=1.0, ge=0.5, le=2.0)

    # Dynamic Island
    island_enabled: bool = True
    island_style: IslandStyle = "edge_notch"
    notch_size: NotchSize = "standard"
    island_top_offset: int = Field(default=8, ge=0, le=60)
    island_auto_expand_hover: bool = True
    island_show_clock: bool = True
    island_show_visualizer: bool = True
    island_show_privacy_dots: bool = True
    island_show_shortcuts_hint: bool = True
    settings_background: str = "auto"  # "auto", "none", or filename inside assets/backgrounds
    visualizer_theme: VisualizerTheme = "bars"
    island_show_fps_pill: bool = False
    media_cover_glow: bool = True
    pomodoro_minutes: int = Field(default=25, ge=1, le=120)

    # Gaming Mode / FPS Monitor
    gaming_mode_auto: bool = True
    gaming_fps_overlay: bool = False
    gaming_show_gpu: bool = True

    # Live Wallpaper (.mp4 <= 50 MB)
    live_wallpaper_enabled: bool = False
    live_wallpaper_path: str = ""
    live_wallpaper_muted: bool = True
    live_wallpaper_pause_fullscreen: bool = True

    # Capture (Screenshot & Screen Recording)
    capture_directory: str = ""  # Empty defaults to ~/Videos/Captures

    # Discord Integration
    discord_client_id: str = ""
    discord_mute_hotkey: str = "ctrl+shift+m"
    discord_deafen_hotkey: str = "ctrl+shift+d"

    # Update Checker
    check_updates_automatically: bool = True

    # Companion (Nimo Bot)
    companion_enabled: bool = True
    companion_name: str = "Nimo"
    companion_mood: CompanionMood = "auto"
    companion_follow_cursor: bool = True
    companion_react_music: bool = True
    companion_sleeping: bool = False
    pet_count: int = 0

    # Desktop Widgets
    widgets_enabled: bool = True

    # Native Windows Taskbar & Shell Styling (TranslucentTB-style)
    taskbar_style: TaskbarStyle = "clear"
    taskbar_opacity: float = Field(default=0.55, ge=0.0, le=1.0)
    taskbar_dynamic_maximized: bool = True
    taskbar_tint_from_theme: bool = True
    taskbar_match_media_color: bool = True
    taskbar_style_start_menu: bool = True
    taskbar_style_control_center: bool = True
    taskbar_style_tray_overflow: bool = True

    # General / API
    launch_at_startup: bool = False
    api_enabled: bool = True
    api_port: int = Field(default=8765, ge=1024, le=65535)
    first_run_completed: bool = False


class SystemTelemetry(BaseModel):
    cpu_percent: float = 0.0
    ram_percent: float = 0.0
    ram_used_gb: float = 0.0
    ram_total_gb: float = 0.0
    gpu_percent: float | None = None
    gpu_temp_c: float | None = None
    gpu_name: str = ""
    fps_estimate: float = 0.0
    frame_time_ms: float = 0.0
    fps_source: str = "DWM Hz"
    refresh_hz: int = 60
    fullscreen_app: bool = False
    active_window: str = "Desktop"
    has_battery: bool = False
    battery_percent: int = 100
    is_charging: bool = True
    net_down_mbps: float = 0.0
    net_up_mbps: float = 0.0
    volume_percent: int = 60
    is_muted: bool = False
    timestamp: float = 0.0


class MediaState(BaseModel):
    has_session: bool = False
    is_playing: bool = False
    title: str = "Nothing playing"
    artist: str = "Play Spotify, YouTube or any media app"
    source_app: str = ""
    cover_color: str = ""  # Dominant hex color extracted from album art
    position_s: float = 0.0
    duration_s: float = 0.0
    thumbnail_path: str = ""  # Cached local PNG path (not serialized as huge base64)


class ShelfItem(BaseModel):
    id: int | None = None
    path: str
    name: str
    added_at: float = 0.0


class SettingsPatch(BaseModel):
    """Partial update payload accepted by PATCH /api/settings."""
    theme: ThemeId | None = None
    glass_opacity: float | None = Field(default=None, ge=0.25, le=0.95)
    enable_cursor_sheen: bool | None = None
    enable_specular_border: bool | None = None
    enable_animations: bool | None = None
    island_enabled: bool | None = None
    island_style: IslandStyle | None = None
    notch_size: NotchSize | None = None
    settings_background: str | None = None
    island_top_offset: int | None = Field(default=None, ge=0, le=60)
    island_auto_expand_hover: bool | None = None
    island_show_clock: bool | None = None
    island_show_visualizer: bool | None = None
    island_show_fps_pill: bool | None = None
    gaming_mode_auto: bool | None = None
    gaming_fps_overlay: bool | None = None
    companion_enabled: bool | None = None
    companion_name: str | None = None
    companion_mood: CompanionMood | None = None
    companion_follow_cursor: bool | None = None
    companion_react_music: bool | None = None
    companion_sleeping: bool | None = None
    widgets_enabled: bool | None = None
    taskbar_style: TaskbarStyle | None = None
    taskbar_opacity: float | None = Field(default=None, ge=0.0, le=1.0)
    taskbar_dynamic_maximized: bool | None = None
    taskbar_tint_from_theme: bool | None = None
    taskbar_match_media_color: bool | None = None
    taskbar_style_start_menu: bool | None = None
    taskbar_style_control_center: bool | None = None
    taskbar_style_tray_overflow: bool | None = None
