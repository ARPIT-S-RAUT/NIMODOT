"""Redesigned Liquid Glass Companion Settings Hub with Theme Swatches, Gaming FPS, Dock Editor & API Explorer."""
from __future__ import annotations

import uuid
import webbrowser

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QCheckBox,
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
from ..services.taskbar import TaskbarService
from .companion import NimoBotWidget
from .glass import LiquidGlassPanel, build_pill_stylesheet


class SettingsWindow(QWidget):
    settings_updated = Signal(object)
    widgets_updated = Signal()
    pinned_apps_updated = Signal()
    exit_requested = Signal()

    def __init__(self, db: Database, taskbar: TaskbarService, api_url: str) -> None:
        super().__init__(None)
        self.db = db
        self.taskbar = taskbar
        self.api_url = api_url
        self._settings = db.load_settings()
        self._loading = False
        self._drag_pos: QPoint | None = None

        self.setWindowTitle("NIMODOT — Companion Hub")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(880, 620)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.glass = LiquidGlassPanel(
            self,
            radius=28.0,
            opacity=min(0.92, self._settings.glass_opacity + 0.14),
            theme_id=self._settings.theme,
            enable_sheen=self._settings.enable_cursor_sheen,
            enable_specular=self._settings.enable_specular_border,
        )
        outer.addWidget(self.glass)

        root = QHBoxLayout(self.glass)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Sidebar
        self.sidebar = QFrame()
        self.sidebar.setFixedWidth(226)
        self.sidebar.setStyleSheet("background: rgba(255,255,255,14); border-top-left-radius: 28px; border-bottom-left-radius: 28px; border-right: 1px solid rgba(255,255,255,28);")
        sb = QVBoxLayout(self.sidebar)
        sb.setContentsMargins(16, 22, 16, 18)
        sb.setSpacing(6)

        brand = QHBoxLayout()
        self.brand_nimo = NimoBotWidget(size=42)
        brand.addWidget(self.brand_nimo)
        bc = QVBoxLayout()
        bc.setSpacing(0)
        lbl_b = QLabel("NIMODOT")
        lbl_b.setFont(QFont("Segoe UI Variable Display", 14, QFont.Weight.Bold))
        lbl_v = QLabel(f"Python v{__version__}")
        lbl_v.setProperty("role", "muted")
        lbl_v.setFont(QFont("Segoe UI Variable Text", 9))
        bc.addWidget(lbl_b)
        bc.addWidget(lbl_v)
        brand.addLayout(bc, 1)
        sb.addLayout(brand)
        sb.addSpacing(18)

        self.nav_buttons: list[QPushButton] = []
        nav_items = [
            "Themes & Glass",
            "Island & Gaming",
            "Companion",
            "Widgets",
            "Custom Dock",
            "API & Database",
        ]
        for idx, text in enumerate(nav_items):
            btn = QPushButton(text)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet("text-align: left; padding: 10px 14px; font-size: 12.5px;")
            btn.clicked.connect(lambda _c=False, i=idx: self._select_page(i))
            self.nav_buttons.append(btn)
            sb.addWidget(btn)

        sb.addStretch(1)
        self.sb_footer = QLabel("Full-Stack Edition\nPySide6 · FastAPI · SQLite")
        self.sb_footer.setProperty("role", "muted")
        self.sb_footer.setFont(QFont("Segoe UI Variable Text", 8))
        sb.addWidget(self.sb_footer)
        root.addWidget(self.sidebar)

        # Right Pane
        right = QVBoxLayout()
        right.setContentsMargins(24, 18, 22, 18)
        right.setSpacing(12)

        top = QHBoxLayout()
        self.page_title = QLabel("Themes & Liquid Glass")
        self.page_title.setFont(QFont("Segoe UI Variable Display", 16, QFont.Weight.Bold))
        top.addWidget(self.page_title)
        top.addStretch(1)

        btn_hide = QPushButton("✕")
        btn_hide.setToolTip("Hide to Tray")
        btn_hide.setFixedSize(32, 32)
        btn_hide.setStyleSheet("padding: 0; font-size: 12px;")
        btn_hide.clicked.connect(self.hide)
        top.addWidget(btn_hide)
        right.addLayout(top)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._scroll_wrap(self._build_themes_page()))
        self.stack.addWidget(self._scroll_wrap(self._build_island_page()))
        self.stack.addWidget(self._scroll_wrap(self._build_companion_page()))
        self.stack.addWidget(self._scroll_wrap(self._build_widgets_page()))
        self.stack.addWidget(self._scroll_wrap(self._build_dock_page()))
        self.stack.addWidget(self._scroll_wrap(self._build_api_page()))
        right.addWidget(self.stack, 1)

        root.addLayout(right, 1)

        self._select_page(0)
        self.load_from_db()

    def _scroll_wrap(self, inner: QWidget) -> QScrollArea:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(inner)
        return sc

    def _card(self) -> tuple[QFrame, QVBoxLayout]:
        f = QFrame()
        f.setStyleSheet("background: rgba(255,255,255,18); border-radius: 16px; border: 1px solid rgba(255,255,255,26);")
        lay = QVBoxLayout(f)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        return f, lay

    # ── Pages ─────────────────────────────────────────────────────
    def _build_themes_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(14)

        self.theme_cards: dict[str, QPushButton] = {}
        for category, heading in (("Classic", "CLASSIC LIQUID GLASS"), ("Gaming", "GAMING & RGB EDITIONS")):
            lbl = QLabel(heading)
            lbl.setProperty("role", "accent")
            lbl.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.Bold))
            lay.addWidget(lbl)

            grid = QGridLayout()
            grid.setSpacing(10)
            items = [t for t in THEMES.values() if t.category == category]
            for i, t in enumerate(items):
                btn = QPushButton(f"●  {t.name}")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setFixedHeight(44)
                rgb_tag = "  🌈" if t.is_rgb else ""
                btn.setText(f"●  {t.name}{rgb_tag}")
                btn.setStyleSheet(
                    f"background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 rgb{t.base_rgb}, stop:1 rgb{t.secondary_rgb});"
                    f"color: {t.text_primary}; border: 2px solid {t.accent_hex}; border-radius: 14px; font-weight: 700;"
                )
                btn.clicked.connect(lambda _c=False, tid=t.id: self._pick_theme(tid))
                self.theme_cards[t.id] = btn
                grid.addWidget(btn, i // 3, i % 3)
            lay.addLayout(grid)

        c, cl = self._card()
        r = QHBoxLayout()
        r.addWidget(QLabel("Glass Opacity"))
        self.lbl_opacity = QLabel("72%")
        self.lbl_opacity.setProperty("role", "muted")
        r.addStretch(1)
        r.addWidget(self.lbl_opacity)
        cl.addLayout(r)
        self.sl_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sl_opacity.setRange(30, 94)
        self.sl_opacity.valueChanged.connect(self._on_opacity_changed)
        cl.addWidget(self.sl_opacity)
        lay.addWidget(c)

        c2, cl2 = self._card()
        self.cb_sheen = QCheckBox("Cursor-tracking liquid specular sheen")
        self.cb_specular = QCheckBox("Refractive edge rim highlights")
        self.cb_anims = QCheckBox("Smooth spring & hover animations everywhere")
        for cb in (self.cb_sheen, self.cb_specular, self.cb_anims):
            cb.toggled.connect(self._save_toggles)
            cl2.addWidget(cb)
        lay.addWidget(c2)
        lay.addStretch(1)
        return w

    def _build_island_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(14)

        c, cl = self._card()
        self.cb_island = QCheckBox("Enable Dynamic Island / Notch")
        self.cb_hover_exp = QCheckBox("Auto-expand on mouse hover")
        self.cb_isl_clock = QCheckBox("Show clock inside compact pill")
        self.cb_isl_eq = QCheckBox("Show animated media equalizer")
        self.cb_isl_fps = QCheckBox("Show compact FPS pill in Dynamic Island")
        for cb in (self.cb_island, self.cb_hover_exp, self.cb_isl_clock, self.cb_isl_eq, self.cb_isl_fps):
            cb.toggled.connect(self._save_toggles)
            cl.addWidget(cb)
        lay.addWidget(c)

        style_row = QHBoxLayout()
        btn_pill = QPushButton("Floating Pill Style")
        btn_pill.clicked.connect(lambda: self._pick_island_style("floating_pill"))
        btn_notch = QPushButton("Edge Notch (Top)")
        btn_notch.clicked.connect(lambda: self._pick_island_style("edge_notch"))
        style_row.addWidget(btn_pill)
        style_row.addWidget(btn_notch)
        style_row.addStretch(1)
        lay.addLayout(style_row)

        cg, cgl = self._card()
        tag = QLabel("GAMING & FPS MONITOR")
        tag.setProperty("role", "accent")
        tag.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.Bold))
        cgl.addWidget(tag)
        self.cb_game_auto = QCheckBox("Auto-switch Nimo into Game Mode on fullscreen apps")
        self.cb_fps_overlay = QCheckBox("Pin Gaming FPS HUD widget above games (always-on-top)")
        self.cb_game_auto.toggled.connect(self._save_toggles)
        self.cb_fps_overlay.toggled.connect(self._save_toggles)
        cgl.addWidget(self.cb_game_auto)
        cgl.addWidget(self.cb_fps_overlay)
        hint = QLabel("FPS Source: hooks RivaTuner (RTSS) shared memory automatically when running, otherwise displays live DWM refresh pacing + NVIDIA GPU telemetry.")
        hint.setWordWrap(True)
        hint.setProperty("role", "muted")
        hint.setFont(QFont("Segoe UI Variable Text", 9))
        cgl.addWidget(hint)
        lay.addWidget(cg)
        lay.addStretch(1)
        return w

    def _build_companion_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(14)

        preview_card, pcl = self._card()
        pr = QHBoxLayout()
        self.preview_nimo = NimoBotWidget(size=84)
        self.preview_nimo.petted.connect(self._on_preview_pet)
        pr.addWidget(self.preview_nimo)
        pc = QVBoxLayout()
        self.lbl_pet_stats = QLabel("Click Nimo to test reactions & particle burst!")
        self.lbl_pet_stats.setFont(QFont("Segoe UI Variable Text", 11, QFont.Weight.DemiBold))
        self.lbl_pet_count = QLabel("Total pets given: 0")
        self.lbl_pet_count.setProperty("role", "muted")
        pc.addWidget(self.lbl_pet_stats)
        pc.addWidget(self.lbl_pet_count)
        pr.addLayout(pc, 1)
        pcl.addLayout(pr)
        lay.addWidget(preview_card)

        c, cl = self._card()
        self.cb_comp_en = QCheckBox("Show Nimo inside Dynamic Island")
        self.cb_comp_gaze = QCheckBox("Follow mouse cursor with eyes")
        self.cb_comp_music = QCheckBox("Bounce & dance when music plays")
        self.cb_comp_sleep = QCheckBox("Sleep Mode (zzZ)")
        for cb in (self.cb_comp_en, self.cb_comp_gaze, self.cb_comp_music, self.cb_comp_sleep):
            cb.toggled.connect(self._save_toggles)
            cl.addWidget(cb)
        lay.addWidget(c)

        nc, ncl = self._card()
        ncl.addWidget(QLabel("Companion Name"))
        self.ed_comp_name = QLineEdit()
        self.ed_comp_name.textChanged.connect(self._on_name_changed)
        ncl.addWidget(self.ed_comp_name)
        lay.addWidget(nc)

        mood_row = QHBoxLayout()
        for m in ("auto", "happy", "gaming", "focused", "chill", "sleepy"):
            b = QPushButton(m.title())
            b.clicked.connect(lambda _c=False, md=m: self._pick_mood(md))
            mood_row.addWidget(b)
        lay.addLayout(mood_row)
        lay.addStretch(1)
        return w

    def _build_widgets_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(14)

        c0, cl0 = self._card()
        self.cb_widgets_en = QCheckBox("Enable Desktop Widgets Layer")
        self.cb_widgets_en.toggled.connect(self._save_toggles)
        cl0.addWidget(self.cb_widgets_en)
        lay.addWidget(c0)

        c1, cl1 = self._card()
        self.widget_cbs: dict[str, QCheckBox] = {}
        labels = {
            "clock": "Glass Clock Widget",
            "system_pulse": "System Pulse (CPU / RAM / Power / Net)",
            "media_deck": "Media Deck (Now Playing & Controls)",
            "gaming_fps": "Gaming FPS HUD (Live Sparkline + GPU)",
            "quick_note": "Quick Note Scratchpad (Auto-saved to SQLite)",
        }
        for wtype, text in labels.items():
            cb = QCheckBox(text)
            cb.toggled.connect(lambda checked, wt=wtype: self._toggle_widget(wt, checked))
            self.widget_cbs[wtype] = cb
            cl1.addWidget(cb)
        lay.addWidget(c1)
        lay.addStretch(1)
        return w

    def _build_dock_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(14)

        c, cl = self._card()
        self.cb_dock_en = QCheckBox("Enable Custom Liquid Glass Dock")
        self.cb_dock_mag = QCheckBox("Hover Magnification Spring Effect")
        self.cb_dock_run = QCheckBox("Show Live Running Windows")
        self.cb_dock_stat = QCheckBox("Show Status Capsule (Mute / Battery / Clock)")
        self.cb_hide_tb = QCheckBox("Hide Native Windows Taskbar (auto-restores on exit)")
        for cb in (self.cb_dock_en, self.cb_dock_mag, self.cb_dock_run, self.cb_dock_stat, self.cb_hide_tb):
            cb.toggled.connect(self._save_toggles)
            cl.addWidget(cb)
        lay.addWidget(c)

        cs, csl = self._card()
        sr = QHBoxLayout()
        sr.addWidget(QLabel("Dock Icon Size"))
        self.lbl_dock_sz = QLabel("46 px")
        self.lbl_dock_sz.setProperty("role", "muted")
        sr.addStretch(1)
        sr.addWidget(self.lbl_dock_sz)
        csl.addLayout(sr)
        self.sl_dock_sz = QSlider(Qt.Orientation.Horizontal)
        self.sl_dock_sz.setRange(36, 60)
        self.sl_dock_sz.valueChanged.connect(self._on_dock_size_changed)
        csl.addWidget(self.sl_dock_sz)
        lay.addWidget(cs)

        # Pinned App Editor
        cp, cpl = self._card()
        tag = QLabel("PINNED LAUNCHERS (SQLITE)")
        tag.setProperty("role", "accent")
        tag.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.Bold))
        cpl.addWidget(tag)
        add_row = QHBoxLayout()
        self.ed_pin_name = QLineEdit()
        self.ed_pin_name.setPlaceholderText("App Name (e.g. Steam)")
        self.ed_pin_path = QLineEdit()
        self.ed_pin_path.setPlaceholderText("Command or Path (e.g. steam:// or notepad.exe)")
        self.ed_pin_glyph = QLineEdit()
        self.ed_pin_glyph.setPlaceholderText("🎮")
        self.ed_pin_glyph.setFixedWidth(48)
        btn_add_pin = QPushButton("Add")
        btn_add_pin.setProperty("accent", True)
        btn_add_pin.clicked.connect(self._add_pinned_app)
        add_row.addWidget(self.ed_pin_name, 1)
        add_row.addWidget(self.ed_pin_path, 2)
        add_row.addWidget(self.ed_pin_glyph)
        add_row.addWidget(btn_add_pin)
        cpl.addLayout(add_row)
        self.pinned_list_layout = QVBoxLayout()
        cpl.addLayout(self.pinned_list_layout)
        lay.addWidget(cp)

        btn_restore = QPushButton("Restore Native Windows Taskbar Now")
        btn_restore.clicked.connect(self._restore_taskbar)
        lay.addWidget(btn_restore, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addStretch(1)
        return w

    def _build_api_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(14)

        ca, cal = self._card()
        tag = QLabel("LOCAL FASTAPI & WEBSOCKET SERVER")
        tag.setProperty("role", "accent")
        tag.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.Bold))
        cal.addWidget(tag)
        self.lbl_api_info = QLabel(f"REST API: {self.api_url}\nSwagger Docs: {self.api_url}/docs\nWebSocket Stream: ws://127.0.0.1:8765/ws/live")
        self.lbl_api_info.setFont(QFont("Consolas", 10))
        cal.addWidget(self.lbl_api_info)
        self.lbl_ws_count = QLabel("Connected WebSocket clients: 0")
        self.lbl_ws_count.setProperty("role", "muted")
        cal.addWidget(self.lbl_ws_count)
        btn_docs = QPushButton("Open Interactive Swagger Docs (/docs)")
        btn_docs.setProperty("accent", True)
        btn_docs.clicked.connect(lambda: webbrowser.open(f"{self.api_url}/docs"))
        cal.addWidget(btn_docs, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(ca)

        cdb, cdbl = self._card()
        tag2 = QLabel("SQLITE DATABASE & STARTUP")
        tag2.setProperty("role", "accent")
        tag2.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.Bold))
        cdbl.addWidget(tag2)
        self.lbl_db_stats = QLabel("")
        self.lbl_db_stats.setProperty("role", "muted")
        self.lbl_db_stats.setWordWrap(True)
        cdbl.addWidget(self.lbl_db_stats)
        self.cb_startup = QCheckBox("Launch NIMODOT when Windows starts")
        self.cb_startup.toggled.connect(self._on_startup_toggled)
        cdbl.addWidget(self.cb_startup)
        lay.addWidget(cdb)

        actions = QHBoxLayout()
        btn_reset = QPushButton("Reset Settings")
        btn_reset.clicked.connect(self._reset_defaults)
        btn_exit = QPushButton("Exit NIMODOT")
        btn_exit.setStyleSheet("color: #FB7185;")
        btn_exit.clicked.connect(self.exit_requested.emit)
        actions.addWidget(btn_reset)
        actions.addWidget(btn_exit)
        actions.addStretch(1)
        lay.addLayout(actions)
        lay.addStretch(1)
        return w

    # ── State Sync ────────────────────────────────────────────────
    def load_from_db(self) -> None:
        self._loading = True
        s = self.db.load_settings()
        self._settings = s

        self.sl_opacity.setValue(int(s.glass_opacity * 100))
        self.lbl_opacity.setText(f"{int(s.glass_opacity * 100)}%")
        self.cb_sheen.setChecked(s.enable_cursor_sheen)
        self.cb_specular.setChecked(s.enable_specular_border)
        self.cb_anims.setChecked(s.enable_animations)

        self.cb_island.setChecked(s.island_enabled)
        self.cb_hover_exp.setChecked(s.island_auto_expand_hover)
        self.cb_isl_clock.setChecked(s.island_show_clock)
        self.cb_isl_eq.setChecked(s.island_show_visualizer)
        self.cb_isl_fps.setChecked(s.island_show_fps_pill)
        self.cb_game_auto.setChecked(s.gaming_mode_auto)
        self.cb_fps_overlay.setChecked(s.gaming_fps_overlay)

        self.cb_comp_en.setChecked(s.companion_enabled)
        self.cb_comp_gaze.setChecked(s.companion_follow_cursor)
        self.cb_comp_music.setChecked(s.companion_react_music)
        self.cb_comp_sleep.setChecked(s.companion_sleeping)
        self.ed_comp_name.setText(s.companion_name)
        self.lbl_pet_count.setText(f"Total pets given: {s.pet_count}")

        self.cb_widgets_en.setChecked(s.widgets_enabled)
        widgets = {w.type: w for w in self.db.get_widgets()}
        for wtype, cb in self.widget_cbs.items():
            cb.setChecked(widgets[wtype].enabled if wtype in widgets else False)

        self.cb_dock_en.setChecked(s.dock_enabled)
        self.cb_dock_mag.setChecked(s.dock_hover_magnification)
        self.cb_dock_run.setChecked(s.dock_show_running_apps)
        self.cb_dock_stat.setChecked(s.dock_show_status_capsule)
        self.cb_hide_tb.setChecked(s.hide_native_taskbar)
        self.sl_dock_sz.setValue(s.dock_icon_size)
        self.lbl_dock_sz.setText(f"{s.dock_icon_size} px")

        self.cb_startup.setChecked(win32.is_startup_enabled())
        stats = self.db.get_stats()
        self.lbl_db_stats.setText(
            f"Path: {stats['db_path']}\nSize: {stats['size_kb']} KB · Widgets: {stats['counts']['widgets']} · "
            f"Pinned Apps: {stats['counts']['pinned_apps']} · Shelf: {stats['counts']['shelf_files']} · "
            f"Telemetry Samples: {stats['counts']['telemetry_samples']}"
        )

        self._refresh_pinned_editor()
        self._apply_visual_theme(s)
        self._loading = False

    def _apply_visual_theme(self, s: AppSettings) -> None:
        self.setStyleSheet(build_pill_stylesheet(s.theme))
        self.glass.apply_style(
            theme_id=s.theme,
            opacity=min(0.92, s.glass_opacity + 0.14),
            enable_sheen=s.enable_cursor_sheen,
            enable_specular=s.enable_specular_border,
        )
        for bot in (self.brand_nimo, self.preview_nimo):
            bot.apply_settings(s.theme, s.companion_mood, s.companion_sleeping, s.companion_follow_cursor, s.companion_react_music)

    def set_ws_clients(self, count: int) -> None:
        self.lbl_ws_count.setText(f"Connected WebSocket clients: {count}")

    def _select_page(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        titles = [
            "Themes & Liquid Glass",
            "Dynamic Island & Gaming FPS",
            "Expressive Companion (Nimo)",
            "Desktop Widgets",
            "Custom Glass Dock",
            "Local API & SQLite Database",
        ]
        self.page_title.setText(titles[idx])
        for i, btn in enumerate(self.nav_buttons):
            btn.setProperty("accent", i == idx)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _commit(self) -> None:
        self.db.save_settings(self._settings)
        self._apply_visual_theme(self._settings)
        self.settings_updated.emit(self._settings)

    def _pick_theme(self, tid: str) -> None:
        self._settings.theme = tid  # type: ignore[assignment]
        self._commit()

    def _pick_island_style(self, style: str) -> None:
        self._settings.island_style = style  # type: ignore[assignment]
        self._commit()

    def _pick_mood(self, mood: str) -> None:
        self._settings.companion_mood = mood  # type: ignore[assignment]
        self._settings.companion_sleeping = (mood == "sleepy")
        self._loading = True
        self.cb_comp_sleep.setChecked(self._settings.companion_sleeping)
        self._loading = False
        self._commit()

    def _on_opacity_changed(self, val: int) -> None:
        if self._loading:
            return
        self._settings.glass_opacity = round(val / 100.0, 2)
        self.lbl_opacity.setText(f"{val}%")
        self._commit()

    def _on_dock_size_changed(self, val: int) -> None:
        if self._loading:
            return
        self._settings.dock_icon_size = val
        self.lbl_dock_sz.setText(f"{val} px")
        self._commit()

    def _on_name_changed(self, text: str) -> None:
        if self._loading:
            return
        self._settings.companion_name = text.strip() or "Nimo"
        self._commit()

    def _on_preview_pet(self, msg: str) -> None:
        self._settings.pet_count += 1
        self.lbl_pet_stats.setText(msg)
        self.lbl_pet_count.setText(f"Total pets given: {self._settings.pet_count}")
        self.db.save_settings(self._settings)

    def _save_toggles(self) -> None:
        if self._loading:
            return
        s = self._settings
        s.enable_cursor_sheen = self.cb_sheen.isChecked()
        s.enable_specular_border = self.cb_specular.isChecked()
        s.enable_animations = self.cb_anims.isChecked()
        s.island_enabled = self.cb_island.isChecked()
        s.island_auto_expand_hover = self.cb_hover_exp.isChecked()
        s.island_show_clock = self.cb_isl_clock.isChecked()
        s.island_show_visualizer = self.cb_isl_eq.isChecked()
        s.island_show_fps_pill = self.cb_isl_fps.isChecked()
        s.gaming_mode_auto = self.cb_game_auto.isChecked()
        s.gaming_fps_overlay = self.cb_fps_overlay.isChecked()
        s.companion_enabled = self.cb_comp_en.isChecked()
        s.companion_follow_cursor = self.cb_comp_gaze.isChecked()
        s.companion_react_music = self.cb_comp_music.isChecked()
        s.companion_sleeping = self.cb_comp_sleep.isChecked()
        s.widgets_enabled = self.cb_widgets_en.isChecked()
        s.dock_enabled = self.cb_dock_en.isChecked()
        s.dock_hover_magnification = self.cb_dock_mag.isChecked()
        s.dock_show_running_apps = self.cb_dock_run.isChecked()
        s.dock_show_status_capsule = self.cb_dock_stat.isChecked()
        s.hide_native_taskbar = self.cb_hide_tb.isChecked()
        self._commit()

    def _toggle_widget(self, wtype: str, checked: bool) -> None:
        if self._loading:
            return
        for w in self.db.get_widgets():
            if w.type == wtype:
                w.enabled = checked
                self.db.upsert_widget(w)
        self.widgets_updated.emit()

    def _refresh_pinned_editor(self) -> None:
        while self.pinned_list_layout.count():
            item = self.pinned_list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for app in self.db.get_pinned_apps():
            row_w = QWidget()
            r = QHBoxLayout(row_w)
            r.setContentsMargins(0, 2, 0, 2)
            r.addWidget(QLabel(f"{app.glyph}  {app.name}"))
            p = QLabel(app.path)
            p.setProperty("role", "muted")
            r.addWidget(p, 1)
            btn_del = QPushButton("Remove")
            btn_del.setStyleSheet("padding: 3px 10px; font-size: 11px;")
            btn_del.clicked.connect(lambda _c=False, aid=app.id: self._remove_pinned(aid))
            r.addWidget(btn_del)
            self.pinned_list_layout.addWidget(row_w)

    def _add_pinned_app(self) -> None:
        name = self.ed_pin_name.text().strip()
        path = self.ed_pin_path.text().strip()
        glyph = self.ed_pin_glyph.text().strip() or "🚀"
        if not name or not path:
            return
        t = get_theme(self._settings.theme)
        self.db.upsert_pinned_app(
            PinnedApp(id=f"p-{uuid.uuid4().hex[:6]}", name=name, path=path, glyph=glyph, accent=t.accent_hex, sort_order=99)
        )
        self.ed_pin_name.clear()
        self.ed_pin_path.clear()
        self.ed_pin_glyph.clear()
        self._refresh_pinned_editor()
        self.pinned_apps_updated.emit()

    def _remove_pinned(self, app_id: str) -> None:
        self.db.delete_pinned_app(app_id)
        self._refresh_pinned_editor()
        self.pinned_apps_updated.emit()

    def _on_startup_toggled(self, checked: bool) -> None:
        if self._loading:
            return
        win32.set_startup_enabled(checked)
        self._settings.launch_at_startup = checked
        self.db.save_settings(self._settings)

    def _restore_taskbar(self) -> None:
        self._settings.hide_native_taskbar = False
        self.taskbar.restore_native()
        self._loading = True
        self.cb_hide_tb.setChecked(False)
        self._loading = False
        self._commit()

    def _reset_defaults(self) -> None:
        self.taskbar.restore_native()
        self._settings = self.db.reset_settings()
        self.load_from_db()
        self.settings_updated.emit(self._settings)

    # Draggable frameless window
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.pos()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None
        super().mouseReleaseEvent(event)
