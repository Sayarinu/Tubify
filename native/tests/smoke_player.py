"""Exercise the immersive stage without replacing playback, browsing or docks."""

import argparse
import math
from pathlib import Path
import tempfile
import time
import traceback

from PySide6.QtCore import Q_ARG, Q_RETURN_ARG, QObject, QMetaObject, QPointF, QTimer, Qt
from PySide6.QtGui import QAccessible, QColor, QGuiApplication, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtQml import QQmlProperty

from tubify import app
from tubify.theme import PRESETS, ThemeState
from smoke_visual import check_queue, visual_items


def check_autoplay(window, player, theme, output_dir=None, label="queue"):
    control = window.findChild(QObject, "queueAutoplay")
    indicator = control.findChild(QObject, "queueAutoplayIndicator")
    state = control.findChild(QObject, "queueAutoplayState")
    track = control.findChild(QObject, "queueAutoplayTrack")
    thumb = control.findChild(QObject, "queueAutoplayThumb")
    assert control.isVisible() and control.height() == 40
    assert abs(indicator.x() + indicator.width() - control.width()) < 0.1
    assert abs(state.x() + state.width() + 8 - indicator.x()) < 0.1
    assert track.width() == 44 and track.height() == 24 and track.property("radius") == 12
    assert control.findChild(QObject, "queueAutoplayLabel").property("contentWidth") <= state.x() - 8
    bounds = control.mapRectToScene(control.boundingRect())
    assert bounds.left() >= 0 and bounds.right() <= window.width() + 1
    assert bounds.top() >= 0 and bounds.bottom() <= window.height() + 1
    accessible = QAccessible.queryAccessibleInterface(control)
    assert accessible and accessible.text(QAccessible.Text.Name) == "Autoplay similar music"
    assert accessible.state().checkable
    previous, playing = player.autoplay, player.playing
    if player.autoplay:
        player.toggleAutoplay()
    QTest.qWait(20)

    def verify(expected):
        # The thumb and track colour animate to their new state.
        for _ in range(40):
            if abs(thumb.x() - (23 if expected else 3)) < 0.1 and track.property("color") == QColor(theme.accent if expected else theme.progressTrack):
                break
            QTest.qWait(10)
        assert control.property("checked") == player.autoplay == expected
        assert state.property("text") == ("On" if expected else "Off")
        assert abs(thumb.x() - (23 if expected else 3)) < 0.1
        assert track.property("color") == QColor(theme.accent if expected else theme.progressTrack)
        assert accessible.state().checked == expected
        if not expected:
            assert QQmlProperty.read(thumb, "border.width") == 1
            assert ThemeState._contrast(theme.background, theme.foreground) >= 3
            assert ThemeState._contrast(theme.background, theme.progressTrack) >= 3
        assert player.playing == playing
        if output_dir:
            output_dir.mkdir(parents=True, exist_ok=True)
            assert window.grabWindow().save(str(output_dir / f"{label}-{'on' if expected else 'off'}.png"))
    verify(False)
    point = track.mapToScene(QPointF(track.width() / 2, track.height() / 2)).toPoint()
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=point)
    QTest.qWait(20)
    verify(True)
    window.requestActivate()
    control.forceActiveFocus()
    QTest.keyClick(window, Qt.Key.Key_Backtab)
    for _ in range(40):
        QTest.keyClick(window, Qt.Key.Key_Tab)
        QTest.qWait(10)
        if window.activeFocusItem() == control:
            break
    QTest.qWait(20)
    assert control.hasActiveFocus() and control.property("visualFocus"), "Tab must focus Autoplay visibly"
    assert QQmlProperty.read(track, "border.width") == 2
    QTest.keyClick(window, Qt.Key.Key_Space)
    QTest.qWait(20)
    verify(False)
    # The declarative binding must still follow controller changes after user input.
    player.toggleAutoplay()
    QTest.qWait(20)
    verify(True)
    if player.autoplay != previous:
        player.toggleAutoplay()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path)
    options = parser.parse_args()
    original, passed = app.load_window, []

    def load(*args, **kwargs):
        engine = original(*args, **kwargs)
        window = engine.rootObjects()[0]
        shell, player, view, browse, downloads, lyrics = args[0], args[2], args[3], args[5], args[6], args[10]

        def settle():
            QTest.qWait(80)

        def settle_docks():
            # A closed dock stays drawn while it slides out, and a switch between panels takes a moment to land.
            # The switch has landed once only the open panel's pane exists; an unloaded pane lingers until deleted.
            def landed():
                panes = [bool(find(name)) for name in ("queuePane", "lyricsPane", "nowPlayingPane")]
                wanted = [shell.panel == name for name in ("Queue", "Lyrics", "NowPlaying")]
                return not find("sidePanel").property("leaving") and find("panelBody").property("opacity") == 1 and panes == wanted
            for _ in range(300):
                if landed():
                    return
                QTest.qWait(10)
            assert landed(), "The side panel did not finish switching"

        def find(name):
            return window.findChild(QObject, name)

        def verify():
            try:
                window.requestActivate()
                # Different colors make a retained tiny thumbnail distinguishable from the original.
                for size, color in ((60, "#dd3344"), (1200, "#3355dd")):
                    image = QImage(size, size, QImage.Format.Format_RGB32)
                    image.fill(QColor(color))
                    assert image.save(str(Path(folder) / (str(size) + ".png")))
                track = {**player.currentTrack, "title": "A sharp immersive cover", "videoId": "stage000001", "duration": 180, "artists": [{"name": "Fixture artist", "id": "UCfixture"}], "album": {"name": "Fixture album", "id": "MPREfixture"}}
                player.playTracks([track] * 3, source_label="Fixture album")
                key = track.get("videoId", track.get("id"))
                downloads._artwork[key] = (Path(folder) / "60.png").as_uri()
                downloads._large_artwork[key] = {"url": (Path(folder) / "1200.png").as_uri(), "width": 1200, "height": 1200}
                downloads.changed.emit()
                # The playing song's full-screen artwork loads before the full-screen player opens.
                preload = find("stageArtworkPreload")
                deadline = time.monotonic() + 2
                while not preload.property("ready") and time.monotonic() < deadline:
                    QTest.qWait(10)
                assert preload.property("ready") and preload.findChild(QObject, "coverArtwork").property("source").toString().endswith("1200.png")
                before = (player.currentTrack, player.position, player.playing)
                browse_page = find("browsePane")
                browsing = find("browseSections")
                transport = find("playerBar")
                toggle = find("immersiveToggle")
                for size in ((1600, 900), (1280, 820), (920, 620)):
                    window.resize(*size)
                    for panel in ("", "Queue", "Lyrics", "NowPlaying"):
                        shell.setPanel(panel)
                        settle()
                        settle_docks()
                        browsing.setProperty("contentY", 100)
                        browsing.forceActiveFocus()
                        old_scroll = browsing.property("contentY")
                        old_focus = window.activeFocusItem()
                        old_width = find("browseLoader").width()
                        old_panel = shell.panel
                        # Only the open panel's pane exists, and the full player keeps it rather than rebuilding it.
                        docked = [window.findChild(QObject, name) for name in ("queuePane", "lyricsPane", "nowPlayingPane")]
                        assert sum(map(bool, docked)) == int(bool(old_panel))
                        QTest.keyClick(window, Qt.Key.Key_F)
                        settle()
                        while window.property("immersiveOpening"):
                            QTest.qWait(10)
                        assert shell.expanded and window.visibility() != window.Visibility.FullScreen
                        stage, cover = find("expandedPlayer"), find("immersiveArtwork")
                        # Opening focuses the stage, so the title is not drawn as hovered; Tab reaches the title next.
                        stage_title = find("immersiveTrackTitle")
                        assert window.activeFocusItem() == stage and not stage_title.property("font").underline()
                        QTest.keyClick(window, Qt.Key.Key_Tab)
                        assert window.activeFocusItem() == stage_title and stage_title.property("font").underline()
                        assert stage and stage.isVisible() and stage.width() >= 320
                        assert not find("navigationRail").isVisible() and not find("mainHeader").isVisible()
                        assert find("browsePane") == browse_page and not browse_page.isVisible()
                        # The page holds its size under the stage.
                        assert find("browseLoader").width() == old_width
                        assert browsing.property("contentY") == old_scroll
                        assert [window.findChild(QObject, name) for name in ("queuePane", "lyricsPane", "nowPlayingPane")] == docked
                        assert find("playerBar") == transport and transport.isVisible()
                        # The stage's backdrop reaches the bar, with no strip of page colour between them.
                        assert abs(stage.mapToScene(QPointF(0, stage.height())).y() - transport.mapToScene(QPointF()).y()) < 1
                        # Any open panel stays, beside the cover.
                        assert shell.panel == old_panel and lyrics._active == (old_panel == "Lyrics")
                        assert 80 <= cover.width() <= stage.width() - stage.property("rightInset") - 48
                        # The stage's column only lays out once it is drawn again at this window size.
                        deadline = time.monotonic() + 2
                        while cover.mapToItem(stage, QPointF()).y() < 0 and time.monotonic() < deadline:
                            QTest.qWait(10)
                        point = cover.mapToItem(stage, QPointF())
                        assert point.y() >= 0 and point.y() + cover.height() <= stage.height(), (size, panel, point.y(), cover.height(), stage.height())
                        art = cover.findChild(QObject, "coverArtwork")
                        deadline = time.monotonic() + 2
                        while not cover.property("ready") and time.monotonic() < deadline:
                            QTest.qWait(10)
                        assert cover.property("ready"), art.property("source").toString()
                        assert art.property("source").toString().endswith("1200.png")
                        assert art.property("sourceSize").width() == math.ceil(cover.width() * window.devicePixelRatio())
                        assert (player.currentTrack, player.position, player.playing) == before
                        QTest.keyClick(window, Qt.Key.Key_Escape)
                        settle()
                        assert not shell.expanded and browse_page.isVisible()
                        assert window.activeFocusItem() == old_focus, (size, panel)
                        assert browsing.property("contentY") == old_scroll
                    QMetaObject.invokeMethod(toggle, "clicked")
                    settle()
                    deadline = time.monotonic() + 2
                    while not find("immersiveArtwork").property("ready") and time.monotonic() < deadline:
                        QTest.qWait(10)
                    assert find("immersiveArtwork").property("ready")
                    QTest.qWait(50)
                    cover = find("immersiveArtwork")
                    pixel_point = cover.mapToScene(QPointF(cover.width()/2, cover.height()/2)) * window.devicePixelRatio()
                    deadline = time.monotonic() + 2
                    while True:
                        pixel = window.grabWindow().pixelColor(pixel_point.toPoint())
                        if pixel.blue() > 180 and pixel.red() < 80 or time.monotonic() >= deadline:
                            break
                        QTest.qWait(20)
                    assert pixel.blue() > 180 and pixel.red() < 80, (size, pixel.name(), cover.property("ready"), cover.property("physicalSize"), pixel_point)
                    if options.output_dir:
                        options.output_dir.mkdir(parents=True, exist_ok=True)
                        assert window.grabWindow().save(str(options.output_dir / ("immersive-" + str(size[0]) + ".png")))
                    QMetaObject.invokeMethod(toggle, "clicked")
                    settle()
                shell.setQueueOpen(False)
                shell.setLyricsOpen(False)
                # The tint slides up with the stage and always runs to its full depth behind the bar,
                # so nothing pops into the bar's margins when a slide starts or ends.
                def tint_depth():
                    tint = find("immersiveBackground")
                    stage = find("expandedPlayer")
                    return tint.mapRectToScene(tint.boundingRect()).bottom() - stage.mapRectToScene(stage.boundingRect()).bottom()
                inset = window.property("playerInset")
                while window.property("immersiveClosing"):
                    QTest.qWait(10)
                shell.setExpanded(True)
                assert window.property("immersiveOpening")
                tops = []
                while window.property("immersiveOpening"):
                    assert abs(tint_depth() - inset) < 0.5, (tint_depth(), inset)
                    tint = find("immersiveBackground")
                    tops.append(tint.mapRectToScene(tint.boundingRect()).top())
                    QTest.qWait(10)
                assert tops[0] >= window.height() - 1, tops[0]
                assert abs(tint_depth() - inset) < 0.5
                settle()
                # Until a video has its first frame, the artwork stays up with a loading icon.
                loading = find("videoLoading")
                assert not loading.isVisible() and not find("videoStage").isVisible()
                player._wants_video, player._loaded = lambda: True, True
                player.changed.emit()
                settle()
                assert loading.isVisible() and find("immersiveArtwork").isVisible() and not find("videoStage").isVisible()
                if options.output_dir:
                    assert window.grabWindow().save(str(options.output_dir / "video-loading.png"))
                player._source_video, player._video_ready = True, True
                player.changed.emit()
                settle()
                assert not loading.isVisible() and not find("immersiveArtwork").isVisible() and find("videoStage").isVisible()
                del player._wants_video
                player._loaded, player._source_video, player._video_ready = False, False, False
                player.changed.emit()
                settle()
                shell.setPanelWidth(280)
                theme = args[11]
                # The switch matrix below checks the switch in the panel, away from the stage.
                shell.setExpanded(False)
                settle()
                shell.setQueueOpen(True)
                settle()
                settle_docks()
                assert not shell.expanded
                # Autoplay glides between its states, and Reduce Motion jumps.
                thumb = find("queueAutoplayThumb")
                positions = []
                record = lambda: positions.append(thumb.x())
                thumb.xChanged.connect(record)
                player.toggleAutoplay()
                QTest.qWait(400)
                player.toggleAutoplay()
                QTest.qWait(400)
                thumb.xChanged.disconnect(record)
                assert any(3 < position < 23 for position in positions), positions
                shell.setReducedMotion(True)
                settle()
                for scale in (80, 100, 150):
                    shell.setUiScale(scale)
                    window.resize(920, 620)
                    palettes = [preset["id"] for preset in PRESETS] if scale == 100 else ["classic-dark", "classic-light"]
                    for palette in palettes:
                        theme.selectTheme(palette)
                        settle()
                        assert abs(find("queuePane").width() - 280) < 0.1
                        check_autoplay(window, player, theme, options.output_dir, f"autoplay-{scale}-{palette}")
                theme.selectTheme("classic-dark")
                shell.setUiScale(100)
                shell.setReducedMotion(False)
                window.resize(1600, 900)
                shell.setLyricsOpen(True)
                settle()
                lyrics.seekLine(1)
                assert player.position == 5 and lyrics.currentLine == 1
                shell.setQueueOpen(True)
                settle()
                settle_docks()
                check_queue(window, shell, player, browse, downloads, None, True)
                assert shell.queueOpen
                shell.setExpanded(True)
                settle()
                while window.property("immersiveOpening"):
                    QTest.qWait(10)
                assert shell.expanded and shell.queueOpen
                shell.setQueueOpen(False)
                settle_docks()
                # Old downloaded metadata retains readable artist/album fallback strings.
                legacy = {**track, "videoId": "stage000002", "artists": [], "artist": "Legacy artist", "album": "Legacy album", "thumbnail": "", "largeThumbnail": ""}
                player.playTracks([legacy])
                settle()
                artist = next(item for item in visual_items(window.contentItem()) if item.objectName() == "immersiveArtist-0")
                assert artist.property("text") == "Legacy artist"
                assert find("immersiveAlbum").property("text") == "Legacy album"
                assert not find("immersiveAlbum").property("linked")
                canvas = find("immersiveArtwork").findChild(QObject, "coverCanvas")
                assert canvas.property("canvasSource") == ""
                # A wide video thumbnail gets a frame of its own 16:9 shape, as large as the box allows, with nothing
                # cropped: the red and blue strips on its left and right edges both show.
                wide = QImage(640, 360, QImage.Format.Format_RGB32)
                wide.fill(QColor("#33aa55"))
                painter = QPainter(wide)
                painter.fillRect(0, 0, 24, 360, QColor("#dd2222"))
                painter.fillRect(616, 0, 24, 360, QColor("#2222dd"))
                painter.end()
                assert wide.save(str(Path(folder) / "video.png"))
                video = {**track, "videoId": "stage00000v", "thumbnail": (Path(folder) / "video.png").as_uri(), "largeThumbnail": ""}
                player.playTracks([video])
                cover = find("immersiveArtwork")
                deadline = time.monotonic() + 2
                while not (cover.property("artworkAspect") > 1.5 and cover.property("ready")) and time.monotonic() < deadline:
                    QTest.qWait(10)
                settle()
                stage = find("expandedPlayer")
                box = lambda: (stage.property("artMaxWidth"), stage.property("artMaxHeight"))
                def artwork_requests():
                    return [(item.property("physicalSize"), item.findChild(QObject, "coverArtwork").property("sourceSize"))
                            for item in (preload, cover)]
                wide_requests = artwork_requests()
                assert abs(cover.width() / cover.height() - 16 / 9) < 0.01, (cover.width(), cover.height())
                assert min(box()[0] - cover.width(), box()[1] - cover.height()) < 0.5, (box(), cover.width(), cover.height())
                pixel = lambda x: window.grabWindow().pixelColor((cover.mapToScene(QPointF(x, cover.height() / 2)) * window.devicePixelRatio()).toPoint())
                assert pixel(cover.width() * 0.01).red() > 150 and pixel(cover.width() * 0.99).blue() > 150, (pixel(cover.width() * 0.01).name(), pixel(cover.width() * 0.99).name())
                if options.output_dir:
                    assert window.grabWindow().save(str(options.output_dir / "immersive-video.png"))
                # Square covers show the whole wide image, with the cover's background above and below.
                bar_cover = find("playerBarCover")
                bar_art = bar_cover.findChild(QObject, "coverArtwork")
                assert bar_art.property("paintedWidth") == bar_cover.width() and abs(bar_art.property("paintedHeight") - bar_cover.width() * 9 / 16) < 1
                # Any YouTube video thumbnail gives way to the same video's whole frame: 4:3 ones carry black bars,
                # and signed sizes can be crops (this sqp asks for x 213-1066, y 120-600 of the 1280x720 frame).
                whole = lambda url, pixels: QMetaObject.invokeMethod(bar_cover, "fullFrame", Q_RETURN_ARG("QVariant"), Q_ARG("QVariant", url), Q_ARG("QVariant", pixels))
                assert whole("https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg?sqp=x&rs=y", 120) == "https://i.ytimg.com/vi/abcdefghijk/mqdefault.jpg"
                assert whole("https://i9.ytimg.com/vi_webp/abcdefghijk/sddefault.webp", 1080) == "https://i.ytimg.com/vi/abcdefghijk/hq720.jpg"
                assert whole("https://i.ytimg.com/vi/abcdefghijk/hq720.jpg?sqp=-oaymwEXCNUGEOADIAQqCwjVARCqCBh4INgESFo&rs=z", 1080) == "https://i.ytimg.com/vi/abcdefghijk/hq720.jpg"
                assert whole("https://i.ytimg.com/vi/abcdefghijk/hq720.jpg", 1080) == "" and whole("https://lh3.googleusercontent.com/x=w120-h120", 120) == ""
                player.playTracks([track])
                deadline = time.monotonic() + 2
                while (cover.property("artworkAspect") != 1 or not cover.property("ready")) and time.monotonic() < deadline:
                    QTest.qWait(10)
                assert cover.width() == cover.height() == min(box()), (cover.width(), cover.height(), box())
                assert artwork_requests() == wide_requests, (wide_requests, artwork_requests())
                center = lambda: window.grabWindow().pixelColor((cover.mapToScene(QPointF(cover.width() / 2, cover.height() / 2)) * window.devicePixelRatio()).toPoint())
                deadline = time.monotonic() + 2
                while center().blue() < 180 and time.monotonic() < deadline:
                    QTest.qWait(20)
                assert center().blue() > 180, center().name()
                if options.output_dir:
                    assert window.grabWindow().save(str(options.output_dir / "immersive-square.png"))
                # Collaborators share one centered line instead of stacking.
                duet = {**track, "videoId": "stage000003", "artists": [{"name": "Gotts Street Park", "id": "UCfirst"}, {"name": "Olive Jones", "id": "UCsecond"}]}
                player.playTracks([duet])
                settle()
                names = {item.objectName(): item for item in visual_items(window.contentItem()) if item.objectName().startswith("immersiveArtist-")}
                first, second = names["immersiveArtist-0"], names["immersiveArtist-1"]
                first_rect, second_rect = (item.mapRectToScene(item.boundingRect()) for item in (first, second))
                assert abs(first_rect.top() - second_rect.top()) < 0.5 and second_rect.left() > first_rect.right()
                if options.output_dir:
                    assert window.grabWindow().save(str(options.output_dir / "immersive-artists.png"))
                # Links only react over their own text, not the rest of the metadata column.
                album_text = find("playerAlbum").childItems()[0]
                assert album_text.width() <= album_text.property("implicitWidth") + 0.5 < find("playerAlbum").width()
                title_button = find("immersiveTrackTitle")
                assert title_button.width() < title_button.parentItem().width()
                # Empty transport space toggles the stage like the chevron, but controls keep their own clicks.
                assert shell.expanded
                # The bar runs edge to edge only while expanded, so find the gap again after each change.
                gap = lambda: transport.mapToScene(QPointF(6, transport.height() / 2)).toPoint()
                QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=gap())
                settle()
                assert not shell.expanded
                QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=gap())
                settle()
                assert shell.expanded
                seek = find("playbackSeek")
                QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=seek.mapToScene(QPointF(seek.width() / 2, seek.height() / 2)).toPoint())
                QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=toggle.mapToScene(QPointF(toggle.width() / 2, toggle.height() / 2)).toPoint())
                settle()
                assert not shell.expanded
                shell.setExpanded(True)
                player.playTracks([track])
                settle()
                # Song options do not replay the track; artist and album links exit into browsing.
                before = (player.currentTrack, player.position, player.playing)
                QMetaObject.invokeMethod(find("immersiveTrackTitle"), "activated")
                settle()
                assert find("mediaMenu").property("opened")
                QMetaObject.invokeMethod(find("mediaMenu"), "close")
                assert (player.currentTrack, player.position, player.playing) == before
                # The title and the artwork's right-click are the stage's only ways into the song menu.
                stage = find("expandedPlayer")
                assert not [item for item in visual_items(stage) if item.property("iconName") == "more" and item.isVisible()]
                # The stage is filled with the artwork tint, and its text stays readable on it.
                background = find("immersiveBackground")
                settle_tint = time.monotonic() + 2
                while background.property("color") != QColor(theme.artTint) and time.monotonic() < settle_tint:
                    QTest.qWait(20)
                assert background.property("color") == QColor(theme.artTint)
                for name in ("immersiveTrackTitle", "immersiveAlbum"):
                    assert ThemeState._contrast(find(name).property("color").name(), theme.artTint) >= 4.5, name
                album = find("immersiveAlbum")
                QMetaObject.invokeMethod(album, "activated")
                settle()
                assert not shell.expanded and view.route == "album"
                shell.setExpanded(True)
                settle()
                artist = next(item for item in visual_items(window.contentItem()) if item.objectName() == "immersiveArtist-0")
                QMetaObject.invokeMethod(artist, "activated")
                settle()
                assert not shell.expanded and view.route == "artist"
                shell.setExpanded(True)
                settle()
                QTest.keyClick(window, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
                settle()
                field = find("searchField")
                assert not shell.expanded and field.hasActiveFocus() and field.isVisible()
                state = (player.playing, player.position, player.repeat, player.shuffled, shell.volume, shell.expanded)
                for key in (Qt.Key.Key_Space, Qt.Key.Key_F, Qt.Key.Key_M, Qt.Key.Key_R, Qt.Key.Key_S, Qt.Key.Key_Minus):
                    QTest.keyClick(window, key)
                assert (player.playing, player.position, player.repeat, player.shuffled, shell.volume, shell.expanded) == state
                assert not engine.property("qmlWarnings"), engine.property("qmlWarnings")
                passed.append(True)
            except Exception:
                traceback.print_exc()
            finally:
                window.close()
                QGuiApplication.instance().exit(0 if passed else 1)

        QTimer.singleShot(250, verify)
        QTimer.singleShot(45000, window.close)
        return engine

    app.load_window = load
    with tempfile.TemporaryDirectory(prefix="youtube-music-player-") as folder:
        result = app.main(["--fixture", "--data-dir", folder])
    app.load_window = original
    assert result == 0 and passed
    print("Immersive artwork, shared docks, browse/scroll/focus preservation and shortcut isolation passed.")


if __name__ == "__main__":
    main()
