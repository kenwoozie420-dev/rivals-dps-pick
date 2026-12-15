"""System-wide hotkey (Windows) to show/hide the app while the game has focus.

Uses the standard Windows RegisterHotKey API, the same mechanism Discord or
OBS use for their shortcuts. It does not touch the game process at all.
"""
from __future__ import annotations

import sys
from typing import Callable

from PySide6.QtCore import QAbstractNativeEventFilter

WM_HOTKEY = 0x0312
MOD_NOREPEAT = 0x4000
VK = {f"F{i}": 0x6F + i for i in range(1, 13)}  # F1=0x70 ... F12=0x7B
HOTKEY_ID = 0xB15


class GlobalHotkey(QAbstractNativeEventFilter):
    def __init__(self, app, hwnd: int, key: str, callback: Callable[[], None]):
        super().__init__()
        self.callback = callback
        self.hwnd = hwnd
        self.ok = False
        if not sys.platform.startswith("win"):
            return
        import ctypes
        self.user32 = ctypes.windll.user32
        self.ok = bool(self.user32.RegisterHotKey(hwnd, HOTKEY_ID, MOD_NOREPEAT, VK[key]))
        if self.ok:
            app.installNativeEventFilter(self)

    def nativeEventFilter(self, event_type, message):
        if event_type in (b"windows_generic_MSG", "windows_generic_MSG"):
            from ctypes import wintypes
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self.callback()
                return True, 0
        return False, 0

    def unregister(self):
        if self.ok:
            self.user32.UnregisterHotKey(self.hwnd, HOTKEY_ID)
            self.ok = False
