"""Measure shell readiness, visible input response and animated long-list scrolling.

With --click-audio it measures click-to-audio instead (see click_audio.py): the Next song,
a hovered song, a hovered album card (fixture only) and a cold click. Fixture runs stream a local silent file; --account-data-dir
runs the real resolvers against a signed-in copy of the app data and reports only timings.
"""

import argparse
import json
import math
import os
from pathlib import Path
import statistics
import tempfile
import time
import traceback

STARTED = float(os.environ.get("NATIVE_BENCHMARK_STARTED", time.monotonic()))

from PySide6.QtCore import QObject, QTimer, Qt, QUrl
from PySide6.QtGui import QColor, QGuiApplication, QImage
from PySide6.QtQml import QQmlComponent
from PySide6.QtTest import QTest

from tubify import app

import click_audio


def p95(values):
    return sorted(values)[max(0, math.ceil(len(values) * .95) - 1)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--launch-only", action="store_true")
    parser.add_argument("--onscreen", action="store_true")
    parser.add_argument("--click-audio", action="store_true", help="Measure click-to-audio instead of scrolling and input")
    parser.add_argument("--samples", type=int, default=10, help="Click-to-audio samples per case")
    parser.add_argument("--resolve-ms", type=int, default=0, help="Fixture resolve delay; real extraction is only in account runs")
    parser.add_argument("--audio-output", default="null", help="libmpv audio output, such as null or pulse")
    parser.add_argument("--account-data-dir", type=Path, help="A disposable signed-in copy of the app data; its queue is replaced")
    args = parser.parse_args()
    if args.account_data_dir and not args.click_audio:
        parser.error("--account-data-dir is only for --click-audio")
    if not args.onscreen and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
        parser.error("Set QT_QPA_PLATFORM=offscreen, or explicitly choose --onscreen for a desktop run")
    original = app.load_window
    report, passed = {}, []
    with tempfile.TemporaryDirectory(prefix="native-interaction-") as directory:
        root = Path(directory)
        artwork = []
        for index in range(60):
            image = QImage(160, 160, QImage.Format.Format_RGB32)
            image.fill(QColor.fromHsv(index * 6, 150, 180))
            image.save(str(root / (str(index) + ".png")))
            artwork.append((root / (str(index) + ".png")).as_uri())

        def load(*values, **kwargs):
            engine = original(*values, **kwargs)
            window = engine.rootObjects()[0]
            shell, player, view, browse, library = values[0], values[2], values[3], values[5], values[9]
            if args.account_data_dir:
                from tubify.playback.audio import Audio
                player.audio_factory = lambda **options: Audio(output=args.audio_output, **options)
            state = {"done": False, "first_frame": False, "input_start": None, "input_values": [], "animation": None}

            def finish(success):
                if state["done"]:
                    return
                state["done"] = True
                success = success and not engine.property("qmlWarnings")
                report.update(platform=QGuiApplication.platformName(), renderer=str(window.rendererInterface().graphicsApi()), client_size=[window.width(), window.height()], passed=success, qml_clean=not engine.property("qmlWarnings"))
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps(report, indent=2))
                if success:
                    passed.append(True)
                window.close()
                QGuiApplication.instance().exit(0 if success else 1)

            def frame():
                if not state["first_frame"]:
                    state["first_frame"] = True
                    report["shell_ms"] = round((time.monotonic() - STARTED) * 1000, 3)
                    if args.launch_only:
                        QTimer.singleShot(0, lambda: finish(True))
                    else:
                        window.frameSwapped.disconnect(frame)
                if state["input_start"] is not None:
                    state["input_values"].append((time.monotonic() - state["input_start"]) * 1000)
                    state["input_start"] = None
                    if len(state["input_values"]) < 20:
                        QTimer.singleShot(40, input_once)
                    else:
                        report["local_input_p95_ms"] = round(p95(state["input_values"]), 3)
                        report["local_input_max_ms"] = round(max(state["input_values"]), 3)
                        QTimer.singleShot(0, lambda: finish(True))

            def input_once():
                try:
                    old = shell.volume
                    state["input_start"] = time.monotonic()
                    QTest.keyClick(window, Qt.Key.Key_M)
                    assert shell.volume != old, "Mute shortcut did not update the visible control"
                    window.update()
                except Exception:
                    traceback.print_exc()
                    finish(False)

            def scroll_finished():
                animation = state["animation"]
                if animation.property("running"):
                    return
                try:
                    times = animation.property("samples").toVariant()
                    assert len(times) >= 100
                    report.update(scroll_frames=len(times), scroll_p95_frame_ms=round(p95(times), 3), scroll_median_frame_ms=round(statistics.median(times), 3), scroll_mean_fps=round(1000 / statistics.mean(times), 2), list_songs=10000)
                    window.frameSwapped.connect(frame)
                    QTimer.singleShot(100, input_once)
                except Exception:
                    traceback.print_exc()
                    finish(False)

            def measure_click_audio():
                server, albums = None, ()
                try:
                    if args.account_data_dir:
                        # Clicks find warm resolve workers, as they would after the app settles.
                        ready = lambda: all(worker is None or worker.ready() for worker in (player.worker, player.prefetch_worker))
                        deadline = time.monotonic() + 60
                        while not ready() and time.monotonic() < deadline:
                            QTest.qWait(50)
                        # Skip the restored song and the ones a restore may already have prefetched.
                        tracks = [entry["track"] for entry in player.queue.entries[6:] if entry["track"].get("available", True) is not False]
                        tracks = list({track.get("videoId"): track for track in tracks if track.get("videoId")}.values())
                        report.update(click_audio_content="Real-account streaming from the restored queue; timings only", click_audio_extraction="real")
                    else:
                        server = click_audio.SilentHttps()
                        click_audio.use_fixture_resolvers(player, server.url, args.resolve_ms, args.audio_output)
                        tracks = click_audio.fixture_tracks(4 * args.samples + 1)
                        albums = click_audio.use_fixture_pages(browse, tracks[3 * args.samples + 1:], args.resolve_ms)
                        report.update(click_audio_content="Fixture: silent WAV over local HTTPS through two in-process resolve lanes and a fixture pages lane", click_audio_extraction="none; fixture resolve and page delay " + str(args.resolve_ms) + " ms")
                    report.update(click_audio_output=args.audio_output, **click_audio.ClickAudio(player, browse).run(tracks, args.samples, albums))
                    failures = sum(report["click_audio_failures"].values())
                    QTimer.singleShot(0, lambda: finish(failures == 0))
                except Exception:
                    traceback.print_exc()
                    finish(False)
                finally:
                    if server:
                        server.close()

            def scroll():
                try:
                    shell.navigate("Library")
                    library.select("Songs")
                    view.showLocal("library_songs", {"items": [{"kind": "song", "videoId": "fixture0001", "title": "Scrolling fixture " + str(index), "thumbnail": artwork[index % len(artwork)]} for index in range(10000)], "cursor": None})
                    QTest.qWait(200)
                    listing = window.findChild(QObject, "librarySongs")
                    assert listing and listing.property("count") == 10000
                    component = QQmlComponent(engine)
                    component.setData(b'''import QtQuick
FrameAnimation {
    property var target
    property var samples: []
    onTriggered: {
        target.contentY += 650 * frameTime
        if (currentFrame > 5) samples.push(frameTime * 1000)
        if (elapsedTime >= 5) running = false
    }
}''', QUrl())
                    animation = component.createWithInitialProperties({"target": listing}, engine.contextForObject(listing))
                    assert animation, component.errors()
                    animation.setParent(listing)
                    state["animation"] = animation
                    animation.runningChanged.connect(scroll_finished)
                    animation.setProperty("running", True)
                except Exception:
                    traceback.print_exc()
                    finish(False)

            window.frameSwapped.connect(frame)
            QTimer.singleShot(0, window.update)
            if args.click_audio:
                QTimer.singleShot(300, measure_click_audio)
            elif not args.launch_only:
                QTimer.singleShot(300, scroll)
            QTimer.singleShot(20000 + (args.samples * 4 * 70000 if args.click_audio else 0), lambda: finish(False))
            return engine

        app.load_window = load
        result = app.main(["--data-dir", str(args.account_data_dir)] if args.account_data_dir else ["--fixture", "--data-dir", str(root)])
        app.load_window = original
        assert result == 0 and passed
    print(json.dumps(report))


if __name__ == "__main__":
    main()
