"""Exercise readable lyric timing, follow controls and input in a real QML scene."""

import argparse
from pathlib import Path
import tempfile
import time

from PySide6.QtCore import Property, QObject, QPoint, QPointF, QMetaObject, QUrl, Qt, Signal
from PySide6.QtGui import QAccessible, QColor, QImage, QGuiApplication, QInputDevice, QPointingDevice, QShortcut, QKeySequence, QWheelEvent
from PySide6.QtQml import QQmlProperty
from PySide6.QtQuick import QQuickView
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

from tubify.lyrics.lyric_view import LyricView
from tubify.theme import ThemeState


class Player(QObject):
    changed = Signal()
    positionChanged = Signal()
    seeked = Signal(float)
    currentTrack = {"videoId": "fixture0001"}
    position = 0.

    def seek(self, position):
        self.tick(position)
        self.seeked.emit(position)

    def tick(self, position):
        self.position = position
        self.positionChanged.emit()


class Shell(QObject):
    reducedMotion = Property(bool, lambda self: False, constant=True)
    # Icons on the pane's buttons size their rendering by the UI scale.
    uiScaleFactor = Property(float, lambda self: 1.0, constant=True)


class Account(QObject):
    sessionChanged = Signal()


def visual_items(item):
    yield item
    for child in item.childItems():
        yield from visual_items(child)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path)
    options = parser.parse_args()
    QQuickStyle.setStyle("Basic")
    app = QGuiApplication.instance() or QGuiApplication([])
    with tempfile.TemporaryDirectory(prefix="youtube-music-lyrics-") as folder:
        theme = ThemeState(Path(folder) / "settings.ini")
        player, account = Player(), Account()
        lyrics = LyricView(account, player, folder, fixture=True)
        lyrics.setActive(True)
        original = [{"text": f"Original line {index}: a quiet moment in the evening", "start": index * 5.25, "end": (index + 1) * 5.25} for index in range(40)]
        lyrics._data.update(lines=original, source="Original test fixture", cached=True)
        lyrics._accept()
        window = QQuickView()
        window.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
        window.resize(280, 640)
        window.setColor(QColor(theme.background))
        warnings = []
        window.engine().warnings.connect(lambda values: warnings.extend(value.toString() for value in values))
        context = window.rootContext()
        shell = Shell()
        context.setContextProperty("appState", shell)
        context.setContextProperty("themeState", theme)
        context.setContextProperty("lyricState", lyrics)
        context.setContextProperty("playerState", player)
        source = Path(__file__).parents[1] / "src/tubify/qml/player/LyricsPane.qml"
        window.setSource(QUrl.fromLocalFile(str(source)))
        assert window.status() == QQuickView.Status.Ready, warnings
        playback_shortcuts = []
        space_shortcut = QShortcut(QKeySequence("Space"), window)
        space_shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
        space_shortcut.activated.connect(lambda: playback_shortcuts.append(True))
        window.show()
        window.requestActivate()
        QTest.qWait(120)
        pane = window.rootObject()
        lines = pane.findChild(QObject, "lyricLines")
        timer = pane.findChild(QObject, "lyricResumeTimer")
        follow = pane.findChild(QObject, "followLyrics")
        bar = pane.findChild(QObject, "lyricScrollBar")
        assert pane.objectName() == "lyricsPane" and lines and timer and follow and bar
        assert timer.property("interval") == 6000

        def item(name):
            return next(node for node in visual_items(pane) if node.objectName() == name)

        def centered(index):
            # Moving to the next line glides, so give it time to arrive.
            deadline = time.monotonic() + 1
            while True:
                QTest.qWait(80)
                row = item(f"lyricLine-{index}")
                center = row.mapToItem(lines, QPointF(row.width() / 2, row.height() / 2))
                if abs(center.y() - lines.height() / 2) < 2 or time.monotonic() > deadline:
                    break
            assert abs(center.y() - lines.height() / 2) < 2, (index, center.y(), lines.height())

        def click(control):
            point = control.mapToScene(QPointF(control.width() / 2, control.height() / 2)).toPoint()
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=point)
            QTest.qWait(80)

        def wheel(*, touchpad=False):
            point = QPointF(120, 200)
            device = QPointingDevice("Fixture touchpad", 42, QInputDevice.DeviceType.TouchPad,
                                     QPointingDevice.PointerType.Finger, QInputDevice.Capability.Position | QInputDevice.Capability.Scroll,
                                     1, 0) if touchpad else QPointingDevice.primaryPointingDevice()
            phases = (Qt.ScrollPhase.ScrollBegin, Qt.ScrollPhase.ScrollUpdate, Qt.ScrollPhase.ScrollEnd) if touchpad else (Qt.ScrollPhase.NoScrollPhase,)
            for phase in phases:
                scrolling = phase in (Qt.ScrollPhase.ScrollUpdate, Qt.ScrollPhase.NoScrollPhase)
                event = QWheelEvent(point, point, QPoint(0, -80) if touchpad and scrolling else QPoint(),
                                    QPoint(0, -120) if scrolling else QPoint(), Qt.MouseButton.NoButton,
                                    Qt.KeyboardModifier.NoModifier, phase, False,
                                    Qt.MouseEventSource.MouseEventNotSynthesized, device)
                app.sendEvent(window, event)
                QTest.qWait(30)
            QTest.qWait(120)

        # The first and final lines center too; active text and unsynced text use the primary color.
        centered(0)
        assert QQmlProperty(item("lyricText-0"), "font.pixelSize").read() == 22
        assert item("lyricText-0").property("color").name().upper() == theme.foreground
        # Other lines are dimmed and sit slightly smaller than the current one.
        assert item("lyricText-1").property("color").name().upper() == theme.textTertiary
        assert item("lyricLine-0").property("scale") == 1 and item("lyricLine-1").property("scale") < 1
        # The pane is tinted from the artwork, with the surface as the fallback.
        background = pane.findChild(QObject, "lyricsBackground")
        assert background.property("color").name().upper() == theme.artTint == theme.surface
        assert follow.property("variant") == "secondary"
        # Lyrics fill the pane, with no source or timing details beneath them.
        assert lines.height() == pane.height()
        player.seek(original[-1]["start"])
        centered(39)
        player.seek(original[12]["start"])
        centered(12)
        # Sung lines dim like upcoming ones, playback glides to the next line, and a seek jumps.
        assert item("lyricText-11").property("color").name().upper() == theme.textTertiary
        glide = pane.findChild(QObject, "lyricGlide")
        player.tick(original[13]["start"])
        QTest.qWait(30)
        assert glide.property("running"), "The next line should glide into place"
        centered(13)
        player.seek(original[12]["start"])
        QTest.qWait(30)
        assert not glide.property("running")
        centered(12)
        window.resize(720, 560)
        centered(12)
        assert QQmlProperty(item("lyricText-12"), "font.pixelSize").read() == 30
        window.resize(280, 640)
        centered(12)

        if options.output_dir:
            options.output_dir.mkdir(parents=True, exist_ok=True)
            for theme_id in ("classic-dark", "classic-light", "youtube-music-purple"):
                theme.selectTheme(theme_id)
                window.setColor(QColor(theme.background))
                QTest.qWait(400)
                assert window.grabWindow().save(str(options.output_dir / f"{theme_id}-280.png"))
                # Artwork tints the pane; turning the tint off returns it to the surface.
                artwork = QImage(8, 8, QImage.Format.Format_RGB32)
                artwork.fill(QColor("#8E2D7A"))
                theme.setArtwork(artwork)
                QTest.qWait(400)
                assert background.property("color").name().upper() == theme.artTint != theme.surface
                assert item("lyricText-11").property("color").name().upper() == theme.textTertiaryOnTint
                assert window.grabWindow().save(str(options.output_dir / f"{theme_id}-tinted-280.png"))
                theme.setArtTintEnabled(False)
                QTest.qWait(400)
                assert background.property("color").name().upper() == theme.surface
                theme.setArtTintEnabled(True)
                theme.clearArtwork()
                QTest.qWait(400)
            theme.selectTheme("classic-dark")
            window.setColor(QColor(theme.background))

        # Scroll wheel and pixel-based trackpad events both scroll and pause following.
        for touchpad in (False, True):
            before = lines.property("contentY")
            wheel(touchpad=touchpad)
            assert not pane.property("following") and follow.isVisible()
            assert lines.property("contentY") != before, "Manual scrolling was swallowed"
            # Wheel scrolling can still be decelerating after the delivered event.
            # Compare playback updates only once the user's scroll has settled.
            deadline = time.monotonic() + 2
            while lines.property("moving") and time.monotonic() < deadline:
                QTest.qWait(10)
            assert not lines.property("moving"), "Manual scroll did not settle"
            held = lines.property("contentY")
            player.tick(original[20]["start"])
            QTest.qWait(80)
            assert abs(lines.property("contentY") - held) < 1, "Playback interrupted manual scrolling"
            click(follow)
            assert pane.property("following")
            centered(20)
            player.seek(original[12]["start"])
            centered(12)

        # Keyboard scrolling pauses; explicit seek restores following even inside the same line.
        lines.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_PageDown)
        QTest.qWait(80)
        assert not pane.property("following")
        player.seek(original[12]["start"] + 0.5)
        centered(12)
        assert pane.property("following")
        lines.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Tab)
        QTest.qWait(80)
        assert window.activeFocusItem().objectName().startswith("lyricLine-")
        assert not pane.property("following"), "Tab navigation should keep its focused line in view"
        player.seek(original[12]["start"])
        centered(12)
        row = item("lyricLine-12")
        accessible = QAccessible.queryAccessibleInterface(row)
        assert accessible.role() == QAccessible.Role.Button
        assert accessible.text(QAccessible.Text.Description) == "Seek to 1:03"
        pane.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        assert playback_shortcuts == [True], "Playback shortcut fixture did not activate"
        row.forceActiveFocus()
        player.tick(original[12]["start"] + 1)
        QTest.keyClick(window, Qt.Key.Key_Return)
        assert player.position == 63.0, player.position
        player.tick(original[12]["start"] + 1)
        QTest.keyClick(window, Qt.Key.Key_Space)
        assert player.position == 63.0
        assert playback_shortcuts == [True], "Lyric activation leaked to the playback shortcut"
        click(item("lyricLine-13"))
        assert player.position == 68.25, player.position
        centered(13)

        # Dragging the list and grabbing its scrollbar both pause following.
        start, end = QPoint(120, 250), QPoint(120, 100)
        QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(window, QPoint(120, 220), delay=30)
        QTest.mouseMove(window, end, delay=30)
        QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=end)
        QTest.qWait(150)
        assert not pane.property("following")
        click(follow)
        position = bar.property("visualPosition") + bar.property("visualSize") / 2
        thumb = bar.mapToScene(QPointF(bar.width() / 2, position * bar.height())).toPoint()
        QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=thumb)
        QTest.mouseMove(window, thumb + QPoint(0, 60), delay=30)
        QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=thumb + QPoint(0, 60))
        QTest.qWait(80)
        assert not pane.property("following")
        # Wait the actual six-second interval; no line change is required to resume and center.
        QTest.qWait(5500)
        assert not pane.property("following"), "Follow resumed before the six-second pause"
        deadline = time.monotonic() + 2
        while not pane.property("following") and time.monotonic() < deadline:
            QTest.qWait(20)
        assert pane.property("following"), "Follow did not resume after the scroll pause"
        centered(13)

        # Reopening centers the active line after manually scrolling away.
        lines.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Home)
        assert not pane.property("following")
        pane.setVisible(False)
        pane.setVisible(True)
        centered(13)
        assert pane.property("following")

        lyrics._data.update(timed=False, lines=[{"text": "Plain original lyrics at a comfortable size", "start": -1., "end": -1.}])
        lyrics._accept()
        QTest.qWait(100)
        plain = item("lyricLine-0")
        assert item("lyricText-0").property("color").name().upper() == theme.foreground
        assert QAccessible.queryAccessibleInterface(plain).role() == QAccessible.Role.StaticText
        assert not follow.isVisible()
        old_position = player.position
        click(plain)
        assert player.position == old_position
        lyrics._error = "Could not refresh while offline."
        lyrics.changed.emit()
        QTest.qWait(80)
        # A failed refresh keeps the lyrics already on screen.
        assert lines.isVisible()
        lyrics._data = {"available": False, "lines": []}
        lyrics.changed.emit()
        QTest.qWait(80)
        empty, retry = pane.findChild(QObject, "lyricEmptyState"), pane.findChild(QObject, "lyricRetry")
        skeleton = pane.findChild(QObject, "lyricSkeleton")
        assert not skeleton.isVisible()
        assert not lines.isVisible() and empty.isVisible() and retry.isVisible()
        assert abs(empty.y() + empty.height() / 2 - pane.height() / 2) < 1, "The message should sit in the middle of the panel"
        # A song with no lyrics is not a failure, so there is nothing to retry.
        lyrics._error = ""
        lyrics.changed.emit()
        QTest.qWait(80)
        assert empty.isVisible() and not retry.isVisible()
        assert abs(empty.y() + empty.height() / 2 - pane.height() / 2) < 1
        # A song whose lyrics are loading shows placeholder lines instead of an empty pane.
        lyrics._busy = True
        lyrics.changed.emit()
        QTest.qWait(80)
        assert skeleton.isVisible() and not empty.isVisible() and not lines.isVisible()
        if options.output_dir:
            assert window.grabWindow().save(str(options.output_dir / "loading-280.png"))
        lyrics._busy = False
        lyrics.changed.emit()
        assert not warnings, warnings
        window.close()
        lyrics.close()
    print("Lyric readability, accessible seeking and six-second manual follow controls passed.")


if __name__ == "__main__":
    main()
