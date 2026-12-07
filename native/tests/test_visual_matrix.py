"""Runs in its own Qt GUI process, since other tests already made a non-GUI application here.
"""

import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
MID_CARD_OFFSET = 50

SCENE = """
import QtQuick
import QtQuick.Controls
import "cards"
Item {
    width: 800; height: 600
    Text { x: 10; y: 10; width: BROKEN ? 40 : implicitWidth; text: "A line that runs past a narrow box" }
    Text { x: 10; y: 40; text: "First label" }
    Text { x: BROKEN ? 20 : 300; y: 42; text: "Second label" }
    Flickable { x: 0; y: 100; width: 300; height: 100; contentWidth: BROKEN ? 600 : 300; contentHeight: 400 }
    ListView {
        objectName: "testShelf"; x: 0; y: 220; width: 390; height: 100; clip: true
        orientation: ListView.Horizontal; spacing: 15; model: 6
        delegate: MediaCard { width: 120; height: 100 }
    }
    Item {
        objectName: "playerBar"; x: 0; y: 500; width: 400; height: 90
        Button { x: BROKEN ? 380 : 300; width: 60; height: 40; text: "Play" }
    }
    Image { x: 500; y: 10; width: 50; height: 50; asynchronous: false; source: ART; sourceSize.width: BROKEN ? -1 : 100; sourceSize.height: BROKEN ? -1 : 100 }
}
"""


def run(broken, folder):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software", "PYTHONPATH": str(HERE.parent / "src")}
    result = subprocess.run([sys.executable, __file__, str(folder), "1" if broken else "0"], env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_checks_flag_each_kind_of_breakage_and_pass_a_clean_layout(tmp_path):
    assert run(False, tmp_path) == []
    problems = run(True, tmp_path)
    for kind in ("text overflows its box", "text overlaps", "horizontal scrolling", "card cut off at a shelf edge",
                 "player-bar control outside the bar", "artwork decoded too large"):
        assert any(problem.startswith(kind) for problem in problems), (kind, problems)


def main(folder, broken):
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QColor, QGuiApplication, QImage
    from PySide6.QtQuick import QQuickView
    from PySide6.QtTest import QTest

    sys.path.insert(0, str(HERE))
    import visual_matrix

    app = QGuiApplication([])
    (folder / "cards").mkdir(exist_ok=True)
    (folder / "cards" / "MediaCard.qml").write_text("import QtQuick\nRectangle { color: 'gray' }\n")
    art = QImage(1200, 1200, QImage.Format.Format_RGB32)
    art.fill(QColor("#d04060"))
    art.save(str(folder / "art.png"))
    scene = folder / "scene.qml"
    scene.write_text(SCENE.replace("BROKEN", "true" if broken else "false").replace("ART", json.dumps((folder / "art.png").as_uri())))
    view = QQuickView()
    view.setSource(QUrl.fromLocalFile(str(scene)))
    assert view.rootObject() is not None, [error.toString() for error in view.errors()]
    view.show()
    QTest.qWait(100)
    shelf = next(item for item in visual_matrix.items(view.contentItem()) if item.objectName() == "testShelf")
    shelf.setProperty("contentX", MID_CARD_OFFSET if broken else 0)
    QTest.qWait(100)
    print(json.dumps(visual_matrix.check_layout(view.engine(), view, 1.0)))
    view.close()
    del app


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2] == "1")
