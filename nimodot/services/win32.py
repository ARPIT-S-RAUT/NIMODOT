"""Win32 / DWM ctypes helpers for native Windows 10/11 integration."""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import winreg
from ctypes import wintypes

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
dwmapi = ctypes.windll.dwmapi
gdi32 = ctypes.windll.gdi32

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_APPWINDOW = 0x00040000

SW_HIDE = 0
SW_SHOW = 5
SW_MINIMIZE = 6
SW_RESTORE = 9

DWMWA_CLOAKED = 14
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWCP_ROUND = 2

WM_GETICON = 0x007F
WM_CLOSE = 0x0010
ICON_BIG = 1
ICON_SMALL2 = 2
GCLP_HICON = -14
GCLP_HICONSM = -34

VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3
VK_LWIN = 0x5B
VK_S = 0x53
VK_D = 0x44
KEYEVENTF_KEYUP = 0x0002

RUN_KEY_PATH = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run"
APP_VALUE_NAME = "NIMODOT"


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class DEVMODEW(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", ctypes.c_wchar * 32),
        ("dmSpecVersion", wintypes.WORD),
        ("dmDriverVersion", wintypes.WORD),
        ("dmSize", wintypes.WORD),
        ("dmDriverExtra", wintypes.WORD),
        ("dmFields", wintypes.DWORD),
        ("dmPosition", POINT),
        ("dmDisplayOrientation", wintypes.DWORD),
        ("dmDisplayFixedOutput", wintypes.DWORD),
        ("dmColor", ctypes.c_short),
        ("dmDuplex", ctypes.c_short),
        ("dmYResolution", ctypes.c_short),
        ("dmTTOption", ctypes.c_short),
        ("dmCollate", ctypes.c_short),
        ("dmFormName", ctypes.c_wchar * 32),
        ("dmLogPixels", wintypes.WORD),
        ("dmBitsPerPel", wintypes.DWORD),
        ("dmPelsWidth", wintypes.DWORD),
        ("dmPelsHeight", wintypes.DWORD),
        ("dmDisplayFlags", wintypes.DWORD),
        ("dmDisplayFrequency", wintypes.DWORD),
        ("dmICMMethod", wintypes.DWORD),
        ("dmICMIntent", wintypes.DWORD),
        ("dmMediaType", wintypes.DWORD),
        ("dmDitherType", wintypes.DWORD),
        ("dmReserved1", wintypes.DWORD),
        ("dmReserved2", wintypes.DWORD),
        ("dmPanningWidth", wintypes.DWORD),
        ("dmPanningHeight", wintypes.DWORD),
    ]


def get_cursor_pos() -> tuple[int, int]:
    pt = POINT()
    if user32.GetCursorPos(ctypes.byref(pt)):
        return int(pt.x), int(pt.y)
    return 0, 0


def set_tool_window(hwnd: int, no_activate: bool = False) -> None:
    if not hwnd:
        return
    try:
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        style |= WS_EX_TOOLWINDOW
        style &= ~WS_EX_APPWINDOW
        if no_activate:
            style |= WS_EX_NOACTIVATE
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
    except Exception:
        pass


def enable_dark_titlebar(hwnd: int, dark: bool = True) -> None:
    if not hwnd:
        return
    try:
        val = ctypes.c_int(1 if dark else 0)
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass


def get_display_refresh_hz() -> int:
    try:
        dm = DEVMODEW()
        dm.dmSize = ctypes.sizeof(DEVMODEW)
        if user32.EnumDisplaySettingsW(None, -1, ctypes.byref(dm)):
            hz = int(dm.dmDisplayFrequency)
            if 24 <= hz <= 540:
                return hz
    except Exception:
        pass
    return 60


def get_screen_size() -> tuple[int, int]:
    """Returns Qt logical screen size (DIPs) so positioning is dead-center at any DPI scale."""
    try:
        from PySide6.QtGui import QGuiApplication

        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            g = screen.geometry()
            return int(g.width()), int(g.height())
    except Exception:
        pass
    return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))


