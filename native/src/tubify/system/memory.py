"""Hand freed heap memory back to the system where the C library keeps it.

glibc returns freed memory only from the top of its heap, so the pages Qt Quick frees when pages,
panels and delegates are torn down stay counted against the app until malloc_trim releases them.
Other platforms and C libraries return memory on their own; there this does nothing.
"""

import ctypes
import sys

from PySide6.QtCore import QObject, QTimer

TRIM_INTERVAL_MS = 30_000


def _malloc_trim():
    if not sys.platform.startswith("linux"):
        return None
    try:
        trim = ctypes.CDLL(None).malloc_trim
    except (OSError, AttributeError):
        return None
    trim.argtypes, trim.restype = [ctypes.c_size_t], ctypes.c_int
    return trim


class MemoryTrim(QObject):
    def __init__(self, parent=None, interval_ms=TRIM_INTERVAL_MS):
        super().__init__(parent)
        self._trim = _malloc_trim()
        self.timer = QTimer(self)
        self.timer.setInterval(interval_ms)
        self.timer.timeout.connect(self.trim)
        if self._trim:
            self.timer.start()

    @property
    def available(self):
        return self._trim is not None

    def trim(self):
        if self._trim:
            self._trim(0)


def peak_memory_mib():
    """Peak resident memory of the player process, excluding its workers."""
    if sys.platform == "win32":
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD),
                        ("peak", ctypes.c_size_t), ("remaining", ctypes.c_size_t * 7)]

        counters = Counters(ctypes.sizeof(Counters))
        # The pseudo-handle -1 refers to this process.
        if not ctypes.windll.psapi.GetProcessMemoryInfo(wintypes.HANDLE(-1), ctypes.byref(counters), counters.size):
            return 0
        return counters.peak // (1024 * 1024)

    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak // (1024 * 1024 if sys.platform == "darwin" else 1024)
