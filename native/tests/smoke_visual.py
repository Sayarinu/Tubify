"""Render every view, check accessible controls and stress virtualized lists."""

import argparse
import json
from pathlib import Path
import tempfile
import time
import traceback
import wave

from PySide6.QtCore import QObject, QMetaObject, QPoint, QPointF, QRectF, QTimer, Qt
from PySide6.QtGui import QAccessible, QColor, QGuiApplication, QImage
from PySide6.QtQml import QQmlProperty
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

from tubify import app
from tubify.theme import DEFAULT_COLORS


def immersive_offset(window):
    stage, content = window.findChild(QObject, "expandedPlayer"), window.findChild(QObject, "pageContent")
    return stage and stage.isVisible() and abs(stage.mapToScene(QPointF()).y() - content.mapToScene(QPointF()).y()) > 0.5


def visual_items(item):
    yield item
    for child in item.childItems():
        yield from visual_items(child)


def fully_visible(item):
    if not item.isVisible():
        return False
    # Pages run behind the floating player bar, which hides whatever it covers.
    root = item
    while root.parentItem():
        root = root.parentItem()
    bar = root.findChild(QObject, "playerBar")
    if bar and bar.isVisible() and not bar.isAncestorOf(item) and item.mapRectToScene(item.boundingRect()).intersects(bar.mapRectToScene(bar.boundingRect())):
        return False
    parent = item.parentItem()
    while parent:
        if parent.clip():
            position = item.mapToItem(parent, item.boundingRect().topLeft())
            if position.x() < 0 or position.y() < 0 or position.x() + item.width() > parent.width() or position.y() + item.height() > parent.height():
                return False
        parent = parent.parentItem()
    return True


def item_label(item):
    return item.metaObject().className().split("_QML")[0] + (":" + item.objectName() if item.objectName() else "")


def topmost(item, point):
    """The deepest visible item at a scene point. Later siblings and higher z draw on top, so they are tried first."""
    children = [child for child in item.childItems() if child.isVisible() and child.opacity() > 0]
    for _, _, child in sorted(((child.z(), index, child) for index, child in enumerate(children)), key=lambda entry: entry[:2], reverse=True):
        found = topmost(child, point)
        if found is not None:
            return found
        # Items without contents draw nothing themselves, so a point inside one is decided by what lies beneath.
        if child.contains(child.mapFromScene(point)) and child.flags() & QQuickItem.Flag.ItemHasContents:
            return child
    return None


def layout_snapshot(window, item):
    """Where the cover, the bar and the scrolling lists are, to tell which one moved during the probe."""
    bar = window.findChild(QObject, "playerBar")
    rect = lambda value: tuple(round(number, 1) for number in value.getRect())
    parent, lists = item.parentItem(), []
    while parent:
        if parent.property("contentY") is not None:
            lists.append((item_label(parent), parent.property("contentY"), parent.property("originY"), parent.property("contentHeight"), parent.property("height")))
        parent = parent.parentItem()
    return {"t": round(time.monotonic(), 3), "window": (window.width(), window.height()), "cover": rect(item.mapRectToScene(item.boundingRect())),
            "bar": rect(bar.mapRectToScene(bar.boundingRect())), "barVisible": bar.isVisible(), "lists": lists}


def cover_report(window, item, fraction, pixel, point, shell, view):
    """Everything needed to tell what drew over a cover that should have been visible."""
    chain, parent = [], item
    while parent:
        chain.append(item_label(parent))
        parent = parent.parentItem()
    above = topmost(window.contentItem(), point)
    stack, parent = [], above
    while parent:
        stack.append(item_label(parent))
        parent = parent.parentItem()
    return {"width": item.width(), "fraction": fraction, "pixel": pixel.name(), "page": shell.page, "route": view.route,
            "cover": " < ".join(chain[:8]), "topmost": " < ".join(stack[:10])}