def get_screen_geometry() -> tuple[int, int, int, int]:
    """Returns (left, top, width, height) in Qt logical DIPs."""
    try:
        from PySide6.QtGui import QGuiApplication

        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            g = screen.geometry()
            return int(g.x()), int(g.y()), int(g.width()), int(g.height())
    except Exception:
        pass
    return 0, 0, int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))


def get_available_geometry() -> tuple[int, int, int, int]:
    """Returns work-area (left, top, width, height) excluding Windows taskbar in Qt logical DIPs."""
    try:
        from PySide6.QtGui import QGuiApplication

        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            g = screen.availableGeometry()
            return int(g.x()), int(g.y()), int(g.width()), int(g.height())
    except Exception:
        pass
    return get_screen_geometry()


def get_active_window_title() -> str:
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "Desktop"
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return "Desktop"
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value.strip() or "Desktop"


def is_foreground_fullscreen(own_pid: int | None = None) -> bool:
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if own_pid and pid.value == own_pid:
        return False

    title = get_active_window_title()
    if title in ("Program Manager", "Desktop", "Windows Input Experience"):
        return False

    rect = RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False
    sw, sh = get_screen_size()
    return rect.left <= 0 and rect.top <= 0 and rect.right >= sw and rect.bottom >= sh


def tap_key(vk: int) -> None:
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


def tap_key_combo(mod: int, vk: int) -> None:
    user32.keybd_event(mod, 0, 0, 0)
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
    user32.keybd_event(mod, 0, KEYEVENTF_KEYUP, 0)


def set_native_taskbar_hidden(hide: bool) -> None:
    cmd = SW_HIDE if hide else SW_SHOW
    for cls, name in (("Shell_TrayWnd", None), ("Shell_SecondaryTrayWnd", None), ("Button", "Start")):
        hwnd = user32.FindWindowW(cls, name)
        if hwnd:
            user32.ShowWindow(hwnd, cmd)


def restore_native_taskbar() -> None:
    set_native_taskbar_hidden(False)


def launch_target(target: str, args: str = "") -> None:
    try:
        if args:
            subprocess.Popen([target, *args.split()], shell=True)
        else:
            os.startfile(target)  # type: ignore[attr-defined]
    except Exception:
        try:
            subprocess.Popen(f'start "" "{target}" {args}', shell=True)
        except Exception:
            pass


def open_quick_settings() -> None:
    """Opens native Windows 11 Quick Settings panel (Win+A)."""
    tap_key_combo(VK_LWIN, 0x41)


def open_task_manager() -> None:
    launch_target("taskmgr.exe")


def lock_workstation() -> None:
    try:
        user32.LockWorkStation()
    except Exception:
        pass


def get_wifi_status() -> tuple[bool, str]:
    """Returns (connected, ssid_or_label) using netsh without flashing a console."""
    try:
        out = subprocess.check_output(
            ["netsh", "wlan", "show", "interfaces"],
            timeout=1.8,
            creationflags=0x08000000,
            text=True,
            errors="ignore",
        )
        state = ""
        ssid = ""
        for line in out.splitlines():
            s = line.strip()
            if s.lower().startswith("state"):
                state = s.split(":", 1)[1].strip().lower()
            elif s.lower().startswith("ssid") and not s.lower().startswith("bssid"):
                ssid = s.split(":", 1)[1].strip()
        if "connected" in state and "disconnected" not in state:
            return True, ssid or "Connected"
        return False, "Disconnected"
    except Exception:
        return False, "Wi-Fi"


def get_bluetooth_enabled() -> bool:
    """Best-effort check for active Bluetooth adapter."""
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command",
             "if (Get-PnpDevice -Class Bluetooth -Status OK -ErrorAction SilentlyContinue) {'ON'} else {'OFF'}"],
            timeout=2.5,
            creationflags=0x08000000,
            text=True,
            errors="ignore",
        ).strip()
        return out == "ON"
    except Exception:
        return False


