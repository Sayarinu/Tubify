"""Exercise native library controls, dialogs and text-input shortcut handling."""

from pathlib import Path
import tempfile
import traceback

from PySide6.QtCore import QObject, QMetaObject, QPointF, QTimer, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage
from PySide6.QtTest import QTest

from tubify import app


def shown_item(window, name):
    """The visible scene item with this object name."""
    items = [window.contentItem()]
    while items:
        item = items.pop()
        if item.objectName() == name and item.isVisible():
            return item
        items.extend(item.childItems())
    raise AssertionError(name + " is not shown")


def main():
    original = app.load_window
    passed = []

    def load(*args, **kwargs):
        engine = original(*args, **kwargs)
        window = engine.rootObjects()[0]
        shell, player, view, browse, library = args[0], args[2], args[3], args[5], args[9]

        def verify():
            try:
                shell.navigate("Library")
                QTest.qWait(50)
                assert view.route == "library_playlists" and window.findChild(QObject, "libraryPane")
                library.select("Songs")
                assert all(item["kind"] == "song" for item in view.data["items"])
                # Library songs are numbered, and the numbers sort both ways.
                library.sort("Number descending")
                QTest.qWait(50)
                rows = window.findChild(QObject, "librarySongs")
                numbers = [node.property("number") for node in rows.property("contentItem").childItems() if node.property("number")]
                assert numbers and numbers == sorted(numbers, reverse=True) and numbers[0] == len(view.data["items"]), numbers
                library.sort("Recently added")
                library.history()
                assert view.route == "history"
                browse.open({"kind": "playlist", "id": "PLfixture", "title": "Fixture playlist"})
                QTest.qWait(50)
                assert window.findChild(QObject, "collectionPane") and view.data["editable"]
                assert QMetaObject.invokeMethod(window.findChild(QObject, "collectionOptions"), "clicked")
                QTest.qWait(50)
                check = window.findChild(QObject, "mediaMenu").findChild(QObject, "findDuplicates")
                items = view.data["items"]
                items.append({**items[0], "position": len(items)})
                assert check.property("visible") and QMetaObject.invokeMethod(check, "triggered")
                QMetaObject.invokeMethod(window.findChild(QObject, "mediaMenu"), "close")
                QTest.qWait(50)
                dialog = window.findChild(QObject, "playlistDuplicates")
                assert dialog.property("visible")
                assert dialog.findChild(QObject, "playlistDuplicateList").property("count") > 0
                items.pop()
                QMetaObject.invokeMethod(dialog, "close")
                # Column headers are the only sort control: every sort key has one, and # flips the direction.
                assert not window.findChild(QObject, "collectionSort") and not window.findChild(QObject, "collectionSortDirection")
                headers = {name: window.findChild(QObject, name) for name in ("sortDefault", "sortTitle", "sortArtist", "sortAlbum", "sortDuration")}
                assert all(header and header.property("visible") for header in headers.values()), headers
                assert {header.property("sortKey") for header in headers.values()} == {"number", "title", "artist", "album", "duration"}
                number_header = headers["sortDefault"]
                assert number_header.property("active")
                assert QMetaObject.invokeMethod(number_header, "clicked")
                QTest.qWait(50)
                positions = [item["position"] for item in view.data["items"]]
                assert view.sortKey == "number" and view.sortDescending and positions == sorted(positions, reverse=True)
                assert QMetaObject.invokeMethod(number_header, "clicked")
                QTest.qWait(50)
                assert not view.sortDescending and [item["position"] for item in view.data["items"]] == sorted(positions)
                assert QMetaObject.invokeMethod(headers["sortArtist"], "clicked")
                QTest.qWait(50)
                assert view.sortKey == "artist" and not view.sortDescending
                view.setSort("number", False)
                QTest.qWait(50)
                shell.requestAction("newPlaylist")
                QTest.qWait(50)
                field = window.findChild(QObject, "playlistNameField")
                editor = window.findChild(QObject, "playlistEditor")
                assert field and editor.property("visible")
                playing = player.playing
                field.setProperty("text", "Native")
                QTest.keyClick(window, Qt.Key.Key_Space)
                assert field.property("text") == "Native " and player.playing == playing
                QTest.keyClick(window, Qt.Key.Key_B)
                QTest.keyClick(window, Qt.Key.Key_Return)
                QTest.qWait(50)
                assert view.route == "playlist" and view.data["title"] == "Native b"
                assert view.data["items"] == []
                assert not editor.property("visible")
                browse.open({"kind": "playlist", "id": "PLfixture", "title": "Fixture playlist"})
                QTest.qWait(50)
                track = view.data["items"][0]
                count = len(player.entries)
                shell.showMenu(track, {"playlistId": "PLfixture-created", "index": 0})
                QTest.qWait(50)
                menu = window.findChild(QObject, "mediaMenu")
                item = next(node for node in menu.findChildren(QObject) if node.property("text") == "Add to Queue")
                assert QMetaObject.invokeMethod(item, "triggered")
                assert len(player.entries) == count + 1
                QMetaObject.invokeMethod(menu, "close")
                for expected in ("Block", "Allow"):
                    shell.showMenu(track, {})
                    QTest.qWait(50)
                    block = menu.findChild(QObject, "blockAutoplaySong")
                    assert block.property("visible") and block.property("text") == expected + " Song in Autoplay"
                    assert QMetaObject.invokeMethod(block, "triggered")
                    assert player.autoplayBlocked(track, False) == (expected == "Block")
                    QMetaObject.invokeMethod(menu, "close")
                    QTest.qWait(50)
                # Right-clicking the player bar or its song opens the playing song's menu.
                player.playTracks([track])
                QTest.qWait(50)
                for name in ("playerTitleText", "playerBar", "playbackSeek"):
                    target = shown_item(window, name)
                    QTest.mouseClick(window, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, target.mapToScene(QPointF(4, 4)).toPoint())
                    QTest.qWait(50)
                    assert menu.property("opened") and menu.property("context") == {"nowPlaying": True}, name
                    QMetaObject.invokeMethod(menu, "close")
                    QTest.qWait(50)
                # So does right-clicking the full-screen artwork.
                shell.setExpanded(True)
                QTest.qWait(300)
                artwork = shown_item(window, "immersiveArtwork")
                QTest.mouseClick(window, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, artwork.mapToScene(QPointF(artwork.width() / 2, artwork.height() / 2)).toPoint())
                QTest.qWait(50)
                assert menu.property("opened") and menu.property("context") == {"nowPlaying": True}
                QMetaObject.invokeMethod(menu, "close")
                shell.setExpanded(False)
                QTest.qWait(300)
                # A sidebar playlist's artwork plays it where it is; the row itself still opens it.
                route, queued = view.route, len(player.entries)
                artwork = shown_item(window, "sidebarPlaylistPlay")
                QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, artwork.mapToScene(QPointF(20, 20)).toPoint())
                QTest.qWait(100)
                assert view.route == route and player.playing and len(player.entries) != queued, (view.route, len(player.entries))
                # The playlist picker uses the same themed shell as other dialogs and focuses its search.
                library.choosePlaylist(track)
                QTest.qWait(50)
                chooser = window.findChild(QObject, "playlistChooser")
                assert chooser.property("opened") and chooser.property("background").property("radius") == 12
                assert window.findChild(QObject, "playlistChooserFind").property("activeFocus")
                # Each choice shows its playlist cover beside the title.
                cover_path = Path(tempfile.mkdtemp(prefix="youtube-music-chooser-")) / "cover.png"
                image = QImage(40, 40, QImage.Format.Format_RGB32)
                image.fill(QColor("#33aa66"))
                assert image.save(str(cover_path))
                library._choices = [{"id": "PLfixture", "title": "Fixture playlist", "owned": True, "thumbnail": cover_path.as_uri()}]
                library.changed.emit()
                QTest.qWait(30)

                def visual(item, name):
                    if item.objectName() == name:
                        return item
                    for child in item.childItems():
                        found = visual(child, name)
                        if found:
                            return found

                choice = visual(chooser.property("contentItem"), "playlistChoice-PLfixture")
                cover = visual(choice, "playlistChoiceCover")
                for _ in range(100):
                    if cover.property("ready"):
                        break
                    QTest.qWait(10)
                assert cover.property("ready") and visual(cover, "coverArtwork").property("source").toString() == cover_path.as_uri()
                QMetaObject.invokeMethod(chooser, "close")
                assert not engine.property("qmlWarnings")
                passed.append(True)
            except Exception:
                traceback.print_exc()
            finally:
                window.close()
                QGuiApplication.instance().exit(0 if passed else 1)

        QTimer.singleShot(200, verify)
        QTimer.singleShot(15000, window.close)
        return engine

    app.load_window = load
    with tempfile.TemporaryDirectory(prefix="youtube-music-library-") as folder:
        result = app.main(["--fixture", "--data-dir", folder])
    app.load_window = original
    assert result == 0 and passed
    print("Native library dialogs, queue menu and text-entry shortcuts passed.")


if __name__ == "__main__":
    main()
