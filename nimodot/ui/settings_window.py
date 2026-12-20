"""OpenPixel-grade OLED Settings Companion Hub with Live Interactive Notch Preview & Vector Controls."""
from __future__ import annotations

import uuid
import webbrowser

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..core.database import Database
from ..core.models import AppSettings, PinnedApp
from ..core.themes import THEMES, get_theme
from ..services import win32
from ..services.media import MediaService
from ..services.monitor import SystemMonitorService
from ..services.taskbar_style import TaskbarStyleService
from ..services.updater import UpdateInfo
from ..services.wallpaper import validate_mp4_wallpaper
from .companion import NimoBotWidget
from .controls import SegmentedControl, SettingRow, ToggleSwitch, VectorIconButton, draw_vector_icon
from .glass import LiquidGlassPanel, build_pill_stylesheet
from .island import IslandContentWidget, default_capture_dir


class _ThemePresetCard(QPushButton):
    """Visual 4x4 preset card matching 'new inbuild theme design.png' with mini notch bar & accent pill."""

    def __init__(self, theme, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._active = False
        self.setFixedHeight(68)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_active(self, active: bool) -> None:
        self._active = active
        self.update()

    def paintEvent(self, _e) -> None:
        from PySide6.QtCore import QPointF, QRectF
        from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        t = self._theme
        r = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)

        # Card surface fill
        bg = QLinearGradient(r.topLeft(), r.bottomLeft())
        bg.setColorAt(0.0, QColor(*t.base_rgb))
        bg.setColorAt(1.0, QColor(*t.secondary_rgb))
        p.setBrush(bg)
        border_col = QColor(t.accent_hex) if self._active else QColor(*t.specular_top_rgba)
        border_w = 2.0 if self._active else 1.0
        p.setPen(QPen(border_col, border_w))
        p.drawRoundedRect(r, 10.0, 10.0)

        # Subtle dot-matrix texture for DOT MATRIX preset
        if t.notch_bar_style == "dot_matrix":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 38))
            yy = r.top() + 6.0
            while yy < r.bottom() - 4.0:
                xx = r.left() + 6.0
                while xx < r.right() - 4.0:
                    p.drawEllipse(QPointF(xx, yy), 0.75, 0.75)
                    xx += 6.0
                yy += 6.0

        # Mini centered top notch silhouette
        nw = r.width() * 0.44
        nh = 13.0
        nr = QRectF(r.center().x() - nw * 0.5, r.top() + 0.5, nw, nh)
        if t.notch_bar_style == "rainbow":
            ng = QLinearGradient(nr.topLeft(), nr.topRight())
            ng.setColorAt(0.0, QColor("#22D3EE"))
            ng.setColorAt(0.45, QColor("#A855F7"))
            ng.setColorAt(0.75, QColor("#EC4899"))
            ng.setColorAt(1.0, QColor("#F97316"))
            p.setBrush(ng)
            p.setPen(Qt.PenStyle.NoPen)
        elif t.notch_bar_style == "aero":
            ag = QLinearGradient(nr.topLeft(), nr.bottomLeft())
            ag.setColorAt(0.0, QColor("#7DD3FC"))
            ag.setColorAt(0.55, QColor("#38BDF8"))
            ag.setColorAt(1.0, QColor("#E0F2FE"))
            p.setBrush(ag)
            p.setPen(QPen(QColor("#0284C7"), 0.8))
        elif t.notch_bar_style == "outline":
            p.setBrush(QColor(*t.base_rgb))
            p.setPen(QPen(QColor(*t.specular_top_rgba), 1.2))
        else:
            p.setBrush(QColor(t.bot_visor_hex))
            p.setPen(QPen(QColor(255, 255, 255, 36 if not t.is_light else 60), 0.8))
        p.drawRoundedRect(nr, 4.0, 4.0)

        # Theme title in preset's distinct typography
        fam = t.font_family or "Segoe UI Variable Text"
        f = QFont(fam, 9, QFont.Weight.Bold)
        p.setFont(f)
        p.setPen(QColor(t.text_primary))
        p.drawText(QRectF(r.left() + 9, r.bottom() - 30, r.width() - 18, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, t.name)

        # Signature horizontal accent pill bar at bottom-left
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.accent_hex))
        p.drawRoundedRect(QRectF(r.left() + 9, r.bottom() - 11, 20.0, 4.0), 2.0, 2.0)


class SidebarNavButton(QPushButton):
    """Refined monochrome OLED sidebar nav item with vector icon & active right dot."""

    def __init__(self, icon_name: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._label = label
        self._active = False
        self._hovered = False
        self.setFixedHeight(36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("border: none; background: transparent;")

    def set_active(self, active: bool) -> None:
        self._active = active
        self.update()

    def enterEvent(self, e) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, _e) -> None:
        from PySide6.QtCore import QPointF, QRectF
        from PySide6.QtGui import QColor, QPainter, QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0, 1, 0, -1)

        if self._active:
            p.setBrush(QColor(255, 255, 255, 24))
            p.setPen(QPen(QColor(255, 255, 255, 32), 1.0))
            p.drawRoundedRect(r, 10, 10)
        elif self._hovered:
            p.setBrush(QColor(255, 255, 255, 12))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(r, 10, 10)

        col = QColor("#FFFFFF") if self._active else QColor("#98A0B2" if not self._hovered else "#E5E7EB")
        draw_vector_icon(p, self._icon_name, QRectF(r.left() + 10, r.center().y() - 8, 16, 16), col, stroke=1.55)

        p.setPen(col)
        p.setFont(QFont("Segoe UI Variable Text", 10, QFont.Weight.DemiBold if self._active else QFont.Weight.Normal))
        p.drawText(QRectF(r.left() + 36, r.top(), r.width() - 56, r.height()), Qt.AlignmentFlag.AlignVCenter, self._label)

        if self._active:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#FFFFFF"))
            p.drawEllipse(QPointF(r.right() - 12, r.center().y()), 2.2, 2.2)


