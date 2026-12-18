# NIMODOT

> **Direct Download (Windows 10/11 x64):** [**Download NIMODOT v0.1.0 (.exe)**](https://github.com/ARPIT-S-RAUT/NIMODOT/releases/latest/download/NIMODOT-v0.1.0-win-x64.exe) — *self-contained single file, no .NET install required!*  
> Browse all versions on the [Releases page](https://github.com/ARPIT-S-RAUT/NIMODOT/releases).

An independent, free, native Windows 10/11 desktop enhancement suite featuring:

- **Liquid Glass Dynamic Island / Notch** — Spring-animated floating pill or edge-docked notch with DWM acrylic/blur backdrop, specular rim highlights, cursor-tracking caustic sheen, live media controls (GSMTC), Focus/Pomodoro timer, quick volume controls, and a drag-and-drop File Shelf.
- **NIMODOT Companion** — An expressive, living dot companion nestled in the island that blinks, follows your cursor, bounces to music playback, reacts to system load and battery charging, and responds to clicks and pets.
- **Liquid Glass Desktop Widgets** — Draggable, auto-positioned translucent cards for **Clock**, **System Pulse** (CPU/RAM/Battery), **Media Deck**, and **Quick Note** (auto-saved).
- **Custom Glass Taskbar / Dock** — Floating Liquid Glass dock with Start/Search launchers, pinned apps, live running windows with active indicators, hover magnification, system tray status capsule (volume, battery, clock), and an optional safe native Windows taskbar auto-hide toggle.
- **Settings Hub & System Tray** — Live-updating configuration window for Glass themes (Obsidian, Frosted Light, Aurora, Crimson, Emerald), opacity, Island style/position, Companion mood/behavior, Widgets, Dock, and Launch at Startup.

## Tech Stack

- **C# / .NET 8** (`net8.0-windows10.0.19041.0`)
- **WPF** with `PerMonitorV2` DPI awareness
- **Win32 / DWM Composition** (`SetWindowCompositionAttribute`, `DwmSetWindowAttribute`, CoreAudio COM, `Shell_TrayWnd` safe restore)
- **WinRT GSMTC** (`GlobalSystemMediaTransportControlsSessionManager`) for native Windows media integration

## Build & Run

```powershell
dotnet restore
dotnet build -c Release
dotnet run --project src\NIMODOT\NIMODOT.csproj
```

## Safety Guarantee

If you enable **Hide Native Windows Taskbar**, NIMODOT automatically restores the native Windows taskbar on clean exit, unhandled exceptions, or via the system tray menu (`Restore Windows Taskbar`).
