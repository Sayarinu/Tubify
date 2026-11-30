"""The shared toast and refresh bar behave the same wherever a page uses them.

Each case runs in its own Qt GUI process, since other tests already made a non-GUI application here.
"""

import os
from pathlib import Path
import subprocess
import sys
import warnings

import pytest

COMPONENTS = Path(__file__).resolve().parents[1] / "src" / "tubify" / "qml" / "components"


def isolated(case):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software", "PYTHONPATH": str(COMPONENTS.parents[2])}
    result = subprocess.run([sys.executable, __file__, case], env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("case", ["toasts_queue_dedupe_and_skip_messages_shown_inline", "progress_toasts_stay_until_their_source_moves_on", "refresh_bar_sweeps_and_holds_still_under_reduced_motion"])
def test_feedback_component(case):
    isolated(case)


def make_builder():
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlPropertyMap

    app = QGuiApplication([])
    engine = QQmlEngine()
    with warnings.catch_warnings():
        # Plain property maps stand in for the app's theme and settings objects.
        warnings.simplefilter("ignore", DeprecationWarning)
        theme, state = QQmlPropertyMap(engine), QQmlPropertyMap(engine)
    for name in ("accent", "accentHover", "border", "foreground", "hover", "hoverOverlay", "onAccent", "pressedOverlay", "selected", "surface", "textSecondary", "textTertiary"):
        theme.insert(name, "#808080")
    state.insert("reducedMotion", False)
    state.insert("uiScaleFactor", 1.0)
    engine.rootContext().setContextProperty("themeState", theme)
    engine.rootContext().setContextProperty("appState", state)
    made = []

    def build(body):
        component = QQmlComponent(engine)
        component.setData(f'import QtQuick\nimport "{COMPONENTS.as_uri()}"\n{body}'.encode(), QUrl.fromLocalFile(str(COMPONENTS / "test.qml")))
        item = component.create()
        assert item is not None, component.errorString()
        made.append((component, item))
        return item

    build.state, build.app, build.engine = state, app, engine
    return build


def call(item, name, *args):
    from PySide6.QtCore import Q_ARG, QMetaObject

    QMetaObject.invokeMethod(item, name, *[Q_ARG("QVariant", value) for value in args])


def settle(app):
    for _ in range(3):
        app.processEvents()


def case_toasts_queue_dedupe_and_skip_messages_shown_inline(make):
    toast = make("Toast { property var log: []; function say(source, text) { post(source, text) } function sayWithRetry(text) { post('player', text, 'Retry', function() { log = log.concat(['retried']) }) } }")
    call(toast, "say", "actions", "Saved")
    call(toast, "say", "player", "Song failed")
    # The same words from another source straight after are not shown again.
    call(toast, "say", "library", "Song failed")
    settle(make.app)
    assert toast.property("text") == "Saved"
    call(toast, "dismiss")
    settle(make.app)
    assert toast.property("text") == "Song failed"
    call(toast, "dismiss")
    settle(make.app)
    # The repeat was dropped, so nothing is left.
    assert not toast.property("text") and not toast.property("visible")

    # A source keeps only its latest waiting message.
    call(toast, "say", "actions", "First")
    call(toast, "say", "downloads", "Old")
    call(toast, "say", "downloads", "New")
    settle(make.app)
    call(toast, "dismiss")
    settle(make.app)
    assert toast.property("text") == "New"
    call(toast, "dismiss")
    settle(make.app)

    # A message the page already shows inline is never toasted, and leaves if it turns up there.
    toast.setProperty("inlineMessages", ["Added to library"])
    call(toast, "say", "actions", "Added to library")
    settle(make.app)
    assert not toast.property("text")
    toast.setProperty("inlineMessages", [])
    call(toast, "say", "downloads", "Download finished")
    settle(make.app)
    assert toast.property("text") == "Download finished"
    toast.setProperty("inlineMessages", ["Download finished"])
    settle(make.app)
    assert not toast.property("text")

    # One action, which also dismisses the toast.
    call(toast, "sayWithRetry", "This song could not be played. Press Play to retry.")
    settle(make.app)
    assert toast.property("actionText") == "Retry"
    call(toast, "trigger")
    settle(make.app)
    assert toast.property("log").toVariant() == ["retried"] and not toast.property("text")


def case_progress_toasts_stay_until_their_source_moves_on(make):
    toast = make("Toast { duration: 10; function say(source, text) { post(source, text) } }")
    call(toast, "say", "queue", "Adding to queue…")
    settle(make.app)
    assert toast.property("text") == "Adding to queue…"
    call(toast, "say", "queue", "")
    settle(make.app)
    assert not toast.property("text")


def case_refresh_bar_sweeps_and_holds_still_under_reduced_motion(make):
    bar = make("Item { property alias running: refresh.running; property alias still: refresh.still; property bool shown: refresh.visible; RefreshBar { id: refresh; width: 400; height: 2 } }")
    from PySide6.QtCore import QObject

    sweep = bar.findChild(QObject, "refreshBarSweep")
    assert not bar.property("shown")
    bar.setProperty("running", True)
    assert bar.property("shown") and sweep.property("visible")
    make.state.insert("reducedMotion", True)
    settle(make.app)
    assert bar.property("still") and not sweep.property("visible")


if __name__ == "__main__":
    globals()["case_" + sys.argv[1]](make_builder())
