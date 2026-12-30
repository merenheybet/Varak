"""Keeps the computer from falling asleep while pages are being read.

Only while it is plugged in, because reading a long book would empty the battery. The
screen may still turn off.
"""

import os
import subprocess
import sys


class Awake:
    """Has to be used from one thread, as Windows remembers this for each thread."""

    def __init__(self):
        self._helper: subprocess.Popen | None = None
        self.on = False

    def set(self, on: bool) -> None:
        if on == self.on:
            return
        self.on = on
        try:
            if sys.platform == "darwin":
                self._mac(on)
            elif sys.platform == "win32":
                self._windows(on)
        except OSError:
            pass  # Only a convenience, so reading goes on without it.

    def _mac(self, on: bool) -> None:
        if on:
            # -s only counts while plugged in. -w ends it together with this program.
            command = ["/usr/bin/caffeinate", "-s", "-w", str(os.getpid())]
            self._helper = subprocess.Popen(command)
        elif self._helper:
            self._helper.terminate()
            self._helper.wait()
            self._helper = None

    def _windows(self, on: bool) -> None:
        import ctypes

        class Power(ctypes.Structure):
            _fields_ = [("line", ctypes.c_byte), ("rest", ctypes.c_byte * 11)]

        power = Power()
        ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(power))
        lasting, system = 0x80000000, 0x00000001
        plugged = on and power.line == 1
        ctypes.windll.kernel32.SetThreadExecutionState(lasting | (system if plugged else 0))
