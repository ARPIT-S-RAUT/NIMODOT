"""Zero-dependency Windows Core Audio master volume & mute controller via ctypes COM."""
from __future__ import annotations

import ctypes
import uuid
from ctypes import wintypes

ole32 = ctypes.windll.ole32


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _guid(s: str) -> GUID:
    g = GUID()
    ctypes.memmove(ctypes.byref(g), uuid.UUID(s).bytes_le, 16)
    return g


CLSID_MMDeviceEnumerator = _guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
IID_IMMDeviceEnumerator = _guid("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
IID_IAudioEndpointVolume = _guid("{5CDF2C82-841E-4546-9722-0CF74078229A}")

CLSCTX_ALL = 0x17
E_RENDER = 0
E_CONSOLE = 0
COINIT_APARTMENTTHREADED = 0x2


def _vtable_fn(obj: ctypes.c_void_p, index: int, restype, *argtypes):
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    return proto(vtbl[index])


def _with_endpoint_volume(fn):
    ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
    enum_ptr = ctypes.c_void_p()
    dev_ptr = ctypes.c_void_p()
    vol_ptr = ctypes.c_void_p()
    try:
        hr = ole32.CoCreateInstance(
            ctypes.byref(CLSID_MMDeviceEnumerator),
            None,
            CLSCTX_ALL,
            ctypes.byref(IID_IMMDeviceEnumerator),
            ctypes.byref(enum_ptr),
        )
        if hr < 0 or not enum_ptr.value:
            return None

        get_default = _vtable_fn(enum_ptr, 4, ctypes.c_long, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))
        hr = get_default(enum_ptr, E_RENDER, E_CONSOLE, ctypes.byref(dev_ptr))
        if hr < 0 or not dev_ptr.value:
            return None

        activate = _vtable_fn(
            dev_ptr,
            3,
            ctypes.c_long,
            ctypes.POINTER(GUID),
            wintypes.DWORD,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        )
        hr = activate(dev_ptr, ctypes.byref(IID_IAudioEndpointVolume), CLSCTX_ALL, None, ctypes.byref(vol_ptr))
        if hr < 0 or not vol_ptr.value:
            return None

        return fn(vol_ptr)
    except Exception:
        return None
    finally:
        for ptr in (vol_ptr, dev_ptr, enum_ptr):
            if ptr.value:
                try:
                    release = _vtable_fn(ptr, 2, wintypes.ULONG)
                    release(ptr)
                except Exception:
                    pass


def get_master_volume() -> tuple[int, bool]:
    """Returns (volume_percent 0..100, is_muted)."""
    def _read(vol_ptr: ctypes.c_void_p):
        lvl = ctypes.c_float(0.0)
        muted = wintypes.BOOL(False)
        get_scalar = _vtable_fn(vol_ptr, 9, ctypes.c_long, ctypes.POINTER(ctypes.c_float))
        get_mute = _vtable_fn(vol_ptr, 15, ctypes.c_long, ctypes.POINTER(wintypes.BOOL))
        get_scalar(vol_ptr, ctypes.byref(lvl))
        get_mute(vol_ptr, ctypes.byref(muted))
        return int(round(max(0.0, min(1.0, lvl.value)) * 100.0)), bool(muted.value)

    res = _with_endpoint_volume(_read)
    return res if res is not None else (50, False)


def set_master_volume(percent: int) -> bool:
    """Sets Windows master endpoint volume (0..100) smoothly."""
    val = max(0.0, min(1.0, float(percent) / 100.0))

    def _write(vol_ptr: ctypes.c_void_p):
        set_scalar = _vtable_fn(vol_ptr, 7, ctypes.c_long, ctypes.c_float, ctypes.c_void_p)
        hr = set_scalar(vol_ptr, ctypes.c_float(val), None)
        return hr >= 0

    return bool(_with_endpoint_volume(_write))


def set_master_mute(muted: bool) -> bool:
    def _write(vol_ptr: ctypes.c_void_p):
        set_mute = _vtable_fn(vol_ptr, 14, ctypes.c_long, wintypes.BOOL, ctypes.c_void_p)
        hr = set_mute(vol_ptr, wintypes.BOOL(muted), None)
        return hr >= 0

    return bool(_with_endpoint_volume(_write))
