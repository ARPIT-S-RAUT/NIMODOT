"""SQLite persistence repository for NIMODOT settings, widgets, dock apps, shelf & telemetry history."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from .models import AppSettings, PinnedApp, ShelfItem, SystemTelemetry, WidgetConfig


def get_data_dir() -> Path:
    appdata = os.environ.get("APPDATA") or str(Path.home())
    data_dir = Path(appdata) / "NIMODOT"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


class Database:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or (get_data_dir() / "nimodot.db")
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._init_schema()
        self._seed_defaults()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS widgets (
                    id TEXT PRIMARY KEY,
                    type TEXT NOT NULL,
                    enabled INTEGER NOT NULL,
                    left_pos INTEGER NOT NULL,
                    top_pos INTEGER NOT NULL,
                    locked INTEGER NOT NULL,
                    note_text TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS pinned_apps (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    path TEXT NOT NULL,
                    arguments TEXT NOT NULL DEFAULT '',
                    glyph TEXT NOT NULL DEFAULT '📁',
                    accent TEXT NOT NULL DEFAULT '#7DD3FC',
                    sort_order INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS shelf_files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    added_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS telemetry_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    cpu REAL NOT NULL,
                    ram REAL NOT NULL,
                    gpu REAL,
                    fps REAL NOT NULL
                );
                """
            )
            self._conn.commit()

    def _seed_defaults(self) -> None:
        with self._lock:
            # Ensure all built-in widgets exist cleanly (supports upgrades from v0.2 -> v0.3)
            defaults = [
                WidgetConfig(id="w-clock", type="clock", enabled=True, left=34, top=72),
                WidgetConfig(id="w-mond", type="mond_clock", enabled=False, left=520, top=110),
                WidgetConfig(id="w-focus", type="focus_ring", enabled=True, left=306, top=72),
                WidgetConfig(id="w-system", type="system_pulse", enabled=True, left=34, top=206),
                WidgetConfig(id="w-calendar", type="week_calendar", enabled=True, left=306, top=196),
                WidgetConfig(id="w-media", type="media_deck", enabled=False, left=34, top=356),
                WidgetConfig(id="w-fps", type="gaming_fps", enabled=False, left=306, top=336),
                WidgetConfig(id="w-note", type="quick_note", enabled=False, left=34, top=490),
            ]
            for w in defaults:
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO widgets (id, type, enabled, left_pos, top_pos, locked, note_text)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (w.id, w.type, int(w.enabled), w.left, w.top, int(w.locked), w.note_text),
                )
            self._conn.commit()

            row = self._conn.execute("SELECT COUNT(*) FROM pinned_apps").fetchone()
            if row[0] == 0:
                apps = [
                    PinnedApp(id="p-explorer", name="Explorer", path="explorer.exe", glyph="📁", accent="#FBBF24", sort_order=0),
                    PinnedApp(id="p-terminal", name="Terminal", path="wt.exe", glyph="⌨", accent="#38BDF8", sort_order=1),
                    PinnedApp(id="p-browser", name="Browser", path="msedge.exe", glyph="🌐", accent="#60A5FA", sort_order=2),
                    PinnedApp(id="p-notepad", name="Notepad", path="notepad.exe", glyph="📝", accent="#A78BFA", sort_order=3),
                    PinnedApp(id="p-settings", name="Win Settings", path="ms-settings:", glyph="⚙", accent="#94A3B8", sort_order=4),
                ]
                for a in apps:
                    self.upsert_pinned_app(a)

            if self._conn.execute("SELECT value FROM settings WHERE key='app_settings'").fetchone() is None:
                self.save_settings(AppSettings())

    # ── Settings ──────────────────────────────────────────────────
    def load_settings(self) -> AppSettings:
        with self._lock:
            row = self._conn.execute("SELECT value FROM settings WHERE key='app_settings'").fetchone()
            if not row:
                return AppSettings()
            try:
                return AppSettings.model_validate_json(row["value"])
            except Exception:
                return AppSettings()

    def save_settings(self, settings: AppSettings) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO settings (key, value, updated_at)
                VALUES ('app_settings', ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (settings.model_dump_json(), time.time()),
            )
            self._conn.commit()

    # ── Widgets ───────────────────────────────────────────────────
    def get_widgets(self) -> list[WidgetConfig]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM widgets").fetchall()
            out: list[WidgetConfig] = []
            for r in rows:
                try:
                    out.append(
                        WidgetConfig(
                            id=r["id"],
                            type=r["type"],
                            enabled=bool(r["enabled"]),
                            left=r["left_pos"],
                            top=r["top_pos"],
                            locked=bool(r["locked"]),
                            note_text=r["note_text"],
                        )
                    )
                except Exception:
                    # Skip unknown future widget types so downgrades/upgrades never crash
                    continue
            return out

    def upsert_widget(self, w: WidgetConfig) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO widgets (id, type, enabled, left_pos, top_pos, locked, note_text)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    type=excluded.type,
                    enabled=excluded.enabled,
                    left_pos=excluded.left_pos,
                    top_pos=excluded.top_pos,
                    locked=excluded.locked,
                    note_text=excluded.note_text
                """,
                (w.id, w.type, int(w.enabled), w.left, w.top, int(w.locked), w.note_text),
            )
            self._conn.commit()

    # ── Pinned Apps ───────────────────────────────────────────────
    def get_pinned_apps(self) -> list[PinnedApp]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM pinned_apps ORDER BY sort_order, name").fetchall()
            return [
                PinnedApp(
                    id=r["id"],
                    name=r["name"],
                    path=r["path"],
                    arguments=r["arguments"],
                    glyph=r["glyph"],
                    accent=r["accent"],
                    sort_order=r["sort_order"],
                )
                for r in rows
            ]

    def upsert_pinned_app(self, app: PinnedApp) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO pinned_apps (id, name, path, arguments, glyph, accent, sort_order)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,
                    path=excluded.path,
                    arguments=excluded.arguments,
                    glyph=excluded.glyph,
                    accent=excluded.accent,
                    sort_order=excluded.sort_order
                """,
                (app.id, app.name, app.path, app.arguments, app.glyph, app.accent, app.sort_order),
            )
            self._conn.commit()

    def delete_pinned_app(self, app_id: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM pinned_apps WHERE id=?", (app_id,))
            self._conn.commit()

    # ── File Shelf ────────────────────────────────────────────────
    def get_shelf(self) -> list[ShelfItem]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM shelf_files ORDER BY added_at DESC").fetchall()
            return [
                ShelfItem(id=r["id"], path=r["path"], name=r["name"], added_at=r["added_at"])
                for r in rows
            ]

    def add_shelf_file(self, path: str) -> ShelfItem:
        name = Path(path).name or path
        now = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO shelf_files (path, name, added_at)
                VALUES (?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET added_at=excluded.added_at
                """,
                (path, name, now),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM shelf_files WHERE path=?", (path,)).fetchone()
            return ShelfItem(id=row["id"], path=row["path"], name=row["name"], added_at=row["added_at"])

    def clear_shelf(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM shelf_files")
            self._conn.commit()

    # ── Telemetry History (last 200 samples for charts / API) ────
    def record_telemetry(self, snap: SystemTelemetry) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO telemetry_history (ts, cpu, ram, gpu, fps) VALUES (?, ?, ?, ?, ?)",
                (snap.timestamp or time.time(), snap.cpu_percent, snap.ram_percent, snap.gpu_percent, snap.fps_estimate),
            )
            self._conn.execute(
                "DELETE FROM telemetry_history WHERE id NOT IN (SELECT id FROM telemetry_history ORDER BY id DESC LIMIT 200)"
            )
            self._conn.commit()

    def get_telemetry_history(self, limit: int = 60) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT ts, cpu, ram, gpu, fps FROM telemetry_history ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in reversed(rows)]

    def get_stats(self) -> dict[str, Any]:
        with self._lock:
            size_kb = round(self.db_path.stat().st_size / 1024, 1) if self.db_path.exists() else 0.0
            counts = {
                "widgets": self._conn.execute("SELECT COUNT(*) FROM widgets").fetchone()[0],
                "pinned_apps": self._conn.execute("SELECT COUNT(*) FROM pinned_apps").fetchone()[0],
                "shelf_files": self._conn.execute("SELECT COUNT(*) FROM shelf_files").fetchone()[0],
                "telemetry_samples": self._conn.execute("SELECT COUNT(*) FROM telemetry_history").fetchone()[0],
            }
            return {"db_path": str(self.db_path), "size_kb": size_kb, "counts": counts}

    def reset_settings(self) -> AppSettings:
        fresh = AppSettings()
        self.save_settings(fresh)
        return fresh

    def close(self) -> None:
        with self._lock:
            self._conn.close()
