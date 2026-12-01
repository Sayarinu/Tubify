"""The app tears its QML down before the engine goes, and gives freed heap back on Linux."""

import os
from pathlib import Path
import subprocess
import sys

SOURCE = Path(__file__).resolve().parents[1] / "src"
LEFTOVERS = """
from PySide6.QtQuick import QQuickItem
from PySide6.QtWidgets import QApplication
from tubify import app
result = app.main(["--fixture", "--smoke-test"])
print([child.metaObject().className() for child in QApplication.instance().children() if isinstance(child, QQuickItem)])
raise SystemExit(result)
"""


def test_no_qml_items_outlive_the_engine_at_exit():
    # Delegates still waiting for deletion when the application is destroyed crash the process on exit.
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software", "PYTHONPATH": str(SOURCE)}
    result = subprocess.run([sys.executable, "-c", LEFTOVERS], env=env, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip().splitlines()[-1] == "[]", result.stdout


def test_memory_trim_runs_only_where_the_c_library_has_it(monkeypatch):
    from PySide6.QtCore import QCoreApplication
    from tubify.system import memory

    QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setattr(memory.sys, "platform", "win32")
    trim = memory.MemoryTrim(interval_ms=1000)
    assert not trim.available and not trim.timer.isActive()
    trim.trim()
    monkeypatch.setattr(memory.sys, "platform", "linux")
    calls = []
    monkeypatch.setattr(memory, "_malloc_trim", lambda: calls.append)
    trim = memory.MemoryTrim(interval_ms=1000)
    assert trim.available and trim.timer.isActive() and trim.timer.interval() == 1000
    trim.trim()
    assert calls == [0]