class NotchPreviewBanner(QWidget):
    """Gradient OLED live preview card hosting a real interactive IslandContentWidget."""

    def __init__(self, db: Database, monitor: SystemMonitorService | None, media: MediaService | None) -> None:
        super().__init__()
        self.setFixedHeight(236)
        self._preview_open = True
        self.island_preview = IslandContentWidget(db, monitor, media, is_preview=True) if (monitor and media) else None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 0, 12, 10)
        lay.setSpacing(6)

        if self.island_preview:
            self.preview_holder = QHBoxLayout()
            self.preview_holder.addStretch(1)
            self.island_preview.setFixedSize(520, 186)
            self.island_preview.set_expanded_ui(True)
            self.preview_holder.addWidget(self.island_preview)
            self.preview_holder.addStretch(1)
            lay.addLayout(self.preview_holder)
        else:
            lay.addStretch(1)

        bot = QHBoxLayout()
        cap = QLabel("Live interactive preview — click tabs, toggle Resting / Open")
        cap.setFont(QFont("Segoe UI Variable Text", 8))
        cap.setStyleSheet("color: rgba(255,255,255,190); background: transparent; border: none;")
        bot.addWidget(cap)
        bot.addStretch(1)
        self.mode_seg = SegmentedControl([("resting", "Resting"), ("open", "Open")], active="open")
        self.mode_seg.setFixedWidth(134)
        self.mode_seg.changed.connect(self._on_mode_changed)
        bot.addWidget(self.mode_seg)
        lay.addLayout(bot)

    def _on_mode_changed(self, key: str) -> None:
        if not self.island_preview:
            return
        opened = (key == "open")
        self.island_preview.set_expanded_ui(opened)
        self.island_preview.setFixedSize(520 if opened else 232, 186 if opened else 38)

    def sync_settings(self, s: AppSettings) -> None:
        if self.island_preview:
            self.island_preview.apply_settings(s)

    def paintEvent(self, _e) -> None:
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0.0, QColor("#1D336B"))
        g.setColorAt(0.55, QColor("#181A2C"))
        g.setColorAt(1.0, QColor("#4E1E5C"))
        p.setBrush(g)
        p.setPen(QPen(QColor(255, 255, 255, 32), 1.0))
        p.drawRoundedRect(r, 16, 16)