def check_queue(window, shell, player, browse, downloads, output_dir, exercise):
    # The pane is built once a panel switch has faded the previous one out, and settles as it fades in.
    deadline = time.monotonic() + 2
    while not (window.findChild(QObject, "queuePane") and window.findChild(QObject, "panelBody").property("opacity") == 1) and time.monotonic() < deadline:
        QTest.qWait(10)
    pane = window.findChild(QObject, "queuePane")
    listing = window.findChild(QObject, "queueUpcomingList")
    now = window.findChild(QObject, "queueNowPlayingPanel")
    sidebar = window.findChild(QObject, "sidePanel")
    bar = window.findChild(QObject, "queueSidebarScrollbar")
    assert pane and listing and now and sidebar and sidebar.isVisible()
    # The now-playing row is pinned above the list as one compact row, under the count and Autoplay.
    assert listing.mapToScene(QPointF()).y() == now.mapToScene(QPointF()).y() + now.height()
    assert now.height() == 56 and not window.findChild(QObject, "queueCollapseButton")
    header = window.findChild(QObject, "queueHeaderBar")
    assert header.mapToScene(QPointF()).y() + header.height() == now.mapToScene(QPointF()).y()
    assert window.findChild(QObject, "queueSummary").property("text") == player.queueModel.summary
    assert not window.findChild(QObject, "queueHistoryList")
    assert not window.findChild(QObject, "pinnedQueueNextList")
    assert not any(entry["group"] == "Previously played" for entry in player.entries)
    upcoming = [entry for entry in player.entries if not entry["current"]]
    source = [entry for entry in upcoming if entry["group"] != "Next in queue"]
    assert listing.property("count") == len(upcoming) + 1 + int(not source) + int(len(upcoming) > len(source))
    assert bar.mapToScene(QPointF()).x() >= listing.mapToScene(QPointF()).x() + listing.width() - 1
    assert bar.mapToScene(QPointF()).x() + bar.width() <= sidebar.mapToScene(QPointF()).x() + sidebar.width()
    if not exercise:
        return

    # Panes are built only while their panel shows them.
    def shown(name):
        item = window.findChild(QObject, name)
        return bool(item) and item.isVisible()

    # The now-playing panel replaces the queue and shows the artwork at the full width of the panel.
    toggle = window.findChild(QObject, "nowPlayingViewToggle")
    QMetaObject.invokeMethod(toggle, "clicked")
    # The panel switch takes a moment to land.
    body = window.findChild(QObject, "panelBody")
    for _ in range(200):
        if not shown("queuePane") and body.property("opacity") == 1:
            break
        QTest.qWait(10)
    assert shell.nowPlayingOpen and not shown("queuePane")
    artwork = next(child for child in visual_items(window.contentItem()) if child.objectName() == "queueNowPlayingArtwork")
    assert artwork.isVisible() and artwork.height() == artwork.width() and artwork.width() >= sidebar.width() - 48
    if output_dir:
        assert window.grabWindow().save(str(output_dir / "now-playing-panel.png"))
    QMetaObject.invokeMethod(toggle, "clicked")
    QTest.qWait(40)
    shell.setQueueOpen(True)
    QTest.qWait(40)
    assert shown("queuePane")

    # The second tab lists earlier songs; choosing one plays it and returns nothing else to the queue.
    tab = next(child for child in visual_items(window.contentItem()) if child.objectName() == "dockTab-Recently played")
    QMetaObject.invokeMethod(tab, "clicked")
    QTest.qWait(40)
    assert shown("recentlyPlayedPane") and not shown("queuePane")
    replayed = dict(player.currentTrack)
    player.trackStarted.emit({**replayed, "videoId": "recent000001", "title": "Earlier fixture song"})
    player.trackStarted.emit(replayed)
    QTest.qWait(40)
    assert len(player.recentTracks) >= 1 and window.findChild(QObject, "recentlyPlayedList").property("count") == len(player.recentTracks)
    if output_dir:
        assert window.grabWindow().save(str(output_dir / "queue-recently-played.png"))
    QMetaObject.invokeMethod(next(child for child in visual_items(window.contentItem()) if child.objectName() == "dockTab-Queue"), "clicked")
    QTest.qWait(40)
    assert shown("queuePane") and not shown("recentlyPlayedPane")
    # The queue pane was rebuilt when its tab came back.
    pane = window.findChild(QObject, "queuePane")
    listing = window.findChild(QObject, "queueUpcomingList")
    now = window.findChild(QObject, "queueNowPlayingPanel")

    snapshot = player.queue.snapshot(player.position)
    fixture = dict(player.currentTrack)
    tracks = [{**fixture, "title": "Queue fixture " + str(i)} for i in range(7)]

    def item(name):
        return next(child for child in visual_items(window.contentItem()) if child.objectName() == name and child.isVisible())

    def item_visible(name):
        return any(child.objectName() == name and child.isVisible() for child in visual_items(window.contentItem()))

    def row(key):
        return item("queueSidebarSong-" + key)

    def settle():
        QTest.qWait(70)

    def save(name):
        if output_dir:
            output_dir.mkdir(parents=True, exist_ok=True)
            window.grabWindow().save(str(output_dir / (name + ".png")))

    def drag(key, target, handle=True, before_release=None):
        origin = item("queueSidebarDrag-" + key) if handle else row(key)
        point = origin.boundingRect().center() if handle else QPointF(20, origin.height() / 2)
        start = origin.mapToScene(point).toPoint()
        QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(window, start + QPointF(0, 12).toPoint(), delay=25)
        # A target can be one that only exists once the drag has begun.
        settle()
        target = target() if callable(target) else target
        QTest.mouseMove(window, target, delay=25)
        settle()
        preview = item("queueDragPreview")
        assert preview.isVisible() and pane.property("draggingKey") == key
        assert pane.property("dropKey") or pane.property("dropToManual")
        if before_release:
            before_release()
        QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=target)
        settle()
        assert not pane.property("draggingKey")

    player.clearManualQueue()
    player.playTracks(tracks, source_label="Fixture source")
    player.next()
    history_key = player.queue.history[0]["key"]
    player.enqueue([tracks[0], tracks[0]])
    settle()
    assert not any(child.objectName() == "queueSidebarSong-" + history_key for child in visual_items(pane))
    assert item("queueNextHeading").property("text") == "Next From Fixture source"
    assert item("queueSectionHeading").property("text") == "Next in queue"
    # The reorder handle only shows on a hovered or focused row, but stays usable at rest.
    assert item("queueSidebarDrag-" + player.queue.manual[0]["key"]).property("opacity") == 0
    save("queue-mixed")
    manual = [entry["key"] for entry in player.queue.manual]
    # Equal video IDs remain separate occurrences, with only the pinned row current.
    assert not row(manual[0]).property("currentSong")
    assert row(player.queue.current["key"]).property("currentSong")
    drag(manual[0], row(manual[1]).mapToScene(QPointF(20, 52)).toPoint())
    assert [entry["key"] for entry in player.queue.manual] == manual[::-1]
    source = [entry["key"] for entry in player.queue.remaining]
    drag(source[0], row(source[1]).mapToScene(QPointF(20, 52)).toPoint(), handle=False)
    assert [entry["key"] for entry in player.queue.remaining][:2] == source[1::-1]
    source_key = player.queue.remaining[0]["key"]
    drag(source_key, row(player.queue.manual[0]["key"]).mapToScene(QPointF(20, 2)).toPoint())
    assert player.queue.manual[0]["key"] == source_key
    player.clearManualQueue()
    settle()
    source_key = player.queue.remaining[0]["key"]
    # The empty section stays out of the way until a drag needs somewhere to land.
    assert not item_visible("queueSidebarAddToQueueDrop")
    assert not item_visible("queueSectionHeading")
    # The drop target reads as a queue row: no outline, and the row highlight turns to the selected colour when targeted.
    def check_drop_band(targeted):
        band = item("queueSidebarAddToQueueDrop")
        assert QQmlProperty(band, "border.width").read() == 0
        assert item("queueDropHighlight").property("selected") == targeted == pane.property("dropToManual")
        save("queue-drop-" + ("targeted" if targeted else "idle"))
    drag(source_key, lambda: (check_drop_band(False), item("queueSidebarAddToQueueDrop").mapToScene(item("queueSidebarAddToQueueDrop").boundingRect().center()).toPoint())[1], handle=False, before_release=lambda: check_drop_band(True))
    assert player.manualCount == 1 and player.queue.manual[-1]["key"] == source_key
    another = player.queue.remaining[0]["key"]
    row(another).forceActiveFocus()
    QTest.keyClick(window, Qt.Key.Key_Right, Qt.KeyboardModifier.AltModifier)
    settle()
    assert [entry["key"] for entry in player.queue.manual] == [source_key, another]
    assert row(another).hasActiveFocus()
    QTest.keyClick(window, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    settle()
    assert [entry["key"] for entry in player.queue.manual] == [another, source_key]
    assert row(another).hasActiveFocus()
    QTest.keyClick(window, Qt.Key.Key_Delete)
    settle()
    assert [entry["key"] for entry in player.queue.manual] == [source_key]
    # A pending addition shows inline at the top of the queue with Cancel, and is not also toasted.
    toast = window.findChild(QObject, "toast")
    browse.additions.jobs.append({"media": {"kind": "playlist", "id": "PLfixture"}})
    browse.additions.changed.emit()
    settle()
    status, cancel = item("queueAddingStatus"), item("queueAddingCancel")
    assert item("queueAddingText").property("text") == "Adding to queue…" and cancel.isEnabled()
    assert status.mapToScene(QPointF()).y() == now.mapToScene(QPointF()).y() + now.height()
    assert listing.mapToScene(QPointF()).y() == status.mapToScene(QPointF()).y() + status.height()
    assert toast.property("text") != "Adding to queue…"
    save("queue-adding")
    cancel.clicked.emit()
    settle()
    assert not browse.queueBusy and player.manualCount == 1 and not item_visible("queueAddingStatus")
    # Clear queue empties the queued songs and cancels additions still pending.
    browse.additions.jobs.append({"media": {"kind": "playlist", "id": "PLfixture"}})
    browse.additions.changed.emit()
    settle()
    item("queueClearButton").clicked.emit()
    settle()
    assert not browse.queueBusy and not player.manualCount
    # Queue text uses the whole row until hovering makes room for the row's actions.
    upcoming = player.queue.remaining[0]["key"]
    resting_row, resting_text = row(upcoming), item("queueRowMetadata-" + upcoming)
    window.contentItem().forceActiveFocus()
    QTest.mouseMove(window, QPoint(1, 1))
    settle()
    assert resting_text.x() + resting_text.width() == resting_row.width() == resting_row.parentItem().width()
    QTest.mouseMove(window, resting_row.mapToScene(QPointF(70, 20)).toPoint())
    settle()
    more = item("queueRowMore-" + (resting_row.property("media")["videoId"] or resting_row.property("media")["id"]))
    assert more.isVisible() and resting_text.x() + resting_text.width() <= more.x() - 32
    # The drag handle shows in its own slot: the row and its More button keep their places.
    handle = item("queueSidebarDrag-" + upcoming)
    assert handle.property("opacity") == 1 and resting_row.width() == resting_row.parentItem().width()
    assert more.mapToScene(QPointF(more.width(), 0)).x() <= handle.mapToScene(QPointF()).x()
    assert not handle.metaObject().className().startswith(("IconButton", "QQuickAbstractButton"))
    QTest.mouseMove(window, QPoint(1, 1))
    settle()
    # Completed/progress indicators stay present without hovering, including narrow docks.
    saved_download_states = dict(downloads._track_states)
    saved_width = shell.panelWidth
    shell.setPanelWidth(280)
    downloads._track_states = {fixture["videoId"]: "ready"}
    downloads._states_changed()
    settle()
    download = item("queueRowDownload-" + player.queue.current["key"])
    assert download.isVisible() and download.property("status") == "ready"
    # A downloaded song's check is disabled but keeps the theme accent, like downloaded albums and playlists.
    symbol = next(child for child in visual_items(download) if child.metaObject().className().startswith("Symbol"))
    assert not download.property("enabled") and symbol.property("color").name() == download.property("iconColor").name()
    metadata = item("queueRowMetadata-" + player.queue.current["key"])
    assert metadata.width() >= 100
    # Rows hold two lines, so a song with an album cannot overlap the row below it.
    assert metadata.height() <= row(player.queue.current["key"]).height()
    assert metadata.x() + metadata.width() <= download.x()
    # The pinned row's trailing controls share one column with the rows below.
    below = item("queueRowDownload-" + player.queue.remaining[0]["key"])
    assert abs(download.mapToScene(QPointF()).x() - below.mapToScene(QPointF()).x()) < 0.5
    save("queue-narrow-downloaded")
    downloads._track_states = {fixture["videoId"]: "downloading"}
    downloads._states_changed()
    settle()
    assert download.isVisible() and download.property("status") == "downloading"
    downloads._track_states = saved_download_states
    downloads._states_changed()
    shell.setPanelWidth(saved_width)
    settle()
    save("queue-source-only")

    player.playTracks([])
    settle()
    assert listing.property("count") == 2
    assert now.isVisible() and not item_visible("queueSidebarAddToQueueDrop")
    save("queue-empty")
    player.playTracks([fixture], source_label="Fixture source")
    player.enqueue([fixture] * 10000)
    settle()
    assert listing.property("count") == 10003
    # Qt estimates total height while only visible delegates exist.
    assert listing.property("contentHeight") > 56 * 9000, listing.property("contentHeight")
    fixed_y = now.mapToScene(QPointF()).y()
    listing.positionViewAtEnd()
    settle()
    assert now.mapToScene(QPointF()).y() == fixed_y and now.isVisible()
    count = sum(child.metaObject().className().startswith("SongRow_") for child in visual_items(pane))
    assert 0 < count < 50, count
    save("queue-long-manual-end")
    listing.positionViewAtBeginning()
    settle()
    save("queue-long-manual-top")
    first = player.queue.manual[0]["key"]
    row(first).forceActiveFocus()
    start = item("queueSidebarDrag-" + first).mapToScene(QPointF(14, 22)).toPoint()
    edge = listing.mapToScene(QPointF(listing.width() - 14, listing.height() - 12)).toPoint()
    before = listing.property("contentY")
    QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(window, start + QPointF(0, 12).toPoint(), delay=25)
    QTest.mouseMove(window, edge, delay=25)
    QTest.qWait(250)
    assert pane.property("draggingKey") == first
    assert listing.property("contentY") > before
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=edge)
    settle()
    assert player.queue.manual[0]["key"] != first and player.manualCount == 10000
    player.clearManualQueue()
    player._position = player.queue.restore(snapshot)
    player.changed.emit()
    settle()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--native-gpu", action="store_true")
    parser.add_argument("--soak-seconds", type=int, default=0)
    parser.add_argument("--matrix", choices=("ci", "full"), help="check every screen's layout across window sizes, densities, scales and panels instead of the interaction checks")
    parser.add_argument("--density", type=float, help=argparse.SUPPRESS)
    parser.add_argument("--theme", help="with --matrix: a built-in theme id, or 'extreme' for an extreme custom theme")
    args = parser.parse_args()
    if args.matrix:
        import visual_matrix
        if args.density:
            raise SystemExit(visual_matrix.run_one_density(args.matrix, args.density, args.output_dir, args.theme))
        raise SystemExit(visual_matrix.run_all_densities(args.matrix, args.output_dir, args.theme))
    original = app.load_window
    passed, results = [], []
    if args.native_gpu:
        from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
        QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.OpenGL)
        engine_type = app.QQmlApplicationEngine
        class Engine(engine_type):
            def __init__(self):
                super().__init__()
                self.setInitialProperties({"flags": Qt.WindowType.Window | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.WindowStaysOnBottomHint})
        app.QQmlApplicationEngine = Engine
    with tempfile.TemporaryDirectory(prefix="youtube-music-visual-") as folder:
        root = Path(folder)
        art = QImage(160, 160, QImage.Format.Format_RGB32)
        art.fill(QColor("#d04060"))
        for x in range(80, 160):
            for y in range(160):
                art.setPixelColor(x, y, QColor("#4060d0"))
        art.save(str(root / "art.png"))
        if args.soak_seconds:
            from tubify.playback.media import MediaFiles
            media = MediaFiles(root / "media")
            audio = media.root / "fixture.wav"
            with wave.open(str(audio), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(16000)
                handle.writeframes(b"\0\0" * 16000 * 60)
            media.publish("fixture0001", audio)
            media.close()

        def load(*values, **kwargs):
            engine = original(*values, **kwargs)
            window = engine.rootObjects()[0]
            shell, account, player, view, browse, downloads, search, library, theme_state = values[0], values[1], values[2], values[3], values[5], values[6], values[7], values[9], values[11]
            uri = (root / "art.png").as_uri()
            for section in shell._fixture["shelves"]:
                for track in section["items"]:
                    track.update(thumbnail=uri, videoId="fixture0001", duration=60)
            for entry in player.queue.entries:
                entry["track"].update(thumbnail=uri, videoId="fixture0001", duration=60)
            account._profile["avatar"] = uri
            account.changed.emit()
            if args.soak_seconds:
                from tubify.playback.audio import Audio
                from tubify.jobs import Worker
                player._fixture = False
                player.worker = Worker(player, idle_ms=15000)
                player.worker.succeeded.connect(player._resolved)
                player.worker.failed.connect(player._failed)
                player.audio_factory = lambda **options: Audio(output="null", **options)
                player.save_timer.start()
                player.playTracks([entry["track"] for entry in player.queue.entries])
                player.setRepeat("all")
            player.queue.source_label = "Evening sessions"
            player.enqueue([dict(entry["track"]) for entry in player.queue.entries[1:3]])
            player.changed.emit()
            scenarios = [
                ("home", lambda: shell.navigate("Home")),
                ("homeMood", lambda: (shell.navigate("Home"), browse.filterHome({"title": "Chill", "params": "fixture-chill"}))),
                ("search", lambda: shell.search("fixture music")),
                ("library", lambda: shell.navigate("Library")),
                ("artists", lambda: library.select("Artists")),
                ("queueSidebar", lambda: (shell.navigate("Home"), shell.toggleQueue())),
                ("album", lambda: browse.open({"kind": "album", "id": "MPREfixture", "title": "Fixture album"})),
                ("playlist", lambda: browse.open({"kind": "playlist", "id": "PLfixture", "title": "Fixture playlist"})),
                ("artist", lambda: (browse.open({"kind": "artist", "id": "UCfixture", "title": "Fixture artist"}), view.patch({"hero": uri}))),
                ("queue", lambda: (shell.setLyricsOpen(False), shell.setQueueOpen(True), shell.setExpanded(True))),
                ("lyrics", lambda: (shell.setQueueOpen(False), shell.setLyricsOpen(True), shell.setExpanded(True))),
                ("downloads", lambda: shell.navigate("Downloads")),
                ("localMusic", lambda: (shell.localState._load_fixture(), shell.localState.setFilter("Songs"), shell.navigate("Local Music"))),
                ("localAlbums", lambda: shell.localState.setFilter("Albums")),
                ("localFolders", lambda: shell.localState.setFilter("Folders")),
                ("localArtist", lambda: shell.localState.openArtistNamed(shell.localState.songsModel.data(shell.localState.songsModel.index(0), shell.localState.songsModel.ROW)["artist"])),
                # Last: it empties the fixture's Local Music to show the first-run state.
                ("localEmpty", lambda: (shell.localState._apply({"full": True, "revision": 2, "folders": [], "songs": [], "removed": []}), shell.navigate("Local Music"))),
            ]
            state = {"index": 0, "done": False, "started": time.monotonic(), "audio_position": 0., "rounded_artwork": 0, "queue_drag_checked": False}

            def finish(success):
                if state["done"]:
                    return
                state["done"] = True
                if success:
                    passed.append(True)
                if args.output_dir:
                    args.output_dir.mkdir(parents=True, exist_ok=True)
                    (args.output_dir / "report.json").write_text(json.dumps({"views": results, "passed": bool(passed), "soak_seconds": round(time.monotonic() - state["started"], 1), "renderer": str(window.rendererInterface().graphicsApi()), "rounded_artwork_checks": state["rounded_artwork"]}))
                window.close()
                QGuiApplication.instance().exit(0 if success else 1)

            def check():
                # Snapshot a completed scene; slow CI hosts can still be incubating delegates after 80 ms.
                incubation = engine.incubationController()
                deadline = time.monotonic() + 2
                while incubation and incubation.incubatingObjectCount() and time.monotonic() < deadline:
                    incubation.incubateFor(5)
                    QTest.qWait(10)
                assert not incubation or not incubation.incubatingObjectCount(), "View did not finish creating its visible delegates"
                assert not engine.property("qmlWarnings"), engine.property("qmlWarnings")
                player_bar = window.findChild(QObject, "playerBar")
                content = window.findChild(QObject, "pageContent")
                # The bar floats with a 12 px margin in every view, the full-screen player included.
                margin = 12
                assert player_bar.x() == margin and player_bar.width() == window.width() - 2 * margin
                assert player_bar.height() == 92 and player_bar.y() + 92 + margin == window.height()
                seek = window.findChild(QObject, "playbackSeek")
                elapsed = window.findChild(QObject, "playbackElapsed")
                duration = window.findChild(QObject, "playbackDuration")
                transport = window.findChild(QObject, "playerTransport")
                assert not window.findChild(QObject, "playerLike") and not window.findChild(QObject, "playerDislike")
                assert elapsed and duration and seek and transport
                assert abs(elapsed.x() - seek.x() - seek.property("leftPadding")) < 0.1
                assert abs(duration.x() + duration.width() - seek.x() - seek.width() + seek.property("rightPadding")) < 0.1
                assert transport.y() + transport.height() <= seek.y()
                # Pages run behind the floating bar, so its margins show the page rather than a strip of background.
                assert content.y() + content.height() == window.height()
                # Explore is part of Home, so the sidebar has no entry for it.
                assert not next((item for item in visual_items(window.contentItem()) if item.objectName() == "navigationButton-Explore"), None)
                for label in ("Home", "Library", "Downloads", "Local Music"):
                    button = next(item for item in visual_items(window.contentItem()) if item.objectName() == "navigationButton-" + label)
                    background = button.findChild(QObject, "navigationBackground-" + label)
                    marker = button.findChild(QObject, "navigationMarker-" + label)
                    assert button and background and marker
                    assert background.mapToScene(QPointF()) == button.mapToScene(QPointF())
                    assert (background.width(), background.height()) == (button.width(), button.height())
                    assert marker.isVisible() == (not shell.expanded and shell.page == label)
                    if not button.isVisible():
                        assert shell.expanded
                        continue
                    assert marker.x() >= 0 and marker.x() + marker.width() <= background.width()
                    assert marker.y() + marker.height() / 2 == background.height() / 2
                    if button.property("selected"):
                        assert background.property("selected")
                        colour = lambda: background.property("color").name(QColor.NameFormat.HexArgb).upper()
                        # The highlight eases between states; a loaded host can run the animation late.
                        deadline = time.monotonic() + 2
                        while colour() != theme_state.selectedOverlay and time.monotonic() < deadline:
                            QTest.qWait(20)
                        assert colour() == theme_state.selectedOverlay
                rail = window.findChild(QObject, "navigationRail")
                if rail.isVisible():
                    # The sidebar sits a step dimmer than the page.
                    assert rail.property("color").name().upper() == theme_state.surfaceSunken != theme_state.background
                    # Sidebar controls share the navigation inset and stay clear of the border.
                    left = rail.mapToScene(QPointF()).x()
                    for name in ("newPlaylistButton", "sidebarPlaylists", "navigationDivider"):
                        control = window.findChild(QObject, name)
                        assert control.mapToScene(QPointF()).x() - left == 8 and control.width() == rail.width() - 16, name
                image = window.grabWindow()
                assert not image.isNull()
                scale = image.width() / window.width()
                bar_item = window.findChild(QObject, "playerBar")
                print("DIAG check", shell.page, view.route, window.geometry().getRect(), image.width(), image.height(), bar_item.mapRectToScene(bar_item.boundingRect()).getRect(), flush=True)
                for item in visual_items(window.contentItem()):
                    if item.property("mediaKey") is not None and item.property("ready") and item.width() > 80 and fully_visible(item):
                        # Probe beyond 100 px as well as the center: SVG percentage masks can clip larger covers.
                        for fraction in (.2, .5, .8):
                            point = item.mapToScene(item.boundingRect().topLeft())
                            before = layout_snapshot(window, item)
                            px, py = round((point.x() + item.width() * fraction) * scale), round((point.y() + item.height() / 2) * scale)
                            if 0 <= px < image.width() and 0 <= py < image.height():
                                pixel = image.pixelColor(px, py)
                                # Image.Ready can precede the first GPU mask/effect frame.
                                deadline = time.monotonic() + 2
                                while pixel.red() + pixel.blue() <= 240 and time.monotonic() < deadline:
                                    QTest.qWait(30)
                                    image = window.grabWindow()
                                    pixel = image.pixelColor(px, py)
                                assert pixel.red() + pixel.blue() > 240, {**cover_report(window, item, fraction, pixel, QPointF(px / scale, py / scale), shell, view), "before": before, "after": layout_snapshot(window, item), "probe": (px / scale, py / scale)}
                    if args.native_gpu and item.property("mediaKey") is not None and item.property("ready") and item.width() > 80 and abs(item.property("radius") - item.width() / 2) < 1 and fully_visible(item):
                        position = item.mapToScene(item.boundingRect().topLeft())
                        x, y = round(position.x() * scale), round(position.y() * scale)
                        center = item.mapToScene(item.boundingRect().center())
                        cx, cy = round(center.x() * scale), round(center.y() * scale)
                        if 0 <= x < image.width() and 0 <= y < image.height() and 0 <= cx < image.width() and 0 <= cy < image.height():
                            corner, middle = image.pixelColor(x + 1, y + 1), image.pixelColor(cx, cy)
                            assert max(corner.red(), corner.blue()) < 160, (str(window.rendererInterface().graphicsApi()), corner.name(), x, y, item.width(), item.property("radius"))
                            assert middle.red() + middle.blue() > 240
                            state["rounded_artwork"] += 1
                    tip = item.property("tip")
                    if not tip or not item.isVisible() or not item.isEnabled():
                        continue
                    position = item.mapToScene(item.boundingRect().center())
                    x, y = round(position.x() * scale), round(position.y() * scale)
                    if not (14 * scale < x < image.width() - 14 * scale and 14 * scale < y < image.height() - 14 * scale):
                        continue
                    interface = QAccessible.queryAccessibleInterface(item)
                    assert interface and interface.text(QAccessible.Text.Name) == tip
                    # A rendered icon must survive layout and state changes in software too.
                    pixels = sum(max(image.pixelColor(px, py).red(), image.pixelColor(px, py).green(), image.pixelColor(px, py).blue()) > 80 for px in range(x - 10, x + 10) for py in range(y - 10, y + 10))
                    parent, transport = item.parentItem(), False
                    while parent:
                        transport = transport or parent.objectName() == "playerBar"
                        parent = parent.parentItem()
                    if transport:
                        if pixels <= 4:
                            # A source change may fall between grabWindow's frame and the property snapshot.
                            QTest.qWait(35)
                            image = window.grabWindow()
                            pixels = sum(max(image.pixelColor(px, py).red(), image.pixelColor(px, py).green(), image.pixelColor(px, py).blue()) > 80 for px in range(x - 10, x + 10) for py in range(y - 10, y + 10))
                        if pixels <= 4 and args.output_dir:
                            image.save(str(args.output_dir / "failed-control.png"))
                        assert pixels > 4, tip
                return image

            def initial():
                try:
                    if args.native_gpu and QGuiApplication.platformName() != "offscreen":
                        assert not window.isActive(), "The verification window must not take focus"
                    rail = window.findChild(QObject, "navigationRail")
                    profile = window.findChild(QObject, "profileButton")
                    account_dialog = window.findChild(QObject, "accountDialog")
                    account_menu = window.findChild(QObject, "accountMenu")
                    assert profile and account_dialog and account_menu
                    profile.clicked.emit()
                    QTest.qWait(30)
                    assert account_dialog.property("opened")
                    account_dialog.close()
                    account._connected = True
                    account.connectedChanged.emit()
                    profile.clicked.emit()
                    QTest.qWait(30)
                    assert account_menu.property("opened")
                    account_menu.close()
                    account._connected = False
                    account.connectedChanged.emit()
                    theme_dialog = window.findChild(QObject, "appearanceSettingsDialog")
                    assert theme_dialog
                    QMetaObject.invokeMethod(theme_dialog, "open")
                    QTest.qWait(60)
                    assert theme_dialog.property("opened")
                    if args.output_dir:
                        args.output_dir.mkdir(parents=True, exist_ok=True)
                        window.grabWindow().save(str(args.output_dir / "appearance-themes.png"))
                    dark_grid = window.findChild(QObject, "darkThemeGrid")
                    light_grid = window.findChild(QObject, "lightThemeGrid")
                    color_grid = window.findChild(QObject, "colorRoles")
                    add_theme = window.findChild(QObject, "addThemeButton")
                    rename_button = window.findChild(QObject, "themeRenameButton")
                    delete_button = window.findChild(QObject, "themeDeleteButton")
                    export_button = window.findChild(QObject, "themeExportButton")
                    assert dark_grid and light_grid and color_grid and add_theme
                    assert not window.findChild(QObject, "homeBackdrop")  # Home shares the plain page background.
                    assert rename_button and delete_button and export_button
                    assert dark_grid.property("count") == 10
                    assert light_grid.property("count") == 4
                    assert color_grid.property("count") == len(DEFAULT_COLORS)
                    assert not rename_button.property("enabled")
                    assert not delete_button.property("enabled")
                    assert not export_button.property("enabled")
                    rename_hover = rename_button.findChild(QObject, "disabledActionHover")
                    assert rename_hover and "custom theme" in rename_button.property("disabledReason")
                    hover_point = rename_button.mapToScene(QPointF(rename_button.width() / 2, rename_button.height() / 2)).toPoint()
                    QTest.mouseMove(window, hover_point, delay=500)
                    QTest.qWait(500)
                    assert rename_hover.property("hovered")
                    for theme in theme_state.themes:
                        theme_state.selectTheme(theme["id"])
                        QTest.qWait(15)
                        assert window.property("color").name().upper() == theme["colors"]["background"]
                        sliders = [item for item in visual_items(window.contentItem()) if item.property("trackColor") is not None]
                        assert len(sliders) >= 2  # Seek and volume share the derived track token.
                        assert all(item.property("trackColor").name().upper() == theme_state.progressTrack for item in sliders)
                    theme_state.selectTheme("classic-dark")
                    for width, height in ((1280, 820), (920, 620)):
                        window.resize(width, height)
                        QTest.qWait(30)
                        assert theme_dialog.property("width") <= width - 48
                        assert theme_dialog.property("height") <= height - 48
                        if args.output_dir and width == 920:
                            window.grabWindow().save(str(args.output_dir / "appearance-themes-920x620.png"))
                    assert theme_state.createCustomTheme("Smoke Custom")
                    QTest.qWait(30)
                    assert rename_button.property("enabled")
                    assert delete_button.property("enabled")
                    assert export_button.property("enabled")
                    theme_dialog.setProperty("editingColors", True)
                    QTest.qWait(30)
                    assert color_grid.property("count") == len(DEFAULT_COLORS)
                    for width, height in ((1280, 820), (920, 620), (1280, 820)):
                        window.resize(width, height)
                        QTest.qWait(30)
                        assert theme_dialog.property("width") <= width - 48
                        assert theme_dialog.property("height") <= height - 48
                    theme_state.deleteCustomTheme(theme_state.activeThemeId)
                    theme_dialog.setProperty("editingColors", False)
                    QMetaObject.invokeMethod(theme_dialog, "close")
                    QTest.qWait(30)
                    for width in (1280, 920, 1280):
                        window.resize(width, 820)
                        QTest.qWait(30)
                        # The sidebar collapses to an icon rail once the page would fall in the compact breakpoint (under 760).
                        compact = width - shell.sidebarWidth < 760
                        assert rail.width() == (72 if compact else shell.sidebarWidth) and rail.property("wide") != compact
                    assert window.findChild(QObject, "sidebarToggleButton") is None
                    resize_handle = window.findChild(QObject, "sidebarResizeHandle")
                    assert resize_handle and resize_handle.isVisible()
                    # The hover line covers the sidebar's 1 px border instead of the middle of the grab area.
                    line = resize_handle.findChild(QObject, "sidebarResizeLine")
                    line_box = line.mapRectToScene(line.boundingRect())
                    rail_box = rail.mapRectToScene(rail.boundingRect())
                    assert abs(line_box.right() - rail_box.right()) < 0.5 and line_box.left() <= rail_box.right() - 1, (line_box, rail_box)
                    start = resize_handle.mapToScene(QPointF(resize_handle.width() / 2, 400)).toPoint()
                    initial_sidebar_width = rail.width()
                    QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=start)
                    for delta in (6, 12, 18, 24, 30, 36):
                        point = start + QPointF(delta, 0).toPoint()
                        QTest.mouseMove(window, point, delay=35)
                        QTest.qWait(15)
                        assert abs(rail.width() - initial_sidebar_width - delta) <= 1
                    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=point)
                    QTest.qWait(40)
                    assert rail.width() == shell.sidebarWidth and shell.sidebarWidth >= 276
                    shell.toggleQueue()
                    QTest.qWait(60)
                    queue = window.findChild(QObject, "sidePanel")
                    queue_handle = window.findChild(QObject, "panelResizeHandle")
                    assert queue and queue.isVisible() and queue_handle
                    line = queue_handle.findChild(QObject, "panelResizeLine")
                    line_box = line.mapRectToScene(line.boundingRect())
                    queue_box = queue.mapRectToScene(queue.boundingRect())
                    assert abs(line_box.left() - queue_box.left()) < 0.5, (line_box, queue_box)
                    start = queue_handle.mapToScene(QPointF(queue_handle.width() / 2, 400)).toPoint()
                    initial_queue_width = queue.width()
                    QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=start)
                    for delta in (-6, -12, -18, -24, -30, -36):
                        point = start + QPointF(delta, 0).toPoint()
                        QTest.mouseMove(window, point, delay=35)
                        QTest.qWait(15)
                        assert abs(queue.width() - initial_queue_width + delta) <= 1
                    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=point)
                    QTest.qWait(40)
                    assert queue.width() > initial_queue_width
                    shell.setSidebarWidth(240)
                    shell.setPanelWidth(360)
                    shell.saveSidebarWidths()
                    shell.toggleQueue()
                    QTest.mouseMove(window, QPointF(800, 700).toPoint(), delay=20)
                    for size in ((1600, 900), (1280, 820), (920, 620)):
                        print(f"Checking visual matrix at {size[0]}×{size[1]}", flush=True)
                        window.resize(*size)
                        screen = window.screen()
                        print("DIAG screen", screen.name(), screen.geometry().getRect(), screen.availableGeometry().getRect(), screen.devicePixelRatio(), flush=True)
                        for wait in (0, 200, 1000):
                            QTest.qWait(wait)
                            print("DIAG window after", wait, "ms", window.geometry().getRect(), window.width(), window.height(), window.contentItem().height(), flush=True)
                        shell.navigate("Home")
                        QTest.qWait(30)
                        home = next(item for item in visual_items(window.contentItem()) if item.objectName() == "navigationButton-Home")
                        library_button = next(item for item in visual_items(window.contentItem()) if item.objectName() == "navigationButton-Library")
                        library_background = library_button.findChild(QObject, "navigationBackground-Library")
                        hover_point = library_button.mapToScene(library_button.boundingRect().center()).toPoint()
                        QTest.mouseMove(window, hover_point, delay=20)
                        QTest.qWait(20)
                        assert library_button.property("hovered") and not library_button.property("selected"), (size, hover_point, library_button.property("hovered"), library_button.property("selected"), shell.page)
                        assert home.property("selected") and view.route == "home"
                        if size[0] == 1600:
                            # Listen again becomes two rows of quick-access tiles under the greeting and chips.
                            sections = window.findChild(QObject, "browseSections")
                            header = window.findChild(QObject, "homeHeader")
                            # Home has no greeting: the mood chips start the page.
                            assert header.property("title") == "" and header.height() == 0
                            chips = window.findChild(QObject, "homeMoods")
                            assert abs(chips.mapToScene(QPointF(0, 0)).y() - header.mapToScene(QPointF(0, 0)).y()) < 1
                            assert not any(item.objectName() == "shelf" and item.property("section").get("title") == "Listen again" for item in visual_items(window.contentItem()))
                            quick = next(item for item in visual_items(window.contentItem()) if item.objectName() == "quickAccess")
                            tiles = [item for item in visual_items(quick) if item.objectName().startswith("quickTile-")]
                            entries = quick.property("entries")
                            entries = entries.toVariant() if hasattr(entries, "toVariant") else entries
                            assert len(tiles) == len(entries) <= 2 * quick.property("columns") and quick.property("rows") == 2, (len(tiles), quick.property("columns"))
                            assert header.mapToScene(QPointF(0, 0)).y() < quick.mapToScene(QPointF(0, 0)).y()
                            # Session songs fill the slots Listen again leaves, chosen once: playing on does not change a tile.
                            def quick_keys():
                                values = quick.property("entries")
                                values = values.toVariant() if hasattr(values, "toVariant") else values
                                return [(entry.get("kind"), entry.get("videoId") or entry.get("id") or entry.get("title")) for entry in values]
                            listen_again = quick.property("items")
                            listen_again = listen_again.toVariant() if hasattr(listen_again, "toVariant") else listen_again
                            quick.setProperty("items", listen_again[:1])
                            QTest.qWait(20)
                            before = quick_keys()
                            started = len(player.recentTracks)
                            for index in range(3):
                                player.trackStarted.emit({**dict(player.currentTrack), "videoId": "quickSkip" + str(index), "title": "Skipped " + str(index)})
                                QTest.qWait(40)
                            assert len(player.recentTracks) >= started + 2, len(player.recentTracks)
                            assert quick_keys() == before, (before, quick_keys())
                            quick.setProperty("items", listen_again)
                            QTest.qWait(20)
                            tiles = [item for item in visual_items(quick) if item.objectName().startswith("quickTile-")]
                            # More opens the tile's menu; a click anywhere else on the tile plays it.
                            tile = next(tile for tile in tiles if tile.property("media").get("kind") == "playlist")
                            more = next(child for child in visual_items(tile) if child.objectName() == "quickTileMore")
                            QTest.mouseMove(window, tile.mapToScene(QPointF(tile.width() / 2, tile.height() / 2)).toPoint(), delay=20)
                            QTest.qWait(40)
                            assert more.property("opacity") == 1
                            QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=more.mapToScene(QPointF(more.width() / 2, more.height() / 2)).toPoint())
                            QTest.qWait(60)
                            menu = window.findChild(QObject, "mediaMenu")
                            assert menu.property("opened")
                            QMetaObject.invokeMethod(menu, "close")
                            QTest.qWait(60)
                            QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=tile.mapToScene(QPointF(tile.width() / 3, tile.height() / 2)).toPoint())
                            QTest.qWait(60)
                            assert view.route == "home" and player.queue.source_label == tile.property("media")["title"], (view.route, player.queue.source_label)
                            # A whole card is one click target, title included, with no title link of its own.
                            # Shelves far from the viewport aren't built, so scroll to the end, where Albums for you is.
                            sections.setProperty("contentY", sections.property("contentHeight") - sections.property("height"))
                            QTest.qWait(80)
                            again = next(item for item in visual_items(window.contentItem()) if item.objectName() == "shelf" and item.property("section").get("title") == "Albums for you")
                            sections.setProperty("contentY", again.mapToItem(sections.property("contentItem"), QPointF(0, 0)).y() - 24)
                            QTest.qWait(80)
                            assert not any(item.metaObject().className().startswith("Link") and item.objectName() != "cardArtist" for card in visual_items(again) if card.metaObject().className().startswith("MediaCard") for item in visual_items(card))
                            if args.output_dir:
                                args.output_dir.mkdir(parents=True, exist_ok=True)
                                assert window.grabWindow().save(str(args.output_dir / "home-cards-shelf.png"))
                            # A card half behind the player bar does not react to the pointer over the bar.
                            resting_y = sections.property("contentY")
                            behind = next(item for item in visual_items(again) if item.metaObject().className().startswith("MediaCard"))
                            bar_rect = window.findChild(QObject, "playerBar").mapRectToScene(window.findChild(QObject, "playerBar").boundingRect())
                            sections.setProperty("contentY", resting_y + behind.mapToScene(QPointF(0, 0)).y() - (bar_rect.top() - 40))
                            QTest.qWait(80)
                            behind_rect = behind.mapRectToScene(behind.boundingRect())
                            assert behind_rect.top() < bar_rect.top() < behind_rect.bottom(), (behind_rect, bar_rect)
                            QTest.mouseMove(window, QPointF(behind_rect.center().x(), bar_rect.top() + 30).toPoint(), delay=20)
                            QTest.qWait(40)
                            assert not behind.property("engaged")
                            QTest.mouseMove(window, QPointF(behind_rect.center().x(), bar_rect.top() - 20).toPoint(), delay=20)
                            QTest.qWait(40)
                            assert behind.property("engaged")
                            sections.setProperty("contentY", resting_y)
                            QTest.qWait(80)
                            card = next(item for item in visual_items(again) if item.metaObject().className().startswith("MediaCard") and fully_visible(item))
                            card.forceActiveFocus(Qt.FocusReason.TabFocusReason)
                            QTest.qWait(20)
                            assert card.property("keyboardFocus")
                            home.forceActiveFocus()
                            QTest.qWait(20)
                            artwork = card.mapToScene(QPointF(card.width() * 0.25, card.width() * 0.5)).toPoint()
                            QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=artwork)
                            QTest.qWait(20)
                            # Pressing a card does not focus it, so a click never draws the ring.
                            assert not card.property("activeFocus")
                            QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=artwork)
                            QTest.qWait(80)
                            assert view.route == "album", view.route
                            shell.navigate("Home")
                            QTest.qWait(80)
                            sections = window.findChild(QObject, "browseSections")
                            sections.setProperty("contentY", sections.property("originY") - sections.property("topMargin"))
                            QTest.mouseMove(window, hover_point, delay=20)
                            QTest.qWait(30)
                        assert library_background.property("hovered")
                        QTest.qWait(160)
                        assert library_background.property("color").name(QColor.NameFormat.HexArgb).upper() == theme_state.hoverOverlay
                        # Immersive return may already have restored mouse focus to Library.
                        home.forceActiveFocus()
                        library_button.forceActiveFocus(Qt.FocusReason.TabFocusReason)
                        assert library_button.property("visualFocus")
                        assert QQmlProperty(library_background, "focused").read() and QQmlProperty(library_background, "border.width").read() == 2
                        check()
                        QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=hover_point)
                        QTest.qWait(30)
                        assert shell.page == "Library" and view.route.startswith("library_")
                        assert library_button.property("selected") and not home.property("selected")
                        browse.open({"kind": "album", "id": "MPREfixture", "title": "Fixture album"})
                        QTest.qWait(80)
                        browse.back()
                        QTest.qWait(80)
                        assert shell.page == "Library" and view.route.startswith("library_")
                        assert library_button.property("selected")
                        QTest.mouseMove(window, QPointF(800, 500).toPoint(), delay=20)
                        for _ in range(12):
                            shell.navigate("Library")
                            shell.navigate("Home")
                        QTest.qWait(80)
                        assert window.findChild(QObject, "browsePane")
                        assert not engine.property("qmlWarnings"), engine.property("qmlWarnings")
                        for name, action in scenarios:
                            # Item views build their off-screen rows in the background. Replacing a page
                            # that is still building them makes Qt warn, so each page settles first, as
                            # it would for a person who looks at it before moving on.
                            incubation = engine.incubationController()
                            deadline = time.monotonic() + 5
                            while incubation is not None and incubation.incubatingObjectCount() and time.monotonic() < deadline:
                                QTest.qWait(10)
                            action()
                            QTest.qWait(80)
                            # Let the expanded player finish sliding up or down before taking the snapshot.
                            deadline = time.monotonic() + 2
                            while time.monotonic() < deadline and (window.property("immersiveClosing") or window.property("immersiveOpening") or immersive_offset(window)):
                                QTest.qWait(10)
                            image = check()
                            if name in {"album", "playlist"}:
                                collection = window.findChild(QObject, "collectionPane")
                                rows = [item for item in visual_items(window.contentItem()) if item.property("tableLayout")]
                                assert rows
                                assert all(row.x() == collection.property("margin") for row in rows)
                                assert all(row.property("showAlbum") == (name == "playlist" and not collection.property("compact")) for row in rows)
                            if name in {"library", "downloads", "localMusic"}:
                                # Every library page has a visible Refresh in its header and one toolbar
                                # order: search, sort, then the page's actions.
                                fields = {"library": ("libraryRefresh", "libraryFilterField"), "downloads": ("refreshDownloads", "downloadFilterField"), "localMusic": ("localRescan", "localFilterField")}[name]
                                refresh, search = (next(item for item in visual_items(window.contentItem()) if item.objectName() == found) for found in fields)
                                assert refresh.isVisible() and refresh.parentItem().objectName() == "pageHeaderActions", name
                                toolbar = search.parentItem()
                                sort = next(item for item in toolbar.childItems() if item.metaObject().className().startswith("ThemedComboBox"))
                                actions = next(item for item in toolbar.childItems() if item.objectName() == "pageToolbarActions")
                                if toolbar.property("roomy"):
                                    assert search.property("x") + search.property("width") <= sort.property("x"), name
                                    assert actions.property("width") == 0 or sort.property("x") + sort.property("width") <= actions.property("x"), name
                                else:
                                    assert search.property("y") > sort.property("y") and actions.property("y") == search.property("y"), name
                            if name == "downloads":
                                # The download style and the space it uses live in Settings, not on the page.
                                assert not [item for item in visual_items(window.contentItem()) if item.objectName() in {"downloadStyles", "audioFilesStatus"}]
                                # On a wide page the search sits beside the sort order.
                                field, order = window.findChild(QObject, "downloadFilterField"), window.findChild(QObject, "downloadSortOrder")
                                if window.findChild(QObject, "downloadsPane").property("width") >= 700:
                                    assert abs(field.property("y") + field.property("height") / 2 - order.property("y") - order.property("height") / 2) < 1
                                    assert field.property("x") + field.property("width") <= order.property("x")
                                # Refresh is a header action; the other page actions live in the More menu.
                                # The failed count shows only in the sidebar and the page header.
                                assert window.findChild(QObject, "downloadsMore").isVisible()
                                refresh = window.findChild(QObject, "refreshDownloads")
                                assert refresh.isVisible() and refresh.parentItem().objectName() == "pageHeaderActions"
                                # The More menu ends the row: just right of the sort order, or of the search
                                # when a narrow page puts the search on a row of its own.
                                more = window.findChild(QObject, "downloadsMore")
                                beside = order if field.parentItem().property("roomy") else field
                                shown_more, shown_beside = (item.mapRectToScene(QRectF(0, 0, item.width(), item.height())) for item in (more, beside))
                                assert 0 < shown_more.x() - shown_beside.right() <= 16
                                assert abs(shown_more.center().y() - shown_beside.center().y()) < 1
                                named = lambda name: next(item for item in visual_items(window.contentItem()) if item.objectName() == name)
                                sidebar_badge = "navigationBadge-Downloads" if named("navigationButton-Downloads").property("badgeBeside") else None
                                assert sidebar_badge or named("navigationFailedDot-Downloads").isVisible()
                                for badge in ("pageTitleBadge",) + ((sidebar_badge,) if sidebar_badge else ()):
                                    found = [item for item in visual_items(window.contentItem()) if item.objectName() == badge and item.isVisible()]
                                    assert found and found[0].property("count") == downloads.retryableCount == 1, badge
                                badges = [item.objectName() for item in visual_items(window.contentItem()) if item.metaObject().className().startswith("CountBadge") and item.isVisible()]
                                assert sorted(badges) == sorted(["pageTitleBadge"] + ([sidebar_badge] if sidebar_badge else [])), badges
                                # The header's badge is never cut off by the page's right edge, panel open or not.
                                badge, grid = named("pageTitleBadge"), named("downloadsGrid")
                                lyrics_open = shell.lyricsOpen
                                for panel in (lyrics_open, not lyrics_open, lyrics_open):
                                    shell.setLyricsOpen(panel)
                                    QTest.qWait(80)
                                    shown, page = badge.mapRectToScene(badge.boundingRect()), grid.mapRectToScene(grid.boundingRect())
                                    assert page.contains(shown), (panel, shown, page)
                                assert not [item for item in visual_items(window.contentItem()) if item.objectName() == "retryFailedDownloads" and item.isVisible()]
                                downloads.requestAllFilesDeletion()
                                QTest.qWait(80)
                                deletion = window.findChild(QObject, "audioFilesDeletionDialog")
                                assert deletion and deletion.property("opened") and deletion.property("title") == "Delete All Audio Files?"
                                # The question stands on its own line, with what it touches beneath it.
                                question = window.findChild(QObject, "audioFilesDeletionQuestion")
                                detail = window.findChild(QObject, "audioFilesDeletionDetail")
                                assert question.property("text").endswith("audio files Tubify saved?")
                                assert detail.property("text").startswith("Downloads kept as audio files") and detail.property("y") > question.property("y")
                                if args.output_dir:
                                    QTest.qWait(250)
                                    assert window.grabWindow().save(str(args.output_dir / ("audio-files-deletion-" + str(size[0]) + ".png")))
                                deletion.setProperty("visible", False)
                                QTest.qWait(80)
                                assert not engine.property("qmlWarnings"), engine.property("qmlWarnings")
                            if name == "localMusic":
                                pane = window.findChild(QObject, "localMusicPane")
                                rows = [item for item in visual_items(window.contentItem()) if item.metaObject().className().startswith("SongRow")]
                                states = [item for item in visual_items(window.contentItem()) if item.objectName() == "localSongState" and item.isVisible()]
                                assert pane and rows and window.findChild(QObject, "localAddFolder")
                                # The fixture's missing and disconnected songs say so in place of their album.
                                assert {item.property("text") for item in states} >= {"File missing", "Drive not connected"}
                                # Each local song's folder icon is a button that shows its file, off for files that aren't there.
                                marks = [item for item in visual_items(window.contentItem()) if item.objectName() == "localFileMark" and item.isVisible()]
                                assert marks and all(mark.property("tip") == "Show in Folder" for mark in marks)
                                assert any(mark.property("enabled") for mark in marks) and any(not mark.property("enabled") for mark in marks)
                            if name == "localEmpty":
                                empty = window.findChild(QObject, "localEmptyState")
                                assert empty and empty.isVisible() and window.findChild(QObject, "localAddFirstFolder").isVisible()
                                # Only the user's own folders are offered; no other app's library is suggested.
                                assert window.findChild(QObject, "localAddSuggested") is None
                            if name == "localArtist":
                                collection = window.findChild(QObject, "collectionPane")
                                assert collection and collection.property("local") and collection.property("mixed")
                            if name == "artist":
                                hero = window.findChild(QObject, "artistHero")
                                assert hero.isVisible()
                                point = hero.mapToScene(hero.boundingRect().topLeft())
                                scale = image.width() / window.width()
                                px, py = round((point.x() + hero.width() / 2) * scale), round((point.y() + 30) * scale)
                                pixel = image.pixelColor(px, py)
                                deadline = time.monotonic() + 3
                                while max(pixel.red(), pixel.blue()) <= 40 and time.monotonic() < deadline:
                                    QTest.qWait(30)
                                    image = window.grabWindow()
                                    pixel = image.pixelColor(px, py)
                                assert max(pixel.red(), pixel.blue()) > 40, pixel.name()
                                # Top songs is a short list of song rows with Show all, not a row of cards.
                                top = next(item for item in visual_items(window.contentItem()) if item.objectName() == "shelf" and item.property("section").get("title") == "Top songs")
                                rows = [item for item in visual_items(top) if item.metaObject().className().startswith("SongRow")]
                                assert top.property("compact") and top.property("rowLimit") == 5 and len(rows) == 5, len(rows)
                                assert all(abs(row.width() - top.width()) < 1 for row in rows)
                                primary = next(child for child in visual_items(top) if child.objectName() == "shelfPrimaryAction")
                                assert primary.isVisible() and primary.property("text") == "Show all"
                            for shelf in (item for item in visual_items(window.contentItem()) if item.objectName() == "shelf" and item.isVisible()):
                                # Paging controls appear only when part of the shelf is cut off.
                                controls = {child.objectName(): child for child in visual_items(shelf) if child.objectName() in {"shelfPrevious", "shelfNext", "shelfPrimaryAction"}}
                                overflowing = shelf.property("overflowing")
                                assert controls["shelfNext"].isVisible() == overflowing and controls["shelfPrevious"].isVisible() == overflowing
                                # More shows only where it opens more than the shelf already holds.
                                assert controls["shelfPrimaryAction"].isVisible() == bool(shelf.property("compact") and not shelf.property("grid") or shelf.property("opensMore"))
                                if shelf.property("grid"):
                                    # Quick picks shows every song at once: nothing to page to and no Play All.
                                    songs = [item for item in visual_items(shelf) if item.metaObject().className().startswith("SongRow")]
                                    assert not overflowing and len(songs) == len(shelf.property("section")["items"]), (len(songs), size)
                                    # Three columns filled a row at a time, fewer only where a column would be under 200 pixels.
                                    count = len(shelf.property("section")["items"])
                                    fit = max(1, min(count, 3, int((shelf.property("width") + 28) // 228)))
                                    rows = -(-count // fit)
                                    assert shelf.property("gridRows") == rows and shelf.property("gridColumns") == -(-count // rows), (shelf.property("gridColumns"), size)
                                    titles = [song["title"] for song in shelf.property("section")["items"]]
                                    placed = sorted(songs, key=lambda song: (round(song.mapToScene(QPointF(0, 0)).y()), song.mapToScene(QPointF(0, 0)).x()))
                                    assert [song.property("media")["title"] for song in placed] == titles, size
                                    assert not controls["shelfPrimaryAction"].isVisible() and not controls["shelfNext"].isVisible()
                                if shelf.property("mixed"):
                                    # Listen again has no Play All: it would play the songs and skip the cards.
                                    assert controls["shelfPrimaryAction"].property("text") != "Play All"
                                    # Albums and playlists come first, then the songs, filling each row across.
                                    collections = next(child for child in visual_items(shelf) if child.objectName() == "shelfCollections")
                                    songs = [item for item in visual_items(shelf) if item.metaObject().className().startswith("SongRow") and item.isVisible()]
                                    assert songs and all(song.mapToScene(QPointF(0, 0)).y() > collections.mapToScene(QPointF(0, 0)).y() + collections.height() for song in songs)
                                    first_row = [song for song in songs if abs(song.mapToScene(QPointF(0, 0)).y() - songs[0].mapToScene(QPointF(0, 0)).y()) < 1]
                                    assert len(first_row) == min(len(songs), shelf.property("visibleColumns"), shelf.property("columnCount")), (len(first_row), size)
                            if name == "queueSidebar":
                                check_queue(window, shell, player, browse, downloads, args.output_dir, not state["queue_drag_checked"])
                                state["queue_drag_checked"] = True
                                image = check()
                            if args.output_dir:
                                args.output_dir.mkdir(parents=True, exist_ok=True)
                                assert image.save(str(args.output_dir / (name + "-" + str(size[0]) + ".png")))
                            results.append({"view": name, "width": size[0], "height": size[1]})
                            if name == "queueSidebar":
                                shell.toggleQueue()
                                QTest.qWait(80)
                    if args.native_gpu:
                        assert state["rounded_artwork"] > 0
                    browse.open({"kind": "artist", "id": "UCfixture"})
                    QTest.qWait(80)
                    for name in ("artistShuffle", "artistMix", "artistSubscribe"):
                        button = window.findChild(QObject, name)
                        button.forceActiveFocus(Qt.FocusReason.TabFocusReason)
                        QTest.qWait(20)
                        assert button.property("visualFocus")
                        assert QQmlProperty(button.property("background"), "border.width").read() == 2
                    top = next(item for item in visual_items(window.contentItem()) if item.objectName() == "shelf" and item.property("section").get("title") == "Top songs")
                    next(child for child in visual_items(top) if child.objectName() == "shelfPrimaryAction").clicked.emit()
                    QTest.qWait(80)
                    assert view.route == "playlist" and view.parameters["id"] == "PLfixturesongs" and len(view.data["items"]) == 6
                    browse.open({"kind": "playlist", "id": "PLfixture"})
                    view.patch({"subtitle": "First line\nSecond line\nThird line"})
                    QTest.qWait(80)
                    toggle = window.findChild(QObject, "descriptionToggle")
                    assert toggle.isVisible()
                    toggle.activated.emit()
                    QTest.qWait(30)
                    assert toggle.isVisible() and toggle.property("text") == "Show less"
                    assert not window.findChild(QObject, "collectionDescription").property("truncated")
                    downloads._initialized = False
                    downloads.changed.emit(); downloads._artwork_changed()
                    view.patch({"thumbnail": "file:///unavailable-synthetic-art.png"})
                    QTest.qWait(30)
                    backdrop = window.findChild(QObject, "backdropImage")
                    assert backdrop.property("source").isEmpty()
                    downloads._artwork["playlist:PLfixture"] = uri
                    downloads._initialized = True
                    downloads.changed.emit(); downloads._artwork_changed()
                    QTest.qWait(80)
                    assert backdrop.property("source").toString() == uri
                    view._error = "The provider is unavailable. Downloaded music remains available. " * 3
                    view.changed.emit()
                    QTest.qWait(80)
                    check()
                    account.requireReconnect("Reconnect to browse online music.")
                    QTest.qWait(80)
                    check()
                    account._reconnect = False
                    account.changed.emit()
                    shell.navigate("Library")
                    library.select("Songs")
                    tracks = [{"kind": "song", "videoId": "fixture0001", "title": "Long list fixture " + str(index), "thumbnail": uri} for index in range(10000)]
                    view.showLocal("library_songs", {"items": tracks, "cursor": None})
                    QTest.qWait(120)
                    listing = window.findChild(QObject, "librarySongs")
                    assert listing.property("count") == 10000
                    listing.setProperty("contentY", listing.property("contentHeight") - listing.property("height"))
                    QTest.qWait(100)
                    count = sum(item.metaObject().className().startswith("SongRow_") for item in visual_items(window.contentItem()))
                    assert 0 < count < 60, count
                    check()
                    if args.soak_seconds:
                        timer.start()
                    else:
                        finish(True)
                except Exception:
                    if args.output_dir:
                        args.output_dir.mkdir(parents=True, exist_ok=True)
                        window.grabWindow().save(str(args.output_dir / "failed-view.png"))
                    traceback.print_exc()
                    finish(False)

            def tick():
                try:
                    name, action = scenarios[state["index"] % len(scenarios)]
                    action()
                    QTest.qWait(50)
                    # As in the matrix, the expanded player finishes sliding before the check.
                    deadline = time.monotonic() + 2
                    while time.monotonic() < deadline and (window.property("immersiveClosing") or window.property("immersiveOpening") or immersive_offset(window)):
                        QTest.qWait(10)
                    check()
                    state["index"] += 1
                    state["audio_position"] = max(state["audio_position"], player.position)
                    if time.monotonic() - state["started"] >= args.soak_seconds:
                        assert player._source_kind == "local" and state["audio_position"] > 2
                        timer.stop()
                        finish(True)
                except Exception:
                    traceback.print_exc()
                    timer.stop()
                    finish(False)
            timer = QTimer(shell)
            timer.setInterval(1000)
            timer.timeout.connect(tick)
            QTimer.singleShot(250, initial)
            QTimer.singleShot(max(60000, (args.soak_seconds + 60) * 1000), lambda: finish(False))
            return engine

        app.load_window = load
        result = app.main(["--fixture", "--data-dir", str(root)])
        app.load_window = original
        assert result == 0 and passed
    print("All views at three sizes, accessible controls and a 10,000-song list passed.")


if __name__ == "__main__":
    main()
