"""System-wide key (Windows) to show/hide the app while the game has focus.

We check the key's up/down state about 25 times a second with GetAsyncKeyState
(this also works for keys Windows won't let apps register, like F12).
That only reads whether the key is pressed: no keyboard hook, nothing injected,
and the game process is never touched.
"""
from __future__ import annotations

import sys
from typing import Callable

from PySide6.QtCore import QObject, QTimer

VK = {f"F{i}": 0x6F + i for i in range(1, 25)}  # F1=0x70 ... F12=0x7B
VK.update({"Insert": 0x2D, "Home": 0x24, "End": 0x23, "Page Up": 0x21, "Page Down": 0x22,
           "Pause": 0x13, "Scroll Lock": 0x91})
DEFAULT_KEY = "Insert"  # not used by Steam (F12 screenshot, Shift+Tab overlay) or Rivals defaults
CHOICES = ["Insert", "Home", "End", "Page Up", "Page Down", "Pause", "Scroll Lock", "F6", "F7", "F8", "F9",
           "F10", "F11"]
POLL_MS = 40


class GlobalHotkey(QObject):
    def __init__(self, key: str, callback: Callable[[], None], parent: QObject | None = None):
        super().__init__(parent)
        self.callback = callback
        self.key = key if key in VK else DEFAULT_KEY
        self.vk = VK[self.key]
        self.down = False
        self.ok = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll)
        if sys.platform.startswith("win"):
            import ctypes
            self._state = ctypes.windll.user32.GetAsyncKeyState
            self.ok = True
            self.timer.start(POLL_MS)

    def _poll(self):
        pressed = bool(self._state(self.vk) & 0x8000)
        if pressed and not self.down:
            self.callback()
        self.down = pressed

    def set_key(self, key: str):
        self.key = key
        self.vk = VK[key]
        self.down = True  # ignore the key until it's released once

    def press(self, pressed: bool):
        """Feed a key state by hand (used by tests and non-Windows builds)."""
        self._state = lambda _vk: 0x8000 if pressed else 0
        self._poll()

    def unregister(self):
        self.timer.stop()
        self.ok = False
