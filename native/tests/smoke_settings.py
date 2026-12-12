"""Exercise the single settings dialog with synthetic state and real keyboard input."""
import argparse
from pathlib import Path
import tempfile
import traceback

from PySide6.QtCore import QObject, QMetaObject, QPointF, QTimer, Qt
from PySide6.QtGui import QAccessible, QGuiApplication
from PySide6.QtTest import QTest

from tubify import app
from smoke_visual import visual_items


PAGES = {
    "appearanceSettingsDialog": "Appearance", "playbackSettings": "Playback", "listeningSettings": "Listening", "downloadsSettings": "Downloads",
    "lyricsSettingsDialog": "Lyrics", "desktopSettings": "Desktop",
    "discordSettingsDialog": "Discord Presence",
    "lastFmSettingsDialog": "Last.fm", "castSettingsDialog": "Mobile Sync",
    "updateSettings": "Updates", "troubleshootingSettings": "Troubleshooting", "aboutSettings": "About",
}
# Pages that show only controls and live status, with no explanatory notes.
PLAIN_PAGES = {"playbackSettings", "downloadsSettings", "lyricsSettingsDialog", "desktopSettings", "discordSettingsDialog", "lastFmSettingsDialog", "castSettingsDialog"}
STATUS_NOTES = {"speakerFillStatus", "lyricKeyStatus", "desktopStatus", "lastFmStatus", "downloadStorageLocal", "downloadStorageApp"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path)
    options = parser.parse_args()
    original, passed = app.load_window, []

    def load(*args, **kwargs):
        engine = original(*args, **kwargs)
        window, shell, player, theme = engine.rootObjects()[0], args[0], args[2], args[11]

        def find(name):
            result = window.findChild(QObject, name) or next((item for item in visual_items(window.contentItem()) if item.objectName() == name), None)
            assert result, name
            return result

        def shot(name):
            if options.output_dir:
                options.output_dir.mkdir(parents=True, exist_ok=True)
                assert window.grabWindow().save(str(options.output_dir / (name + ".png")))

        def click(item):
            item.forceActiveFocus()
            QTest.qWait(25)
            point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=point)
            QTest.qWait(25)

        def verify():
            try:
                theme.selectTheme("dracula")
                dialog, appearance = find("settingsDialog"), find("appearanceSettingsDialog")
                before = (player.playing, player.position, player.currentTrack)
                for scale, size in ((100, (1600, 900)), (100, (1280, 820)), (80, (920, 620)), (150, (920, 620))):
                    shell.setUiScale(scale)
                    window.resize(*size)
                    QTest.qWait(40)
                    click(find("settingsButton"))
                    assert dialog.property("opened") and window.property("modalOpen")
                    assert window.findChild(QObject, "appearanceMenu") is None
                    for name, title in PAGES.items():
                        page, nav = find(name), find("settingsNav-" + name)
                        click(nav)
                        assert nav.property("checked") and page.property("opened"), (name, scale, nav.property("checked"), page.property("opened"))
                        assert page.property("title") == nav.property("text") == title
                        page_items = list(visual_items(page))
                        if name in PLAIN_PAGES:
                            notes = [item.property("text") for item in page_items if item.metaObject().className().startswith("SettingsNote") and item.isVisible() and item.objectName() not in STATUS_NOTES]
                            assert not notes, (name, notes)
                        if name == "listeningSettings":
                            listening = shell.listeningState
                            click(find("privateListening"))
                            assert listening.privateMode and player.privateListening
                            click(find("privateListening"))
                            assert not listening.privateMode
                            click(find("collectStatistics"))
                            assert listening.collecting
                            if scale == 100 and size[0] == 1600:
                                click(find("smartDownloads"))
                                assert listening.smart
                                click(find("segmentedToggleOption-128"))
                                assert listening.budget == 128
                                QTest.qWait(300)
                                shot("smart-downloads")
                                click(find("smartDownloads"))
                                assert not listening.smart
                            listening.recaps.record({"videoId": "abcdefghijk", "title": "Morning", "artist": "Low"}, 180)
                            click(find("recapPrevious"))
                            assert "No plays" in find("recapTotal").property("text")
                            click(find("recapPrevious"))
                            assert "1 play  " in find("recapTotal").property("text")
                            click(find("collectStatistics"))
                            assert not listening.collecting
                            shot("listening-recap")
                            listening.clearStats()
                        if name == "updateSettings":
                            assert not any(item.objectName() == "licensesButton" for item in page_items)
                        if name == "aboutSettings":
                            assert any(item.objectName() == "licensesButton" and item.isVisible() for item in page_items)
                        if name == "downloadsSettings":
                            # The total space downloads use, then how much is local audio files and how much the app keeps.
                            total, local, kept = find("downloadStorageTotal"), find("downloadStorageLocal"), find("downloadStorageApp")
                            assert total.isVisible() and total.property("text").startswith("Total: ")
                            assert local.property("text").startswith("Local: ") and kept.property("text").startswith("App: ")
                            assert any(item.property("text") == "App" and item.isVisible() for item in page_items) and not any(item.property("text") == "Tubify" and item.isVisible() for item in page_items)
                            # The folder path can be typed.
                            folder = find("audioFilesFolder")
                            assert folder.metaObject().className().startswith("ThemedTextField") or folder.property("readOnly") is False, folder.metaObject().className()
                            typed = str(Path(tempfile.mkdtemp()) / "Typed")
                            folder.setProperty("text", typed)
                            QMetaObject.invokeMethod(folder, "editingFinished")
                            QTest.qWait(20)
                            assert args[6].filesFolder == typed, (args[6].filesFolder, typed)
                        if name == "lyricsSettingsDialog":
                            arrows = [item for item in page_items if item.objectName().startswith("lyricProviderUp-") or item.objectName().startswith("lyricProviderDown-")]
                            assert arrows and all(item.metaObject().className().startswith("IconButton") for item in arrows)
                            stamps, label, style = find("lyricTimestampsOption"), find("lyricStyleLabel"), find("lyricStyleOption")
                            stamps_rect, label_rect, style_rect = (item.mapRectToScene(item.boundingRect()) for item in (stamps, label, style))
                            assert stamps_rect.bottom() <= label_rect.top() and label_rect.bottom() <= style_rect.top()
                            assert abs(style_rect.width() - stamps_rect.width()) < 1 and abs(style_rect.left() - stamps_rect.left()) < 1
                        assert sum(find(key).property("opened") for key in PAGES) == 1
                        assert sum(find("settingsNav-" + key).property("checked") for key in PAGES) == 1
                        for item in (nav, page.property("contentItem")):
                            bounds = item.mapRectToScene(item.boundingRect())
                            assert bounds.left() >= -1 and bounds.right() <= size[0] + 1, (name, scale, bounds)
                            assert bounds.top() >= -1 and bounds.bottom() <= size[1] + 1, (name, scale, bounds)
                        assert (player.playing, player.position, player.currentTrack) == before
                        shot(f"{name}-{scale}-{size[0]}")
                    QTest.keyClick(window, Qt.Key.Key_Escape)
                    QTest.qWait(30)
                    assert not dialog.property("opened") and not window.property("modalOpen")
                    assert window.activeFocusItem() == find("settingsButton")

                # Any open dialog, menu or drawer blocks the shortcuts without being registered in Main.qml.
                for name in ("accountDialog", "colorPickerDialog", "shortcutHelpDialog", "accountMenu", "navigationDrawer"):
                    popup = find(name)
                    if name == "navigationDrawer":
                        # The drawer holds the navigation only while space is short.
                        shell.setUiScale(150)
                        window.resize(920, 620)
                        shell.setQueueOpen(True)
                        QTest.qWait(40)
                        assert window.property("compactNavigation")
                    QMetaObject.invokeMethod(popup, "open")
                    # The drawer reports opened once its slide finishes.
                    for _ in range(50):
                        if popup.property("opened"):
                            break
                        QTest.qWait(20)
                    assert popup.property("opened") and window.property("modalOpen") and not window.property("playbackShortcuts"), name
                    QMetaObject.invokeMethod(popup, "close")
                    QTest.qWait(400)
                    assert not window.property("modalOpen"), name
                shell.setQueueOpen(False)
                shell.setUiScale(100)

                # Content ordering and real keyboard interaction in the appearance page.
                shell.setUiScale(100)
                window.resize(1280, 820)
                QMetaObject.invokeMethod(appearance, "open")
                QTest.qWait(40)
                card = find("themeCard-classic-dark")
                card.forceActiveFocus()
                QTest.keyClick(window, Qt.Key.Key_Space)
                QTest.qWait(30)
                assert theme.activeThemeId == "classic-dark"
                theme.selectTheme("dracula")
                light = find("lightThemeGrid")
                control = find("reducedMotionControl")
                assert light.mapToScene(QPointF(0, light.height())).y() < control.mapToScene(QPointF(0, 0)).y()
                changes = []
                shell.appearanceChanged.connect(lambda: changes.append(True))
                control.forceActiveFocus()
                QTest.qWait(30)
                original_motion = shell.reducedMotion
                accessible = QAccessible.queryAccessibleInterface(control)
                assert accessible and accessible.state().checkable
                QTest.keyClick(window, Qt.Key.Key_Space)
                QTest.qWait(30)
                assert shell.reducedMotion != original_motion and len(changes) == 1
                assert accessible.state().checked == shell.reducedMotion
                indicator = control.property("indicator")
                assert indicator.property("radius") == indicator.height() / 2
                assert player.playing == before[0]
                shot("appearance-options")

                # Sensitive draft fields must be cleared on category changes and dialog close.
                QMetaObject.invokeMethod(find("lyricsSettingsDialog"), "open")
                find("lyricApiKey").setProperty("text", "synthetic-unsaved-key")
                QMetaObject.invokeMethod(find("lastFmSettingsDialog"), "open")
                assert find("lyricApiKey").property("text") == ""
                find("lastFmApiKey").setProperty("text", "synthetic-unsaved-key")
                find("lastFmSecret").setProperty("text", "synthetic-unsaved-secret")
                QMetaObject.invokeMethod(dialog, "close")
                QTest.qWait(30)
                assert find("lastFmApiKey").property("text") == find("lastFmSecret").property("text") == ""

                # Mobile Sync starts off and never opens network sockets in the fixture.
                cast = shell.castState
                QMetaObject.invokeMethod(find("castSettingsDialog"), "open")
                QTest.qWait(30)
                assert not cast.enabled and cast.status == "Off" and cast.dial is None and cast.lounge is None
                click(find("castEnabledOption"))
                assert cast.enabled and "fixture" in cast.status and cast.dial is None and cast.lounge is None
                assert find("castStatus").property("text") == cast.status
                click(find("castEnabledOption"))
                assert not cast.enabled and cast.status == "Off"

                # A pairing request asks first, and closing the prompt declines it.
                pairing = find("castPairingDialog")
                assert find("castForgetPairings") is not None
                cast._pairing_code = "synthetic-code"
                cast.pairingRequested.emit()
                QTest.qWait(30)
                assert pairing.property("opened")
                click(find("castPairingDecline"))
                QTest.qWait(30)
                assert not cast.pairingPending and not pairing.property("visible")

                # Tab navigation is contained in the modal, including both navigation and content.
                QMetaObject.invokeMethod(find("discordSettingsDialog"), "open")
                QTest.qWait(30)
                for _ in range(28):
                    QTest.keyClick(window, Qt.Key.Key_Tab)
                    QTest.qWait(10)
                    ancestor = window.activeFocusItem()
                    panel = dialog.property("contentItem")
                    while ancestor and ancestor != panel:
                        ancestor = ancestor.parentItem()
                    assert ancestor == panel, "Focus escaped Settings"
                QMetaObject.invokeMethod(dialog, "close")
                listening = shell.listeningState
                listening.recaps.record({"videoId": "abcdefghijk", "title": "Evening", "artist": "Low"}, 180)
                QMetaObject.invokeMethod(find("listeningSettings"), "open")
                QTest.qWait(50)
                click(find("playMix-discoveries"))
                assert player.currentTrack["title"] == "Evening" and not dialog.property("opened")
                assert not engine.property("qmlWarnings"), engine.property("qmlWarnings")
                passed.append(True)
            except Exception:
                traceback.print_exc()
            finally:
                window.close()
                QGuiApplication.instance().exit(0 if passed else 1)

        QTimer.singleShot(250, verify)
        return engine

    app.load_window = load
    try:
        with tempfile.TemporaryDirectory(prefix="tubify-settings-") as folder:
            result = app.main(["--fixture", "--data-dir", folder])
        assert result == 0 and passed
    finally:
        app.load_window = original
    print("Unified settings navigation, scaled pages, rounded controls, focus and draft clearing passed.")


if __name__ == "__main__":
    main()
