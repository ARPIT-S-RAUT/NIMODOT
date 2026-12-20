"""Windows 10/11 Microphone & Camera active privacy indicator detector."""
from __future__ import annotations

import winreg

CONSENT_BASE = r"SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"


def _is_capability_active(capability: str) -> tuple[bool, str]:
    """Returns (in_use, app_name) by inspecting Windows ConsentStore LastUsedTimeStop == 0."""
    root = f"{CONSENT_BASE}\\{capability}"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, root) as key:
            idx = 0
            while True:
                try:
                    sub = winreg.EnumKey(key, idx)
                    idx += 1
                except OSError:
                    break
                if sub == "NonPackaged":
                    found, app = _scan_subkey(f"{root}\\NonPackaged")
                    if found:
                        return True, app
                    continue
                found, app = _check_leaf(f"{root}\\{sub}", sub)
                if found:
                    return True, app
    except OSError:
        pass
    return False, ""


def _scan_subkey(path: str) -> tuple[bool, str]:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            idx = 0
            while True:
                try:
                    sub = winreg.EnumKey(key, idx)
                    idx += 1
                except OSError:
                    break
                found, app = _check_leaf(f"{path}\\{sub}", sub)
                if found:
                    return True, app
    except OSError:
        pass
    return False, ""


def _check_leaf(path: str, raw_name: str) -> tuple[bool, str]:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as leaf:
            start, _ = winreg.QueryValueEx(leaf, "LastUsedTimeStart")
            stop, _ = winreg.QueryValueEx(leaf, "LastUsedTimeStop")
            if int(start) > 0 and int(stop) == 0:
                clean = raw_name.split("#")[-1].split("_")[0]
                if clean.lower().endswith(".exe"):
                    clean = clean[:-4]
                return True, clean
    except OSError:
        pass
    return False, ""


def get_privacy_status() -> dict[str, object]:
    mic_on, mic_app = _is_capability_active("microphone")
    cam_on, cam_app = _is_capability_active("webcam")
    return {
        "mic_active": mic_on,
        "mic_app": mic_app,
        "cam_active": cam_on,
        "cam_app": cam_app,
    }
