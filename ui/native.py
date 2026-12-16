"""Windows integration (plain ctypes, no extra packages; every call is a safe no-op elsewhere).

* keeps the window topmost, above full-screen (borderless) Teams / Zoom / Meet windows
* hides the window from screen sharing and recording (Windows 10 2004+)
"""
import ctypes
import sys

IS_WIN = sys.platform == "win32"

_HWND_TOPMOST, _HWND_NOTOPMOST = -1, -2
_SWP_NOSIZE, _SWP_NOMOVE, _SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
_WDA_NONE, _WDA_MONITOR, _WDA_EXCLUDEFROMCAPTURE = 0x00, 0x01, 0x11


def _hwnd(widget):
    return ctypes.c_void_p(int(widget.winId()))


def float_window(widget, on_top=True):
    """Re-assert topmost (Qt sets it too; this keeps it above full-screen meeting windows)."""
    if not IS_WIN:
        return False
    try:
        user32 = ctypes.windll.user32
        user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        return bool(user32.SetWindowPos(_hwnd(widget), ctypes.c_void_p(_HWND_TOPMOST if on_top else _HWND_NOTOPMOST),
                                        0, 0, 0, 0, _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE))
    except Exception:
        return False


def hide_from_capture(widget, hidden=True):
    """You see the window; Teams / Zoom / Meet screen shares and recordings don't.
    Windows 10 version 2004 or newer. Older builds fall back to a black box in the share."""
    if not IS_WIN:
        return False
    try:
        user32 = ctypes.windll.user32
        user32.SetWindowDisplayAffinity.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        if not hidden:
            return bool(user32.SetWindowDisplayAffinity(_hwnd(widget), _WDA_NONE))
        if user32.SetWindowDisplayAffinity(_hwnd(widget), _WDA_EXCLUDEFROMCAPTURE):
            return True
        return bool(user32.SetWindowDisplayAffinity(_hwnd(widget), _WDA_MONITOR))
    except Exception:
        return False