def get_brightness() -> int | None:
    """Reads current laptop screen brightness (0-100) via WMI."""
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command",
             "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness -ErrorAction Stop).CurrentBrightness"],
            timeout=2.0,
            creationflags=0x08000000,
            text=True,
            errors="ignore",
        ).strip()
        if out.isdigit():
            return max(0, min(100, int(out)))
    except Exception:
        return None
    return None


def set_brightness(percent: int) -> None:
    """Sets laptop screen brightness (0-100) via WMI in a non-blocking daemon thread."""
    import threading

    val = max(5, min(100, int(percent)))

    def worker() -> None:
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 f"(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods -ErrorAction Stop) | Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=1;Brightness={val}}} | Out-Null"],
                timeout=3.0,
                creationflags=0x08000000,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass

    threading.Thread(target=worker, daemon=True).start()


def list_wifi_networks() -> list[dict]:
    """Lists available Wi-Fi networks with signal % and connected status via netsh."""
    connected, active_ssid = get_wifi_status()
    networks: list[dict] = []
    seen: set[str] = set()
    try:
        out = subprocess.check_output(
            ["netsh", "wlan", "show", "networks", "mode=bssid"],
            timeout=2.5,
            creationflags=0x08000000,
            text=True,
            errors="ignore",
        )
        cur_ssid = ""
        cur_auth = ""
        cur_sig = 0
        for raw in out.splitlines():
            line = raw.strip()
            low = line.lower()
            if low.startswith("ssid ") and "bssid" not in low:
                if cur_ssid and cur_ssid not in seen:
                    seen.add(cur_ssid)
                    networks.append({
                        "ssid": cur_ssid,
                        "signal": cur_sig,
                        "auth": cur_auth or "Open",
                        "connected": connected and cur_ssid.lower() == active_ssid.lower(),
                    })
                cur_ssid = line.split(":", 1)[1].strip()
                cur_auth = ""
                cur_sig = 0
            elif low.startswith("authentication"):
                cur_auth = line.split(":", 1)[1].strip()
            elif low.startswith("signal"):
                s_val = line.split(":", 1)[1].strip().rstrip("%")
                if s_val.isdigit():
                    cur_sig = max(cur_sig, int(s_val))
        if cur_ssid and cur_ssid not in seen:
            networks.append({
                "ssid": cur_ssid,
                "signal": cur_sig,
                "auth": cur_auth or "Open",
                "connected": connected and cur_ssid.lower() == active_ssid.lower(),
            })
    except Exception:
        pass
    networks.sort(key=lambda n: (not n["connected"], -n["signal"], n["ssid"].lower()))
    return networks[:12]


def connect_wifi_network(ssid: str) -> tuple[bool, str]:
    """Attempts to connect to a saved Wi-Fi profile via netsh."""
    try:
        out = subprocess.run(
            ["netsh", "wlan", "connect", f"name={ssid}"],
            timeout=4.0,
            creationflags=0x08000000,
            capture_output=True,
            text=True,
            errors="ignore",
        )
        msg = (out.stdout or out.stderr or "").strip()
        if out.returncode == 0 and "successfully" in msg.lower():
            return True, f"Connecting to {ssid}…"
        return False, "Profile not saved — open Wi-Fi Settings to enter password"
    except Exception as exc:
        return False, str(exc)


def list_bluetooth_devices() -> list[dict]:
    """Lists paired / detected Bluetooth devices via Get-PnpDevice."""
    import json

    devices: list[dict] = []
    try:
        ps = (
            "Get-PnpDevice -Class Bluetooth -ErrorAction SilentlyContinue | "
            "Where-Object { $_.FriendlyName -and $_.FriendlyName -notmatch 'Enumerator|Radio|Adapter|Protocol|TDI|LE Generic|Transport' } | "
            "Select-Object FriendlyName, Status -Unique | ConvertTo-Json -Compress"
        )
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", ps],
            timeout=3.5,
            creationflags=0x08000000,
            text=True,
            errors="ignore",
        ).strip()
        if out:
            parsed = json.loads(out)
            if isinstance(parsed, dict):
                parsed = [parsed]
            for item in parsed[:12]:
                name = str(item.get("FriendlyName") or "").strip()
                status = str(item.get("Status") or "Unknown")
                if name:
                    devices.append({"name": name, "status": status, "connected": status.upper() == "OK"})
    except Exception:
        pass
    devices.sort(key=lambda d: (not d["connected"], d["name"].lower()))
    return devices


