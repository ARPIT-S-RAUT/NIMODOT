# NIMODOT

> **Full-Stack Python Edition (`v0.8.1`)** — The previous C#/.NET 8 release (`v0.1.0`) is preserved on the [`v1-csharp`](https://github.com/ARPIT-S-RAUT/NIMODOT/tree/v1-csharp) branch and [`v0.1.0` Release](https://github.com/ARPIT-S-RAUT/NIMODOT/releases/tag/v0.1.0).  
> **Download Windows EXE (`v0.8.1`):** [**Download NIMODOT-v0.8.1-win-x64.exe**](https://github.com/ARPIT-S-RAUT/NIMODOT/releases/download/v0.8.1/NIMODOT-v0.8.1-win-x64.exe) · [All Releases](https://github.com/ARPIT-S-RAUT/NIMODOT/releases)

An independent, free, native **Windows 10/11** desktop enhancement suite featuring a **60 FPS Liquid Glass Dynamic Island** (**4 notch styles × 3 sizes**), **31 themes** (including **16 visual Design presets** with crisp dark/light adaptive contrast), **real Windows Core Audio Volume + 16-wallpaper 1-click strip**, **Clipboard History**, **live mic/camera Privacy Dots**, **TranslucentTB-style Taskbar, Start Menu, Control Center & Tray Overflow customizer** (`NimodotTaskbarTAP.dll` with `IBorder` support), **Lively-style live wallpaper engine**, **real GSMTC media sync with cover-color glow & 5 visualizer themes**, **standalone live Gaming FPS HUD** (`RTSS` → bundled Intel `PresentMon` TCP bridge → `DWM`), **expressive Nimo bot**, **8 desktop widgets** (including the frameless **Mond Stencil Clock**), **SQLite persistence**, and a **local FastAPI REST + WebSocket API**.

## Tech Stack

- **Desktop UI:** `PySide6` (Qt 6) with custom `QPainter` Liquid Glass rendering & `QPropertyAnimation` spring physics
- **Backend API:** `FastAPI` + `Uvicorn` + `WebSocket` live telemetry stream (`http://127.0.0.1:8765/docs`)
- **Validation:** `Pydantic v2` models (`AppSettings`, `SystemTelemetry`, `WidgetConfig`, `PinnedApp`, `SettingsPatch`)
- **Persistence:** `SQLite` (WAL mode) storing settings, widget layouts, pinned dock launchers, stashed shelf files & telemetry history (`%AppData%\NIMODOT\nimodot.db`)
- **OS Integration:** Win32 / DWM `ctypes`, `psutil`, RTSS shared-memory FPS hook, NVIDIA GPU polling (`nvidia-smi`), and safe auto-restoring `Shell_TrayWnd` taskbar control

## Architecture

```text
nimodot/
├── core/
│   ├── models.py       # Pydantic v2 schemas
│   ├── themes.py       # 10 Classic & Gaming Liquid Glass themes
│   ├── database.py     # SQLite repository layer
│   └── events.py       # Qt Signal event bus
├── api/
│   └── server.py       # FastAPI REST API + /ws/live WebSocket stream
├── services/
│   ├── win32.py        # ctypes Win32/DWM, fullscreen game detection, startup
│   ├── monitor.py      # CPU, RAM, GPU, Net, Battery & Gaming FPS monitor
│   ├── media.py        # Media playback controls & player detection
│   └── taskbar.py      # Window enumeration, HICON->QPixmap, safe taskbar toggle
└── ui/
    ├── glass.py        # LiquidGlassPanel (caustic dome, sheen, RGB chroma rim)
    ├── companion.py    # Brand-new expressive NimoBot custom QPainter face
    ├── island.py       # Spring-animated Dynamic Island + Gaming FPS tab
    ├── widgets.py      # Draggable Clock, System, Media, Gaming FPS & Note widgets
    ├── dock.py         # Floating Glass Dock with hover magnification & live apps
    ├── settings_window.py  # Companion Hub (themes, FPS, pinned editor, API docs)
    └── tray.py         # Vector system tray icon & menu
```

## 31 Liquid Glass & Design Themes

- **16 Design Presets (4×4 visual cards):** Classic, Instrument, Frosted Glass, NEON, Paper, Terminal, BRUTALIST, Aurora, Prism Glass, Material, Mica, DOT MATRIX, HARDWARE, Frutiger Aero, Retro 98, POCKET
- **Classic:** Obsidian, Frosted Light, Aurora, Crimson, Emerald, Venu Sapphire, Notchify OLED
- **Scenic:** Dusk Peaks, Crimson Ridge, Pastel Horizon
- **Gaming & RGB:** Cyber Neon, Stealth RGB *(live chroma breathing rim)*, Valorant Pulse, Matrix Acid, Sunset Gold

## Run From Source

```powershell
py -3.14 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

## Local API Endpoints

While NIMODOT is running, open **[http://127.0.0.1:8765/docs](http://127.0.0.1:8765/docs)** for interactive Swagger docs:

- `GET /api/health` — app version, WS client count, SQLite stats
- `GET /api/themes` — all 10 Classic & Gaming theme palettes
- `GET /api/settings` / `PATCH /api/settings` — read & live-update UI settings
- `GET /api/telemetry` / `GET /api/telemetry/history` — live CPU/RAM/GPU/FPS + SQLite history
- `GET /api/media` / `POST /api/media/{playpause|next|prev}` — playback control
- `GET /api/widgets` / `PUT /api/widgets/{id}` — manage desktop widgets
- `GET /api/pinned-apps` / `POST /api/pinned-apps` / `DELETE /api/pinned-apps/{id}` — customize dock launchers
- `GET /api/shelf` / `DELETE /api/shelf` — manage Dynamic Island File Shelf
- `POST /api/companion/pet` — boop **Nimo** remotely
- `WS /ws/live` — real-time JSON stream of settings, media & telemetry
