"""Let the overlay stay on top of the game without taking the keyboard away from it (Windows).

With WS_EX_NOACTIVATE the window still gets mouse clicks (portraits, buttons) but never becomes the
active window, so Tab, WASD and everything else keep going to the game. When you click into the
search box to type, the app takes the keyboard for that moment and hands it back to the game after
Enter or Esc.
"""
from __future__ import annotations

import sys

GWL_EXSTYLE = -20
WS_EX_NOACTIVATE = 0x08000000

_prev_hwnd = 0


def _user32():
    import ctypes
    return ctypes.windll.user32


def set_no_activate(hwnd: int, on: bool):
    if not sys.platform.startswith("win") or not hwnd:
        return
    u = _user32()
    style = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
    style = style | WS_EX_NOACTIVATE if on else style & ~WS_EX_NOACTIVATE
    u.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


def take_keyboard(hwnd: int):
    """Remember the window in front (the game), then let this window take the keyboard."""
    global _prev_hwnd
    if not sys.platform.startswith("win") or not hwnd:
        return
    u = _user32()
    fg = u.GetForegroundWindow()
    if fg and fg != hwnd:
        _prev_hwnd = fg
    set_no_activate(hwnd, False)
    u.SetForegroundWindow(hwnd)


def give_back(hwnd: int):
    """Stop taking the keyboard and return it to the window that had it (the game)."""
    global _prev_hwnd
    if not sys.platform.startswith("win") or not hwnd:
        return
    set_no_activate(hwnd, True)
    if _prev_hwnd:
        _user32().SetForegroundWindow(_prev_hwnd)
        _prev_hwnd = 0


def bring_to_top(hwnd: int):
    """Put the window above everything, the game included, without taking the keyboard."""
    if not sys.platform.startswith("win") or not hwnd:
        return
    HWND_TOPMOST = -1
    SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x1, 0x2, 0x10, 0x40
    import ctypes
    u = _user32()
    u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, ctypes.c_uint]
    u.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_SHOWWINDOW)