def send_hotkey(combo: str) -> None:
    """Sends simple keyboard shortcuts such as 'ctrl+shift+m' or 'win+alt+r'."""
    vk_map = {
        "ctrl": 0x11,
        "control": 0x11,
        "shift": 0x10,
        "alt": 0x12,
        "win": VK_LWIN,
    }
    keys = [k.strip().lower() for k in combo.split("+") if k.strip()]
    vks: list[int] = []
    for k in keys:
        if k in vk_map:
            vks.append(vk_map[k])
        elif len(k) == 1 and k.isalnum():
            vks.append(ord(k.upper()))
    if not vks:
        return
    for vk in vks:
        user32.keybd_event(vk, 0, 0, 0)
    for vk in reversed(vks):
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


def open_native_tray_overflow() -> None:
    """Briefly reveals native Windows taskbar & opens Notification Area overflow (Win+B, Enter)."""
    restore_native_taskbar()
    tap_key_combo(VK_LWIN, 0x42)  # Win+B


def attach_to_worker_w(child_hwnd: int) -> bool:
    """Embeds a borderless window behind desktop icons using the Windows WorkerW layer."""
    try:
        progman = user32.FindWindowW("Progman", None)
        if not progman:
            return False
        res = ctypes.c_size_t(0)
        # Tell Progman to spawn the WorkerW behind Desktop icons
        user32.SendMessageTimeoutW(progman, 0x052C, 0xD, 0x1, 0, 1000, ctypes.byref(res))

        worker_target = [0]
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def enum_cb(hwnd, _lp) -> bool:
            defview = user32.FindWindowExW(hwnd, 0, "SHELLDLL_DefView", None)
            if defview:
                worker_target[0] = user32.FindWindowExW(0, hwnd, "WorkerW", None)
            return True

        user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
        parent = worker_target[0] or progman
        user32.SetParent(child_hwnd, parent)
        return True
    except Exception:
        return False


def get_background_apps() -> list[dict]:
    """Detects common tray/background apps running right now."""
    import psutil

    wanted = {
        "discord.exe": ("Discord", "discord"),
        "obs64.exe": ("OBS Studio", "record"),
        "spotify.exe": ("Spotify", "music"),
        "steam.exe": ("Steam", "grid"),
        "epicgameslauncher.exe": ("Epic Games", "grid"),
        "protonvpn.client.exe": ("Proton VPN", "wifi"),
        "protonvpn.exe": ("Proton VPN", "wifi"),
        "utorrent.exe": ("uTorrent", "shelf"),
        "msiafterburner.exe": ("MSI Afterburner", "fps"),
        "brave.exe": ("Brave", "browser"),
        "chrome.exe": ("Chrome", "browser"),
        "code.exe": ("VS Code", "api"),
    }
    found: dict[str, dict] = {}
    try:
        for proc in psutil.process_iter(["pid", "name"]):
            pname = (proc.info.get("name") or "").lower()
            if pname in wanted and pname not in found:
                label, icon = wanted[pname]
                found[pname] = {"name": label, "icon": icon, "pid": proc.info["pid"], "exe": pname}
    except Exception:
        pass
    return list(found.values())


def is_startup_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, APP_VALUE_NAME)
            return bool(val)
    except OSError:
        return False


def set_startup_enabled(enabled: bool) -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                if getattr(sys, "frozen", False):
                    cmd = f'"{sys.executable}"'
                else:
                    script = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "run.py"))
                    cmd = f'"{sys.executable}" "{script}"'
                winreg.SetValueEx(key, APP_VALUE_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, APP_VALUE_NAME)
                except FileNotFoundError:
                    pass
    except OSError:
        pass