class SettingsWindow(QWidget):
    settings_updated = Signal(object)
    widgets_updated = Signal()
    pinned_apps_updated = Signal()
    check_updates_requested = Signal()
    exit_requested = Signal()

    def __init__(
        self,
        db: Database,
        taskbar_style: TaskbarStyleService,
        api_url: str,
        monitor: SystemMonitorService | None = None,
        media: MediaService | None = None,
    ) -> None:
        super().__init__(None)
        self.db = db
        self.taskbar_style = taskbar_style
        self.api_url = api_url
        self.monitor = monitor
        self.media = media
        self._settings = db.load_settings()
        self._loading = False
        self._drag_pos: QPoint | None = None

        self.setWindowTitle("NIMODOT — Settings")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(940, 700)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.glass = LiquidGlassPanel(
            self,
            radius=22.0,
            opacity=0.96,
            theme_id=self._settings.theme,
            enable_sheen=False,
            enable_specular=True,
            pure_oled=True,
        )
        outer.addWidget(self.glass)

        root = QHBoxLayout(self.glass)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Left Sidebar ──
        sidebar = QFrame()
        sidebar.setObjectName("NimoSidebar")
        sidebar.setFixedWidth(220)
        sidebar.setStyleSheet(
            "QFrame#NimoSidebar { background: rgba(14,15,19,240); border-top-left-radius: 22px; "
            "border-bottom-left-radius: 22px; border-right: 1px solid rgba(255,255,255,16); }"
        )
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(14, 18, 14, 16)
        sb.setSpacing(4)

        brand = QHBoxLayout()
        brand.setSpacing(8)
        self.brand_nimo = NimoBotWidget(size=32)
        brand.addWidget(self.brand_nimo)
        lbl_b = QLabel("NIMODOT")
        lbl_b.setFont(QFont("Segoe UI Variable Display", 12, QFont.Weight.Bold))
        lbl_b.setStyleSheet("color: #FFFFFF; background: transparent;")
        lbl_v = QLabel(__version__)
        lbl_v.setFont(QFont("Segoe UI Variable Text", 8))
        lbl_v.setStyleSheet("color: #7A8294; background: transparent;")
        brand.addWidget(lbl_b)
        brand.addWidget(lbl_v)
        brand.addStretch(1)
        sb.addLayout(brand)
        sb.addSpacing(8)

        # Search bar
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Search settings")
        self.search_box.setFixedHeight(34)
        self.search_box.setStyleSheet(
            "background: rgba(255,255,255,10); border: 1px solid rgba(255,255,255,18); "
            "border-radius: 17px; padding: 0 12px; color: #E5E7EB; font-size: 11.5px;"
        )
        sb.addWidget(self.search_box)
        sb.addSpacing(8)

        self.nav_buttons: list[SidebarNavButton] = []
        nav_defs = [
            ("palette", "Appearance"),
            ("notch", "Island & Capture"),
            ("wallpaper", "Live Wallpaper"),
            ("bot", "Companion"),
            ("grid", "Widgets"),
            ("dock", "Taskbar Style"),
            ("api", "API & Updates"),
        ]
        for idx, (ico, lbl) in enumerate(nav_defs):
            b = SidebarNavButton(ico, lbl)
            b.clicked.connect(lambda _c=False, i=idx: self._select_page(i))
            self.nav_buttons.append(b)
            sb.addWidget(b)

        sb.addStretch(1)
        foot = QLabel("PySide6 · FastAPI · SQLite")
        foot.setFont(QFont("Segoe UI Variable Text", 8))
        foot.setStyleSheet("color: #62697A; padding-left: 8px; background: transparent;")
        sb.addWidget(foot)
        root.addWidget(sidebar)

        # ── Right Content ──
        right = QVBoxLayout()
        right.setContentsMargins(28, 16, 24, 18)
        right.setSpacing(10)

        # Window Close row
        topbar = QHBoxLayout()
        topbar.addStretch(1)
        btn_x = VectorIconButton("close", size=28, icon_size=12, color="#9CA3AF", hover_bg="rgba(255,255,255,20)", radius=14)
        btn_x.clicked.connect(self.hide)
        topbar.addWidget(btn_x)
        right.addLayout(topbar)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._scroll(self._build_appearance()))
        self.stack.addWidget(self._scroll(self._build_island()))
        self.stack.addWidget(self._scroll(self._build_wallpaper()))
        self.stack.addWidget(self._scroll(self._build_companion()))
        self.stack.addWidget(self._scroll(self._build_widgets()))
        self.stack.addWidget(self._scroll(self._build_dock()))
        self.stack.addWidget(self._scroll(self._build_api()))
        right.addWidget(self.stack, 1)

        root.addLayout(right, 1)
        self._select_page(0)
        self.load_from_db()

    def _scroll(self, w: QWidget) -> QScrollArea:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        w.setObjectName("ScrollPage")
        w.setStyleSheet("QWidget#ScrollPage { background: transparent; }")
        sc.viewport().setStyleSheet("background: transparent;")
        sc.setWidget(w)
        return sc

    def _divider(self) -> QFrame:
        d = QFrame()
        d.setFixedHeight(1)
        d.setStyleSheet("background: rgba(255,255,255,14);")
        return d

    def _header(self, kicker: str, title: str) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(2)
        k = QLabel(kicker.upper())
        k.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
        k.setStyleSheet("color: #7A8294; letter-spacing: 1px;")
        t = QLabel(title)
        t.setFont(QFont("Segoe UI Variable Display", 19, QFont.Weight.Bold))
        t.setStyleSheet("color: #F5F7FC;")
        col.addWidget(k)
        col.addWidget(t)
        return col

    def _slider_row(self, title: str, lo: int, hi: int, suffix: str, cb):
        row = QHBoxLayout()
        lbl = QLabel(title)
        lbl.setFixedWidth(160)
        lbl.setFont(QFont("Segoe UI Variable Text", 10, QFont.Weight.DemiBold))
        lbl.setStyleSheet("color: #E5E7EB;")
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(lo, hi)
        val = QLabel(f"{hi}{suffix}")
        val.setFixedWidth(48)
        val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        val.setFont(QFont("Segoe UI Variable Text", 9))
        val.setStyleSheet("color: #9CA3AF;")
        sl.valueChanged.connect(cb)
        row.addWidget(lbl)
        row.addWidget(sl, 1)
        row.addWidget(val)
        return row, sl, val

    # ── Page 0: Appearance ────────────────────────────────────────
    def _build_appearance(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 10, 16)
        lay.setSpacing(12)

        self.preview_banner = NotchPreviewBanner(self.db, self.monitor, self.media)
        lay.addWidget(self.preview_banner)

        lay.addLayout(self._header("Settings", "Appearance"))
        lay.addWidget(self._divider())

        self.seg_shape = SegmentedControl(
            [
                ("edge_notch", "Notch"),
                ("floating_pill", "Pill"),
                ("glass_dock", "Glass"),
                ("compact_bar", "Slim"),
            ],
            active="edge_notch",
        )
        self.seg_shape.setFixedWidth(250)
        self.seg_shape.changed.connect(self._on_shape_changed)
        lay.addWidget(SettingRow("Notch style", "Concave bezel notch, floating pill, glass card, or slim bar", self.seg_shape))

        self.seg_notch_size = SegmentedControl(
            [("compact", "Compact"), ("standard", "Standard"), ("wide", "Wide")],
            active="standard",
        )
        self.seg_notch_size.setFixedWidth(220)
        self.seg_notch_size.changed.connect(self._on_notch_size_changed)
        lay.addWidget(SettingRow("Expanded notch size", "Strict centered width cap (long song titles auto-elide)", self.seg_notch_size))

        self.seg_bg = SegmentedControl(
            [
                ("auto", "Auto"),
                ("none", "None"),
                ("dusk_peaks.png", "Dusk"),
                ("crimson_ridge.jpg", "Crimson"),
                ("pastel_horizon.jpg", "Pastel"),
            ],
            active="auto",
        )
        self.seg_bg.setFixedWidth(275)
        self.seg_bg.changed.connect(self._on_bg_changed)
        lay.addWidget(SettingRow("Settings backdrop", "Ambient scenic mountain wallpaper behind Settings Hub", self.seg_bg))

        r_op, self.sl_opacity, self.val_opacity = self._slider_row("Glass opacity", 35, 98, "%", self._on_opacity_changed)
        lay.addLayout(r_op)

        self.sw_sheen = ToggleSwitch(True)
        self.sw_sheen.toggled.connect(self._save_toggles)
        lay.addWidget(SettingRow("Cursor sheen", "Subtle radial light following pointer across glass", self.sw_sheen))

        self.sw_specular = ToggleSwitch(True)
        self.sw_specular.toggled.connect(self._save_toggles)
        lay.addWidget(SettingRow("Hairline rim", "Crisp 1px optical specular border", self.sw_specular))

        self.sw_anims = ToggleSwitch(True)
        self.sw_anims.toggled.connect(self._save_toggles)
        lay.addWidget(SettingRow("Spring animations", "Smooth ease & bounce transitions across UI", self.sw_anims))

        self.sw_cover_glow = ToggleSwitch(True)
        self.sw_cover_glow.toggled.connect(self._save_toggles)
        lay.addWidget(SettingRow("Album cover glow", "Tint notch glow & rim from playing media cover art", self.sw_cover_glow))

        self.seg_viz = SegmentedControl(
            [("bars", "Bars"), ("wave", "Wave"), ("mirror", "Mirror"), ("dots", "Dots"), ("orbit", "Orbit")],
            active="bars",
        )
        self.seg_viz.setFixedWidth(300)
        self.seg_viz.changed.connect(self._on_viz_changed)
        lay.addWidget(SettingRow("Music visualizer", "Animation style shown while media plays", self.seg_viz))

        lay.addWidget(self._divider())

        # ── 16 Visual Design Preset Cards (matching "new inbuild theme design.png") ──
        dh = QLabel("DESIGN PRESETS")
        dh.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
        dh.setStyleSheet("color: #7A8294; letter-spacing: 0.9px; margin-top: 6px;")
        lay.addWidget(dh)
        design_grid = QGridLayout()
        design_grid.setSpacing(8)
        self._design_cards: dict[str, QPushButton] = {}
        design_items = [t for t in THEMES.values() if t.category == "Design"]
        for i, t in enumerate(design_items):
            card = _ThemePresetCard(t)
            card.clicked.connect(lambda _c=False, tid=t.id: self._pick_theme(tid))
            self._design_cards[t.id] = card
            design_grid.addWidget(card, i // 4, i % 4)
        lay.addLayout(design_grid)

        for cat, heading in (("Classic", "CLASSIC SURFACES"), ("Scenic", "SCENIC LANDSCAPE THEMES"), ("Gaming", "GAMING & RGB THEMES")):
            h = QLabel(heading)
            h.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
            h.setStyleSheet("color: #7A8294; letter-spacing: 0.9px; margin-top: 6px;")
            lay.addWidget(h)
            grid = QGridLayout()
            grid.setSpacing(8)
            items = [t for t in THEMES.values() if t.category == cat]
            for i, t in enumerate(items):
                btn = QPushButton(f"●  {t.name}")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setFixedHeight(36)
                btn.setStyleSheet(
                    f"background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 rgb{t.base_rgb}, stop:1 rgb{t.secondary_rgb});"
                    f"color: {t.text_primary}; border: 1px solid {t.accent_hex}; border-radius: 10px; font-weight: 600; font-size: 11px;"
                )
                btn.clicked.connect(lambda _c=False, tid=t.id: self._pick_theme(tid))
                grid.addWidget(btn, i // 5, i % 5)
            lay.addLayout(grid)
        lay.addStretch(1)
        return w

    # ── Page 1: Island & Gaming ───────────────────────────────────
    def _build_island(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 10, 16)
        lay.setSpacing(8)
        lay.addLayout(self._header("Overlay", "Island & Gaming"))
        lay.addWidget(self._divider())

        self.sw_island = ToggleSwitch(True)
        self.sw_hover = ToggleSwitch(True)
        self.sw_clock = ToggleSwitch(True)
        self.sw_eq = ToggleSwitch(True)
        self.sw_fps_pill = ToggleSwitch(True)
        self.sw_privacy = ToggleSwitch(True)
        self.sw_game_auto = ToggleSwitch(True)
        self.sw_fps_hud = ToggleSwitch(False)
        for sw in (self.sw_island, self.sw_hover, self.sw_clock, self.sw_eq, self.sw_fps_pill, self.sw_privacy, self.sw_game_auto, self.sw_fps_hud):
            sw.toggled.connect(self._save_toggles)

        lay.addWidget(SettingRow("Enable top notch", "Always visible centered on your primary monitor", self.sw_island))
        lay.addWidget(SettingRow("Expand on hover", "Automatically open notch controls on mouseover", self.sw_hover))
        lay.addWidget(SettingRow("Compact clock", "Show HH:MM inside the resting pill", self.sw_clock))
        lay.addWidget(SettingRow("Live equalizer", "Animated bars when media is playing", self.sw_eq))
        lay.addWidget(SettingRow("Compact FPS badge", "Show live frame-rate chip inside notch", self.sw_fps_pill))
        lay.addWidget(SettingRow("Privacy indicators", "Show live green camera / orange mic dots on notch", self.sw_privacy))
        lay.addWidget(self._divider())
        lay.addWidget(SettingRow("Auto Game Mode", "Switch Nimo eyes on fullscreen apps & games", self.sw_game_auto))
        lay.addWidget(SettingRow("Floating FPS HUD", "Keep Gaming FPS widget pinned above games", self.sw_fps_hud))
        lay.addWidget(self._divider())

        obs_lbl = QLabel("SCREENSHOT & SCREEN RECORDING")
        obs_lbl.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
        obs_lbl.setStyleSheet("color: #7A8294; letter-spacing: 0.9px; margin-top: 4px;")
        lay.addWidget(obs_lbl)
        cap_card = QFrame()
        cap_card.setObjectName("CapDirCard")
        cap_card.setStyleSheet("QFrame#CapDirCard { background: rgba(255,255,255,8); border: 1px solid rgba(255,255,255,16); border-radius: 12px; }")
        ccl = QHBoxLayout(cap_card)
        ccl.setContentsMargins(12, 10, 12, 10)
        self.ed_cap_dir = QLineEdit()
        self.ed_cap_dir.setPlaceholderText(str(default_capture_dir()))
        btn_cap_browse = QPushButton("Browse")
        btn_cap_browse.clicked.connect(self._pick_capture_dir)
        btn_cap_open = QPushButton("Open")
        btn_cap_open.clicked.connect(self._open_capture_dir)
        ccl.addWidget(self.ed_cap_dir, 1)
        ccl.addWidget(btn_cap_browse)
        ccl.addWidget(btn_cap_open)
        lay.addWidget(cap_card)
        cap_hint = QLabel("Default: Videos\\Captures · Shortcuts: Win+Shift+S (Snip Area), Win+Alt+R (Record Screen)")
        cap_hint.setProperty("role", "muted")
        cap_hint.setFont(QFont("Segoe UI Variable Text", 8))
        lay.addWidget(cap_hint)

        disc_lbl = QLabel("DISCORD HOTKEYS")
        disc_lbl.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
        disc_lbl.setStyleSheet("color: #7A8294; letter-spacing: 0.9px; margin-top: 4px;")
        lay.addWidget(disc_lbl)
        d_row = QHBoxLayout()
        self.ed_disc_mute = QLineEdit(); self.ed_disc_mute.setPlaceholderText("Mute: ctrl+shift+m")
        self.ed_disc_deaf = QLineEdit(); self.ed_disc_deaf.setPlaceholderText("Deafen: ctrl+shift+d")
        d_save = QPushButton("Save")
        d_save.setStyleSheet("background: #F2F4F8; color: #090B10; border: none; border-radius: 10px; padding: 6px 14px; font-weight: 700;")
        d_save.clicked.connect(self._save_capture_discord)
        d_row.addWidget(self.ed_disc_mute, 1)
        d_row.addWidget(self.ed_disc_deaf, 1)
        d_row.addWidget(d_save)
        lay.addLayout(d_row)

        lay.addStretch(1)
        return w

    def _build_wallpaper(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 10, 16)
        lay.setSpacing(10)
        lay.addLayout(self._header("Desktop", "Live Wallpaper"))
        lay.addWidget(self._divider())

        self.sw_wp_en = ToggleSwitch(False)
        self.sw_wp_mute = ToggleSwitch(True)
        self.sw_wp_pause = ToggleSwitch(True)
        for sw in (self.sw_wp_en, self.sw_wp_mute, self.sw_wp_pause):
            sw.toggled.connect(self._save_toggles)
        lay.addWidget(SettingRow("Enable live wallpaper", "Plays looping video behind desktop icons (QVideoSink + layered Progman)", self.sw_wp_en))
        lay.addWidget(SettingRow("Mute video audio", "Keep wallpaper silent for minimal distraction", self.sw_wp_mute))
        lay.addWidget(SettingRow("Auto-pause in fullscreen", "Frees 100% GPU & CPU while gaming", self.sw_wp_pause))
        lay.addWidget(self._divider())

        card = QFrame()
        card.setObjectName("WpCard")
        card.setStyleSheet("QFrame#WpCard { background: rgba(255,255,255,8); border: 1px solid rgba(255,255,255,16); border-radius: 14px; }")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 14, 16, 14)
        cl.setSpacing(8)
        self.lbl_wp_path = QLabel("No video selected (.mp4 / .webm / .mkv / .mov, max 50 MB)")
        self.lbl_wp_path.setWordWrap(True)
        self.lbl_wp_path.setProperty("role", "muted")
        self.lbl_wp_status = QLabel("RAM-friendly limit: videos up to 50 MB (.mp4, .webm, .mkv, .mov).")
        self.lbl_wp_status.setFont(QFont("Segoe UI Variable Text", 8))
        self.lbl_wp_status.setStyleSheet("color: #858D9E;")
        br_row = QHBoxLayout()
        br_row.setSpacing(8)
        btn_pick = QPushButton("Upload Video")
        btn_pick.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_pick.setFixedHeight(36)
        btn_pick.clicked.connect(self._pick_wallpaper)
        btn_apply = QPushButton("Apply Wallpaper")
        btn_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_apply.setFixedHeight(36)
        btn_apply.setStyleSheet("background: #F2F4F8; color: #090B10; border: none; border-radius: 10px; padding: 6px 16px; font-weight: 700;")
        btn_apply.clicked.connect(self._apply_wallpaper)
        btn_clr = QPushButton("Stop / Clear")
        btn_clr.setFixedHeight(36)
        btn_clr.clicked.connect(self._clear_wallpaper)
        br_row.addWidget(btn_pick)
        br_row.addWidget(btn_apply)
        br_row.addWidget(btn_clr)
        br_row.addStretch(1)
        cl.addWidget(self.lbl_wp_path)
        cl.addWidget(self.lbl_wp_status)
        cl.addLayout(br_row)
        lay.addWidget(card)
        lay.addStretch(1)
        return w

    # ── Page 2: Companion ─────────────────────────────────────────
    def _build_companion(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 10, 16)
        lay.setSpacing(10)
        lay.addLayout(self._header("Mascot", "Companion (Nimo)"))
        lay.addWidget(self._divider())

        preview = QFrame()
        preview.setObjectName("NimoPreviewCard")
        preview.setStyleSheet("QFrame#NimoPreviewCard { background: rgba(255,255,255,8); border: 1px solid rgba(255,255,255,16); border-radius: 14px; }")
        pr = QHBoxLayout(preview)
        pr.setContentsMargins(16, 12, 16, 12)
        self.preview_nimo = NimoBotWidget(size=78)
        self.preview_nimo.petted.connect(self._on_preview_pet)
        pr.addWidget(self.preview_nimo)
        pc = QVBoxLayout()
        self.lbl_pet_msg = QLabel("Click Nimo to test reaction & ticks")
        self.lbl_pet_msg.setFont(QFont("Segoe UI Variable Text", 11, QFont.Weight.DemiBold))
        self.lbl_pet_count = QLabel("Pets given: 0")
        self.lbl_pet_count.setProperty("role", "muted")
        pc.addWidget(self.lbl_pet_msg)
        pc.addWidget(self.lbl_pet_count)
        pr.addLayout(pc, 1)
        lay.addWidget(preview)

        self.seg_mood = SegmentedControl(
            [("auto", "Auto"), ("happy", "Happy"), ("gaming", "Gaming"), ("focused", "Focus"), ("sleepy", "Sleep")],
            active="auto",
        )
        self.seg_mood.changed.connect(self._pick_mood)
        lay.addWidget(self.seg_mood)

        self.sw_comp_en = ToggleSwitch(True)
        self.sw_comp_gaze = ToggleSwitch(True)
        self.sw_comp_music = ToggleSwitch(True)
        for sw in (self.sw_comp_en, self.sw_comp_gaze, self.sw_comp_music):
            sw.toggled.connect(self._save_toggles)
        lay.addWidget(SettingRow("Show inside notch", "Display Nimo peeking inside the top pill", self.sw_comp_en))
        lay.addWidget(SettingRow("Cursor gaze", "Eyes follow your pointer gently", self.sw_comp_gaze))
        lay.addWidget(SettingRow("Music bounce", "Drumming paws & arcs while jamming", self.sw_comp_music))
        lay.addStretch(1)
        return w

    # ── Page 3: Widgets ───────────────────────────────────────────
    def _build_widgets(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 10, 16)
        lay.setSpacing(6)
        lay.addLayout(self._header("Desktop", "Widgets"))
        lay.addWidget(self._divider())

        self.sw_widgets_en = ToggleSwitch(True)
        self.sw_widgets_en.toggled.connect(self._save_toggles)
        lay.addWidget(SettingRow("Enable desktop widgets", "Master toggle for all floating glass cards", self.sw_widgets_en))
        lay.addWidget(self._divider())

        self.widget_switches: dict[str, ToggleSwitch] = {}
        defs = [
            ("clock", "Clock", "Crisp time, weekday accent & date"),
            ("focus_ring", "Focus Timer Ring", "Circular Pomodoro progress ring"),
            ("system_pulse", "System Graph", "Live CPU, GPU & RAM sparkline curves + network"),
            ("week_calendar", "Week Calendar", "7-day strip with active day highlight"),
            ("media_deck", "Media Deck", "Compact transport card for music/video"),
            ("gaming_fps", "Gaming FPS HUD", "Frame-rate counter, frame-time & sparkline"),
            ("quick_note", "Quick Note", "Minimal scratchpad auto-saved to SQLite"),
        ]
        for wt, title, desc in defs:
            sw = ToggleSwitch(False)
            sw.toggled.connect(lambda c, t=wt: self._toggle_widget(t, c))
            self.widget_switches[wt] = sw
            lay.addWidget(SettingRow(title, desc, sw))
        lay.addStretch(1)
        return w

    # ── Page 5: Native Taskbar Style (TranslucentTB-style) ────────
    def _build_dock(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 10, 16)
        lay.setSpacing(10)
        lay.addLayout(self._header("Windows Taskbar", "Taskbar Style"))
        lay.addWidget(self._divider())

        desc = QLabel("Styles your real Windows 10/11 taskbar directly (like TranslucentTB) — keeping Start, Search, Wi-Fi, Bluetooth & System Tray 100% native.")
        desc.setWordWrap(True)
        desc.setProperty("role", "muted")
        desc.setFont(QFont("Segoe UI Variable Text", 9))
        lay.addWidget(desc)

        self.seg_tb_style = SegmentedControl(
            [("clear", "Clear"), ("acrylic", "Acrylic"), ("blur", "Blur"), ("opaque", "Opaque"), ("normal", "Normal")],
            active="clear",
        )
        self.seg_tb_style.changed.connect(self._on_tb_style_changed)
        lay.addWidget(self.seg_tb_style)

        r_op, self.sl_tb_op, self.val_tb_op = self._slider_row("Tint opacity", 0, 100, "%", self._on_tb_opacity_changed)
        lay.addLayout(r_op)

        self.sw_tb_max = ToggleSwitch(True)
        self.sw_tb_max.toggled.connect(self._save_toggles)
        lay.addWidget(SettingRow("Opaque when maximized", "Switches to solid theme color whenever a window is maximized", self.sw_tb_max))

        self.sw_tb_theme = ToggleSwitch(True)
        self.sw_tb_theme.toggled.connect(self._save_toggles)
        lay.addWidget(SettingRow("Match NIMODOT theme", "Tint blur/acrylic/opaque taskbar using your active theme color", self.sw_tb_theme))

        self.sw_tb_media = ToggleSwitch(True)
        self.sw_tb_media.toggled.connect(self._save_toggles)
        lay.addWidget(SettingRow("Match media cover color", "Sync taskbar tint with the active song or video cover art", self.sw_tb_media))

        self.sw_tb_start = ToggleSwitch(True)
        self.sw_tb_start.toggled.connect(self._save_toggles)
        lay.addWidget(SettingRow("Apply to Start Menu", "Hook StartMenuExperienceHost.exe with the same style", self.sw_tb_start))

        self.sw_tb_cc = ToggleSwitch(True)
        self.sw_tb_cc.toggled.connect(self._save_toggles)
        lay.addWidget(SettingRow("Apply to Control Center", "Hook ShellExperienceHost.exe Quick Settings panel", self.sw_tb_cc))

        self.sw_tb_tray = ToggleSwitch(True)
        self.sw_tb_tray.toggled.connect(self._save_toggles)
        lay.addWidget(SettingRow("Apply to Tray Overflow", "Style the ^ hidden icon tray popup window too", self.sw_tb_tray))

        lay.addWidget(self._divider())
        self.lbl_tb_status = QLabel(f"Engine: {self.taskbar_style.tap_status}")
        self.lbl_tb_status.setFont(QFont("Segoe UI Variable Text", 8))
        self.lbl_tb_status.setStyleSheet("color: #858D9E;")
        lay.addWidget(self.lbl_tb_status)
        btn_restore = QPushButton("Restore Default Windows Taskbar")
        btn_restore.clicked.connect(self._restore_taskbar)
        lay.addWidget(btn_restore, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addStretch(1)
        return w

    # ── Page 5: API & Database ────────────────────────────────────
    def _build_api(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 10, 16)
        lay.setSpacing(12)
        lay.addLayout(self._header("Backend", "API & Updates"))
        lay.addWidget(self._divider())

        # Live Update Notification Card
        self.update_card = QFrame()
        self.update_card.setObjectName("UpdateCard")
        self.update_card.setStyleSheet("QFrame#UpdateCard { background: rgba(255,255,255,8); border: 1px solid rgba(255,255,255,16); border-radius: 14px; }")
        ul = QHBoxLayout(self.update_card)
        ul.setContentsMargins(16, 12, 16, 12)
        self.lbl_update = QLabel(f"NIMODOT v{__version__} · Checking GitHub Releases automatically")
        self.lbl_update.setFont(QFont("Segoe UI Variable Text", 10, QFont.Weight.DemiBold))
        self.lbl_update.setStyleSheet("color: #E5E7EB; border: none; background: transparent;")
        ul.addWidget(self.lbl_update, 1)
        self.btn_update_action = QPushButton("Check Now")
        self.btn_update_action.setStyleSheet("background: #F2F4F8; color: #090B10; border: none; border-radius: 10px; padding: 6px 14px; font-weight: 700;")
        self.btn_update_action.clicked.connect(self._on_update_btn)
        ul.addWidget(self.btn_update_action)
        lay.addWidget(self.update_card)
        self._pending_update: UpdateInfo | None = None

        self.sw_auto_upd = ToggleSwitch(True)
        self.sw_auto_upd.toggled.connect(self._save_toggles)
        lay.addWidget(SettingRow("Auto-check updates", "Notify whenever a new NIMODOT version is published", self.sw_auto_upd))

        card = QFrame()
        card.setObjectName("ApiCard")
        card.setStyleSheet("QFrame#ApiCard { background: rgba(255,255,255,8); border: 1px solid rgba(255,255,255,16); border-radius: 14px; }")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 14, 16, 14)
        self.lbl_api = QLabel(f"REST: {self.api_url}\nDocs: {self.api_url}/docs\nWS:   ws://127.0.0.1:8765/ws/live")
        self.lbl_api.setFont(QFont("Consolas", 10))
        self.lbl_api.setStyleSheet("color: #E5E7EB;")
        self.lbl_ws = QLabel("Connected WebSocket clients: 0")
        self.lbl_ws.setProperty("role", "muted")
        btn_docs = QPushButton("Open Swagger Docs")
        btn_docs.setStyleSheet("background: #F2F4F8; color: #090B10; border: none; border-radius: 10px; padding: 6px 14px; font-weight: 700;")
        btn_docs.clicked.connect(lambda: webbrowser.open(f"{self.api_url}/docs"))
        cl.addWidget(self.lbl_api)
        cl.addWidget(self.lbl_ws)
        cl.addWidget(btn_docs, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(card)

        self.lbl_db = QLabel("")
        self.lbl_db.setProperty("role", "muted")
        self.lbl_db.setWordWrap(True)
        lay.addWidget(self.lbl_db)

        self.sw_startup = ToggleSwitch(False)
        self.sw_startup.toggled.connect(self._on_startup_toggled)
        lay.addWidget(SettingRow("Launch at startup", "Start NIMODOT automatically with Windows", self.sw_startup))

        row = QHBoxLayout()
        br = QPushButton("Reset Settings")
        br.clicked.connect(self._reset_defaults)
        be = QPushButton("Exit NIMODOT")
        be.setStyleSheet("color: #FB7185;")
        be.clicked.connect(self.exit_requested.emit)
        row.addWidget(br)
        row.addWidget(be)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        return w

    # ── Sync & Handlers ───────────────────────────────────────────
    def load_from_db(self) -> None:
        self._loading = True
        s = self.db.load_settings()
        self._settings = s

        self.seg_shape.set_active(s.island_style)
        self.seg_notch_size.set_active(s.notch_size)
        self.seg_bg.set_active(s.settings_background)
        self.sl_opacity.setValue(int(s.glass_opacity * 100))
        self.val_opacity.setText(f"{int(s.glass_opacity * 100)}%")
        self.sw_sheen.setChecked(s.enable_cursor_sheen)
        self.sw_specular.setChecked(s.enable_specular_border)
        self.sw_anims.setChecked(s.enable_animations)
        self.sw_cover_glow.setChecked(s.media_cover_glow)
        self.seg_viz.set_active(s.visualizer_theme)

        self.sw_island.setChecked(s.island_enabled)
        self.sw_hover.setChecked(s.island_auto_expand_hover)
        self.sw_clock.setChecked(s.island_show_clock)
        self.sw_eq.setChecked(s.island_show_visualizer)
        self.sw_fps_pill.setChecked(s.island_show_fps_pill)
        self.sw_privacy.setChecked(s.island_show_privacy_dots)
        self.sw_game_auto.setChecked(s.gaming_mode_auto)
        self.sw_fps_hud.setChecked(s.gaming_fps_overlay)
        self.ed_cap_dir.setText(s.capture_directory or str(default_capture_dir()))
        self.ed_disc_mute.setText(s.discord_mute_hotkey)
        self.ed_disc_deaf.setText(s.discord_deafen_hotkey)
        self.sw_auto_upd.setChecked(s.check_updates_automatically)

        self.sw_wp_en.setChecked(s.live_wallpaper_enabled)
        self.sw_wp_mute.setChecked(s.live_wallpaper_muted)
        self.sw_wp_pause.setChecked(s.live_wallpaper_pause_fullscreen)
        if s.live_wallpaper_path:
            ok, msg = validate_mp4_wallpaper(s.live_wallpaper_path)
            self.lbl_wp_path.setText(s.live_wallpaper_path)
            self.lbl_wp_status.setText(msg)
            self.lbl_wp_status.setStyleSheet(f"color: {'#34D399' if ok else '#FB7185'};")
        else:
            self.lbl_wp_path.setText("No .mp4 selected (max 50 MB)")
            self.lbl_wp_status.setText("RAM-friendly limit: .mp4 files up to 50 MB only.")

        self.seg_mood.set_active(s.companion_mood)
        self.sw_comp_en.setChecked(s.companion_enabled)
        self.sw_comp_gaze.setChecked(s.companion_follow_cursor)
        self.sw_comp_music.setChecked(s.companion_react_music)
        self.lbl_pet_count.setText(f"Pets given: {s.pet_count}")

        self.sw_widgets_en.setChecked(s.widgets_enabled)
        wmap = {w.type: w for w in self.db.get_widgets()}
        for wt, sw in self.widget_switches.items():
            sw.setChecked(wmap[wt].enabled if wt in wmap else False)

        self.seg_tb_style.set_active(s.taskbar_style)
        self.sl_tb_op.setValue(int(s.taskbar_opacity * 100))
        self.val_tb_op.setText(f"{int(s.taskbar_opacity * 100)}%")
        self.sw_tb_max.setChecked(s.taskbar_dynamic_maximized)
        self.sw_tb_theme.setChecked(s.taskbar_tint_from_theme)
        self.sw_tb_media.setChecked(s.taskbar_match_media_color)
        self.sw_tb_start.setChecked(s.taskbar_style_start_menu)
        self.sw_tb_cc.setChecked(s.taskbar_style_control_center)
        self.sw_tb_tray.setChecked(s.taskbar_style_tray_overflow)

        self.sw_startup.setChecked(win32.is_startup_enabled())
        st = self.db.get_stats()
        self.lbl_db.setText(
            f"SQLite: {st['db_path']} ({st['size_kb']} KB) · "
            f"{st['counts']['widgets']} widgets · {st['counts']['telemetry_samples']} samples"
        )
        self._apply_theme(s)
        self._loading = False

    def _resolve_bg_path(self, s: AppSettings) -> str | None:
        import sys
        from pathlib import Path

        choice = s.settings_background or "auto"
        if choice == "none":
            return None
        fname = get_theme(s.theme).background_image if choice == "auto" else choice
        if not fname:
            return None
        roots = []
        if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
            roots.append(Path(sys._MEIPASS) / "assets" / "backgrounds")
        roots.append(Path(__file__).resolve().parent.parent.parent / "assets" / "backgrounds")
        for r in roots:
            p = r / fname
            if p.exists():
                return str(p)
        return None

    def _apply_theme(self, s: AppSettings) -> None:
        self.setStyleSheet(build_pill_stylesheet(s.theme))
        self.glass.apply_style(theme_id=s.theme, opacity=0.96, pure_oled=(s.theme == "obsidian"))
        self.glass.set_background_image(self._resolve_bg_path(s))
        self.preview_banner.sync_settings(s)
        if hasattr(self, "_design_cards"):
            for tid, card in self._design_cards.items():
                card.set_active(tid == s.theme)
        for bot in (self.brand_nimo, self.preview_nimo):
            bot.apply_settings(s.theme, s.companion_mood, s.companion_sleeping, s.companion_follow_cursor, s.companion_react_music)

    def _select_page(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        for i, b in enumerate(self.nav_buttons):
            b.set_active(i == idx)

    def _commit(self) -> None:
        self.db.save_settings(self._settings)
        self._apply_theme(self._settings)
        self.settings_updated.emit(self._settings)

    def _pick_theme(self, tid: str) -> None:
        self._settings.theme = tid  # type: ignore[assignment]
        self._commit()

    def _on_shape_changed(self, style: str) -> None:
        if self._loading:
            return
        self._settings.island_style = style  # type: ignore[assignment]
        self._commit()

    def _on_notch_size_changed(self, size: str) -> None:
        if self._loading:
            return
        self._settings.notch_size = size  # type: ignore[assignment]
        self._commit()

    def _on_bg_changed(self, bg: str) -> None:
        if self._loading:
            return
        self._settings.settings_background = bg
        self._commit()

    def _pick_mood(self, mood: str) -> None:
        if self._loading:
            return
        self._settings.companion_mood = mood  # type: ignore[assignment]
        self._settings.companion_sleeping = (mood == "sleepy")
        self._commit()

    def _on_opacity_changed(self, v: int) -> None:
        if self._loading:
            return
        self._settings.glass_opacity = round(v / 100.0, 2)
        self.val_opacity.setText(f"{v}%")
        self._commit()

    def _on_tb_style_changed(self, style: str) -> None:
        if self._loading:
            return
        self._settings.taskbar_style = style  # type: ignore[assignment]
        self._commit()

    def _on_tb_opacity_changed(self, v: int) -> None:
        if self._loading:
            return
        self._settings.taskbar_opacity = round(v / 100.0, 2)
        self.val_tb_op.setText(f"{v}%")
        self._commit()

    def _save_toggles(self, _v: bool = False) -> None:
        if self._loading:
            return
        s = self._settings
        s.enable_cursor_sheen = self.sw_sheen.isChecked()
        s.enable_specular_border = self.sw_specular.isChecked()
        s.enable_animations = self.sw_anims.isChecked()
        s.media_cover_glow = self.sw_cover_glow.isChecked()
        s.island_enabled = self.sw_island.isChecked()
        s.island_auto_expand_hover = self.sw_hover.isChecked()
        s.island_show_clock = self.sw_clock.isChecked()
        s.island_show_visualizer = self.sw_eq.isChecked()
        s.island_show_fps_pill = self.sw_fps_pill.isChecked()
        s.island_show_privacy_dots = self.sw_privacy.isChecked()
        s.gaming_mode_auto = self.sw_game_auto.isChecked()
        s.gaming_fps_overlay = self.sw_fps_hud.isChecked()
        s.live_wallpaper_enabled = self.sw_wp_en.isChecked()
        s.live_wallpaper_muted = self.sw_wp_mute.isChecked()
        s.live_wallpaper_pause_fullscreen = self.sw_wp_pause.isChecked()
        s.check_updates_automatically = self.sw_auto_upd.isChecked()
        s.companion_enabled = self.sw_comp_en.isChecked()
        s.companion_follow_cursor = self.sw_comp_gaze.isChecked()
        s.companion_react_music = self.sw_comp_music.isChecked()
        s.widgets_enabled = self.sw_widgets_en.isChecked()
        s.taskbar_dynamic_maximized = self.sw_tb_max.isChecked()
        s.taskbar_tint_from_theme = self.sw_tb_theme.isChecked()
        s.taskbar_match_media_color = self.sw_tb_media.isChecked()
        s.taskbar_style_start_menu = self.sw_tb_start.isChecked()
        s.taskbar_style_control_center = self.sw_tb_cc.isChecked()
        s.taskbar_style_tray_overflow = self.sw_tb_tray.isChecked()
        self._commit()

    def _on_viz_changed(self, theme: str) -> None:
        if self._loading:
            return
        self._settings.visualizer_theme = theme  # type: ignore[assignment]
        self._commit()

    def _pick_capture_dir(self) -> None:
        cur = self.ed_cap_dir.text().strip() or str(default_capture_dir())
        folder = QFileDialog.getExistingDirectory(self, "Choose Screenshot / Recording Folder", cur)
        if folder:
            self.ed_cap_dir.setText(folder)
            self._settings.capture_directory = folder
            self._commit()

    def _open_capture_dir(self) -> None:
        from pathlib import Path

        d = Path(self.ed_cap_dir.text().strip() or str(default_capture_dir()))
        d.mkdir(parents=True, exist_ok=True)
        win32.launch_target(str(d))

    def _save_capture_discord(self) -> None:
        self._settings.capture_directory = self.ed_cap_dir.text().strip()
        self._settings.discord_mute_hotkey = self.ed_disc_mute.text().strip() or "ctrl+shift+m"
        self._settings.discord_deafen_hotkey = self.ed_disc_deaf.text().strip() or "ctrl+shift+d"
        self._commit()

    def set_wallpaper_status(self, ok: bool, msg: str) -> None:
        if hasattr(self, "lbl_wp_status"):
            self.lbl_wp_status.setText(msg)
            self.lbl_wp_status.setStyleSheet(f"color: {'#34D399' if ok else '#FB7185'};")

    def set_taskbar_status(self, msg: str) -> None:
        if hasattr(self, "lbl_tb_status"):
            col = "#34D399" if "active" in msg.lower() else "#858D9E"
            self.lbl_tb_status.setText(f"Engine: {msg}")
            self.lbl_tb_status.setStyleSheet(f"color: {col};")

    def _apply_wallpaper(self) -> None:
        path = self._settings.live_wallpaper_path
        ok, msg = validate_mp4_wallpaper(path)
        if not ok:
            self.set_wallpaper_status(False, f"Upload a valid video first ({msg})")
            return
        self.set_wallpaper_status(True, f"Applying… ({msg})")
        self._settings.live_wallpaper_enabled = True
        self._loading = True
        self.sw_wp_en.setChecked(True)
        self._loading = False
        self._commit()

    def show_update_available(self, info: UpdateInfo) -> None:
        self._pending_update = info
        self.lbl_update.setText(f"Update available: NIMODOT v{info.version} (current v{__version__})")
        self.lbl_update.setStyleSheet("color: #34D399; border: none; background: transparent;")
        self.btn_update_action.setText(f"Download v{info.version}")

    def show_up_to_date(self, version: str) -> None:
        self._pending_update = None
        self.lbl_update.setText(f"You're up to date (v{version})")
        self.lbl_update.setStyleSheet("color: #E5E7EB; border: none; background: transparent;")
        self.btn_update_action.setText("Check Now")

    def _on_update_btn(self) -> None:
        if self._pending_update:
            webbrowser.open(self._pending_update.download_url)
        else:
            self.lbl_update.setText("Checking GitHub Releases…")
            self.check_updates_requested.emit()

    def _pick_wallpaper(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Upload Live Wallpaper Video (max 50 MB)",
            "",
            "Videos (*.mp4 *.webm *.mkv *.mov);;All Files (*.*)",
        )
        if not path:
            return
        ok, msg = validate_mp4_wallpaper(path)
        self.set_wallpaper_status(ok, msg)
        if ok:
            self._settings.live_wallpaper_path = path
            self.lbl_wp_path.setText(path)
            self.set_wallpaper_status(True, f"Uploaded: {msg} — click 'Apply Wallpaper' to activate!")
            self.db.save_settings(self._settings)

    def _clear_wallpaper(self) -> None:
        self._settings.live_wallpaper_path = ""
        self._settings.live_wallpaper_enabled = False
        self._loading = True
        self.sw_wp_en.setChecked(False)
        self._loading = False
        self.lbl_wp_path.setText("No video selected (.mp4 / .webm / .mkv / .mov, max 50 MB)")
        self.lbl_wp_status.setText("Live wallpaper cleared.")
        self.lbl_wp_status.setStyleSheet("color: #858D9E;")
        self._commit()

    def _toggle_widget(self, wtype: str, checked: bool) -> None:
        if self._loading:
            return
        for w in self.db.get_widgets():
            if w.type == wtype:
                w.enabled = checked
                self.db.upsert_widget(w)
        self.widgets_updated.emit()

    def _on_preview_pet(self, msg: str) -> None:
        self._settings.pet_count += 1
        self.lbl_pet_msg.setText(msg)
        self.lbl_pet_count.setText(f"Pets given: {self._settings.pet_count}")
        self.db.save_settings(self._settings)

    def _on_startup_toggled(self, checked: bool) -> None:
        if self._loading:
            return
        win32.set_startup_enabled(checked)
        self._settings.launch_at_startup = checked
        self.db.save_settings(self._settings)

    def _restore_taskbar(self) -> None:
        self._settings.taskbar_style = "normal"
        self.taskbar_style.restore_default()
        self._loading = True
        self.seg_tb_style.set_active("normal")
        self._loading = False
        self._commit()

    def _reset_defaults(self) -> None:
        self.taskbar_style.restore_default()
        self._settings = self.db.reset_settings()
        self.load_from_db()
        self.settings_updated.emit(self._settings)

    def set_ws_clients(self, count: int) -> None:
        self.lbl_ws.setText(f"Connected WebSocket clients: {count}")

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = e.globalPosition().toPoint() - self.pos()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:
        if self._drag_pos is not None:
            self.move(e.globalPosition().toPoint() - self._drag_pos)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e) -> None:
        self._drag_pos = None
        super().mouseReleaseEvent(e)
