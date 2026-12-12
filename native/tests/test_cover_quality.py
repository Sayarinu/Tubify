"""Exercise actual QML source choice and physical decoding in isolated Qt apps."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("scale", [1, 1.5, 2])
@pytest.mark.parametrize("ui_scale", [80, 100, 150])
def test_large_cover_uses_upgraded_source_at_display_pixel_ratio(tmp_path, scale, ui_scale):
    script = r'''
import math
from pathlib import Path
import sys
import time
from PySide6.QtCore import QObject, QUrl, Slot
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest
from tubify.downloads.download_view import DownloadView
from tubify.theme import ThemeState
from tubify.shell import ShellController
from tubify.app import PACKAGE
app = QGuiApplication([])
root = Path(sys.argv[1])
for size in (60, 1200):
    image = QImage(size, size, QImage.Format.Format_RGB32)
    image.fill(0xFFCC3344)
    assert image.save(str(root / (str(size) + '.png')))
small, large = [(root / (str(size) + '.png')).as_uri() for size in (60, 1200)]
class RecordingDownloads(DownloadView):
    calls = []
    @Slot("QVariantMap", int, bool)
    def ensureArtwork(self, media, pixels, retry):
        self.calls.append((media, pixels))
downloads = RecordingDownloads(root, fixture=True)
downloads._artwork['abcdefghijk'] = small
downloads._large_artwork['abcdefghijk'] = {'url': large, 'width': 1200, 'height': 1200}
theme = ThemeState(root / 'theme.ini')
shell = ShellController(root / 'shell.ini')
shell.setUiScale(int(sys.argv[3]))
physical_scale = float(sys.argv[2]) * shell.uiScaleFactor
engine = QQmlApplicationEngine()
engine.rootContext().setContextProperty('appState', shell)
engine.rootContext().setContextProperty('downloadsState', downloads)
engine.rootContext().setContextProperty('themeState', theme)
engine.rootContext().setContextProperty('smallCover', small)
engine.loadData(b'import QtQuick\nimport QtQuick.Controls\nimport "."\nApplicationWindow { visible: true; width: 1000; height: 1000; Cover { scale: appState.uiScaleFactor; transformOrigin: Item.TopLeft; objectName: "largeCover"; width: 300; height: 300; largeArtwork: true; mediaKey: "abcdefghijk"; source: smallCover; media: ({videoId: "abcdefghijk"}) } }', QUrl.fromLocalFile(str(PACKAGE / 'qml' / 'components' / 'test.qml')))
window = engine.rootObjects()[0]
cover = window.findChild(QObject, 'largeCover')
art = cover.findChild(QObject, 'coverArtwork')
def wait_until(predicate, description):
    deadline = time.monotonic() + 2
    while not predicate() and time.monotonic() < deadline:
        QTest.qWait(10)
    assert predicate(), description
for size in (300, 600):
    cover.setProperty('width', size)
    cover.setProperty('height', size)
    wait_until(lambda: cover.property('ready'), 'Cover image did not become ready')
    assert art.property('source').toString() == large
    assert art.property('sourceSize').width() == math.ceil(size * float(sys.argv[2]) * shell.uiScaleFactor)
    assert cover.property('ready')
    def painted():
        frame = window.grabWindow()
        if frame.isNull():
            return False
        center = frame.pixelColor(round(size * physical_scale / 2), round(size * physical_scale / 2))
        return center.red() > 180 and center.green() < 80
    wait_until(painted, 'Ready cover did not paint its decoded pixels')
cover.setProperty('mediaKey', 'lmnopqrstuv')
cover.setProperty('media', {'videoId': 'lmnopqrstuv'})
downloads._artwork['lmnopqrstuv'] = (root / 'missing.png').as_uri()
downloads.changed.emit()
wait_until(lambda: cover.property('failedSource').endswith('missing.png'), 'Missing thumbnail did not report failure')
downloads._large_artwork['lmnopqrstuv'] = {'url': large, 'width': 1200, 'height': 1200}
downloads.changed.emit()
wait_until(lambda: art.property('source').toString() == large and cover.property('ready'), 'Large image did not replace failed thumbnail')
cover.setProperty('visible', False)
downloads.calls.clear()
cover.setProperty('width', 400)
QTest.qWait(180)
assert not downloads.calls
cover.setProperty('visible', True)
# QML timers advance with render frames; a 30ms margin above the debounce is
# unreliable on macOS CI. Wait for the request, then check its exact resolution.
wait_until(lambda: bool(downloads.calls), 'Visible Cover did not request an artwork upgrade')
assert downloads.calls[-1][1] == math.ceil(600 * float(sys.argv[2]) * shell.uiScaleFactor), downloads.calls
window.close()
engine.deleteLater()
downloads.close()
'''
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software", "QT_SCALE_FACTOR": str(scale), "PYTHONPATH": str(Path(__file__).parents[1] / "src")}
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path), str(scale), str(ui_scale)], env=env, capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("backend", ["software", ""])
def test_large_cover_shows_small_thumbnail_until_the_large_image_arrives(tmp_path, backend):
    script = r'''
import faulthandler
import sys
# Report where the child is stuck instead of being killed silently by the timeout.
faulthandler.dump_traceback_later(20, exit=True)
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import socketserver
import threading
import time
from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest
from tubify.downloads.download_view import DownloadView
from tubify.theme import ThemeState
from tubify.shell import ShellController
from tubify.app import PACKAGE
app = QGuiApplication([])
root = Path(sys.argv[1])
for name, size, color in (("small", 60, 0xFFCC2222), ("large", 1200, 0xFF22CC22)):
    image = QImage(size, size, QImage.Format.Format_RGB32)
    image.fill(color)
    assert image.save(str(root / (name + ".png")))
small = (root / "small.png").as_uri()
wide = QImage(640, 360, QImage.Format.Format_RGB32)
wide.fill(0xFF2222CC)
assert wide.save(str(root / "wide.png"))
release = threading.Event()
started = threading.Event()
class Slow(BaseHTTPRequestHandler):
    def do_GET(self):
        started.set()
        release.wait(10)
        body = (root / "large.png").read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *args):
        pass
class LoopbackServer(ThreadingHTTPServer):
    # HTTPServer.server_bind resolves the host's FQDN, which can block for many
    # seconds on macOS runners; a loopback fixture needs no name.
    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "127.0.0.1", self.server_address[1]
server = LoopbackServer(("127.0.0.1", 0), Slow)
threading.Thread(target=server.serve_forever, daemon=True).start()
large = "http://127.0.0.1:%d/large.png" % server.server_port
downloads = DownloadView(root, fixture=True)
downloads._large_artwork["abcdefghijk"] = {"url": large, "width": 1200, "height": 1200}
theme = ThemeState(root / "theme.ini")
shell = ShellController(root / "shell.ini")
engine = QQmlApplicationEngine()
engine.rootContext().setContextProperty("appState", shell)
engine.rootContext().setContextProperty("downloadsState", downloads)
engine.rootContext().setContextProperty("themeState", theme)
engine.rootContext().setContextProperty("smallCover", small)
engine.loadData(b'import QtQuick\nimport QtQuick.Controls\nimport "."\nApplicationWindow { visible: true; width: 400; height: 400; Cover { objectName: "largeCover"; width: 300; height: 300; largeArtwork: true; mediaKey: "abcdefghijk"; source: smallCover; media: ({videoId: "abcdefghijk", thumbnail: smallCover}) } }', QUrl.fromLocalFile(str(PACKAGE / "qml" / "components" / "test.qml")))
window = engine.rootObjects()[0]
cover = window.findChild(QObject, "largeCover")
def wait_until(predicate, description, seconds=3):
    deadline = time.monotonic() + seconds
    while not predicate() and time.monotonic() < deadline:
        QTest.qWait(10)
    assert predicate(), description
def center():
    frame = window.grabWindow()
    return None if frame.isNull() else frame.pixelColor(150, 150)
def red():
    color = center()
    return color is not None and color.red() > 180 and color.green() < 80
def green():
    color = center()
    return color is not None and color.green() > 180 and color.red() < 80
wait_until(red, "The cached small thumbnail did not show while the large image loaded")
assert not cover.property("ready")
release.set()
wait_until(lambda: cover.property("ready") and green(), "The large image did not replace the thumbnail")

downloads._large_artwork["abcdefghijk"] = {"url": (root / "wide.png").as_uri()}
downloads._artwork_changed()
wait_until(lambda: cover.property("artworkAspect") > 1.7, "Wide artwork did not load")
release.clear()
started.clear()
downloads._large_artwork["abcdefghijk"] = {"url": large + "?upgrade"}
downloads._artwork_changed()
wait_until(started.is_set, "Artwork upgrade did not start")
QTest.qWait(100)
assert cover.property("artworkAspect") > 1.7, "Square preview replaced the retained wide artwork's shape"
release.set()
wait_until(lambda: cover.property("artworkAspect") == 1 and green(), "The upgrade did not replace the wide image")
window.close()
engine.deleteLater()
downloads.close()
server.shutdown()
server.server_close()
'''
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": str(Path(__file__).parents[1] / "src")}
    if backend:
        env["QT_QUICK_BACKEND"] = backend
    else:
        env.pop("QT_QUICK_BACKEND", None)
    try:
        result = subprocess.run([sys.executable, "-c", script, str(tmp_path)], env=env, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired as error:
        raise AssertionError(f"Cover test hung; stderr so far: {error.stderr!r}") from None
    assert result.returncode == 0, result.stderr


def test_artwork_rounds_corners_without_layers_or_mask_images():
    components = Path(__file__).parents[1] / "src" / "tubify" / "qml" / "components"
    for name in ("Cover.qml", "RoundedImage.qml"):
        source = (components / name).read_text(encoding="utf-8")
        assert "layer." not in source and "MultiEffect" not in source and "image/svg" not in source, name
    # The GPU path loads compiled shaders; each needs its committed source beside it.
    for stage in ("vert", "frag"):
        assert (components / "shaders" / f"rounded_image.{stage}").is_file()
        assert (components / "shaders" / f"rounded_image.{stage}.qsb").stat().st_size > 0


def test_small_google_artwork_is_asked_for_at_the_size_the_cover_shows(tmp_path):
    script = r'''
import sys
from pathlib import Path
from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from tubify.downloads.download_view import DownloadView
from tubify.theme import ThemeState
from tubify.shell import ShellController
from tubify.app import PACKAGE
app = QGuiApplication([])
root = Path(sys.argv[1])
shell, downloads, theme = ShellController(root / 'shell.ini'), DownloadView(root, fixture=True), ThemeState(root / 'theme.ini')
engine = QQmlApplicationEngine()
engine.rootContext().setContextProperty('appState', shell)
engine.rootContext().setContextProperty('downloadsState', downloads)
engine.rootContext().setContextProperty('themeState', theme)
engine.loadData(b'import QtQuick\nimport QtQuick.Window\nimport "."\nWindow { visible: true; width: 600; height: 600; Cover { objectName: "card"; width: 250; height: 250 } }', QUrl.fromLocalFile(str(PACKAGE / 'qml' / 'components' / 'test.qml')))
window = engine.rootObjects()[0]
cover = window.findChild(QObject, 'card')
art = cover.findChild(QObject, 'coverArtwork')
stem = 'https://yt3.googleusercontent.com/abc'
cases = [
    (stem + '=w120-h120-l90-rj', stem + '=w256-h256-l90-rj'),
    (stem + '=w226-h226-p-l90-rj', stem + '=w256-h256-l90-rj'),
    (stem + '=s88', stem + '=w256-h256-l90-rj'),
    (stem + '=w544-h544-l90-rj', stem + '=w544-h544-l90-rj'),
    (stem + '=w540-h225-p-l90-rj', stem + '=w540-h225-p-l90-rj'),
    ('https://i.ytimg.com/vi/abc/hqdefault.jpg', 'https://i.ytimg.com/vi/abc/hqdefault.jpg'),
]
for given, expected in cases:
    cover.setProperty('source', given)
    assert art.property('source').toString() == expected, (given, art.property('source').toString())
cover.setProperty('source', stem + '=w120-h120-l90-rj')
cover.setProperty('failedSource', stem + '=w256-h256-l90-rj')
assert art.property('source').toString() == stem + '=w120-h120-l90-rj'
print('ok')
'''
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software", "QT_SCALE_FACTOR": "1", "PYTHONPATH": str(Path(__file__).parents[1] / "src")}
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path)], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0 and "ok" in result.stdout, result.stdout + result.stderr


def test_cover_stops_when_every_artwork_address_fails(tmp_path):
    script = r'''
from pathlib import Path
import sys
from PySide6.QtCore import QObject, QUrl, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest
from tubify.downloads.download_view import DownloadView
from tubify.theme import ThemeState
from tubify.shell import ShellController
from tubify.app import PACKAGE
app = QGuiApplication([])
root = Path(sys.argv[1])
class QuietDownloads(DownloadView):
    @Slot("QVariantMap", int, bool)
    def ensureArtwork(self, media, pixels, retry):
        pass
downloads = QuietDownloads(root, fixture=True)
downloads._artwork['abcdefghijk'] = (root / 'missing-small.png').as_uri()
downloads._large_artwork['abcdefghijk'] = {'url': (root / 'missing-large.png').as_uri(), 'width': 1200, 'height': 1200}
engine = QQmlApplicationEngine()
shell, theme = ShellController(root / 'shell.ini'), ThemeState(root / 'theme.ini')
engine.rootContext().setContextProperty('appState', shell)
engine.rootContext().setContextProperty('downloadsState', downloads)
engine.rootContext().setContextProperty('themeState', theme)
engine.loadData(b'import QtQuick\nimport QtQuick.Window\nimport "."\nWindow { visible: true; width: 400; height: 400; Cover { objectName: "cover"; width: 300; height: 300; largeArtwork: true; mediaKey: "abcdefghijk"; media: ({videoId: "abcdefghijk"}) } }', QUrl.fromLocalFile(str(PACKAGE / 'qml' / 'components' / 'test.qml')))
window = engine.rootObjects()[0]
art = window.findChild(QObject, 'cover').findChild(QObject, 'coverArtwork')
tried = []
art.sourceChanged.connect(lambda: tried.append(art.property('source').toString()))
QTest.qWait(1000)
assert len(tried) <= 3, (len(tried), tried[:6])
print('ok')
'''
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software", "QT_SCALE_FACTOR": "1", "PYTHONPATH": str(Path(__file__).parents[1] / "src")}
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path)], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0 and "ok" in result.stdout, result.stdout + result.stderr[-2000:]


def test_artwork_takes_its_own_shape_inside_the_cover_box(tmp_path):
    script = r'''
from pathlib import Path
import sys
import time
from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest
from tubify.downloads.download_view import DownloadView
from tubify.theme import ThemeState
from tubify.shell import ShellController
from tubify.app import PACKAGE
app = QGuiApplication([])
root = Path(sys.argv[1])
image = QImage(1280, 720, QImage.Format.Format_RGB32)
image.fill(0xFF2A6F97)
assert image.save(str(root / 'wide.png'))
downloads = DownloadView(root, fixture=True)
shell, theme = ShellController(root / 'shell.ini'), ThemeState(root / 'theme.ini')
engine = QQmlApplicationEngine()
engine.rootContext().setContextProperty('appState', shell)
engine.rootContext().setContextProperty('downloadsState', downloads)
engine.rootContext().setContextProperty('themeState', theme)
engine.rootContext().setContextProperty('wideArt', (root / 'wide.png').as_uri())
engine.loadData(b'import QtQuick\nimport QtQuick.Window\nimport "."\nWindow { visible: true; width: 700; height: 400; Cover { objectName: "card"; width: 320; height: 320; source: wideArt; verticalAlignment: Qt.AlignBottom; horizontalAlignment: Qt.AlignLeft; Rectangle { objectName: "overlay"; anchors.fill: parent } } Cover { objectName: "round"; x: 340; width: 320; height: 320; radius: 160; source: wideArt } }', QUrl.fromLocalFile(str(PACKAGE / 'qml' / 'components' / 'test.qml')))
window = engine.rootObjects()[0]
card, round_cover = window.findChild(QObject, 'card'), window.findChild(QObject, 'round')
deadline = time.monotonic() + 3
while abs(card.property('artworkAspect') - 16 / 9) > 0.01 and time.monotonic() < deadline:
    QTest.qWait(10)
frame = card.findChild(QObject, 'coverFrame')
geometry = [round(frame.property(name)) for name in ('x', 'y', 'width', 'height')]
assert geometry == [0, 140, 320, 180], geometry
overlay = card.findChild(QObject, 'overlay')
assert round(overlay.property('height')) == 180, overlay.property('height')
round_frame = round_cover.findChild(QObject, 'coverFrame')
assert [round(round_frame.property(name)) for name in ('width', 'height')] == [320, 320]
print('ok')
'''
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software", "QT_SCALE_FACTOR": "1", "PYTHONPATH": str(Path(__file__).parents[1] / "src")}
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path)], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0 and "ok" in result.stdout, result.stdout + result.stderr[-2000:]


@pytest.mark.parametrize("scale, image_size, box", [("1.5", (2048, 1999), (1000, 600)), ("1.25", (1080, 1350), (853, 517))])
def test_full_screen_cover_settles_on_one_shape(tmp_path, scale, image_size, box):
    # Sized like the full-screen cover: the box follows the decoded shape and the decode follows the box.
    script = r'''
from pathlib import Path
import sys
from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest
from tubify.downloads.download_view import DownloadView
from tubify.theme import ThemeState
from tubify.shell import ShellController
from tubify.app import PACKAGE
app = QGuiApplication([])
root = Path(sys.argv[1])
image_width, image_height, box_width, box_height = map(int, sys.argv[2:6])
image = QImage(image_width, image_height, QImage.Format.Format_RGB32)
image.fill(0xFF2A6F97)
assert image.save(str(root / 'art.png'))
downloads = DownloadView(root, fixture=True)
shell, theme = ShellController(root / 'shell.ini'), ThemeState(root / 'theme.ini')
engine = QQmlApplicationEngine()
engine.rootContext().setContextProperty('appState', shell)
engine.rootContext().setContextProperty('downloadsState', downloads)
engine.rootContext().setContextProperty('themeState', theme)
engine.rootContext().setContextProperty('art', (root / 'art.png').as_uri())
engine.loadData(('import QtQuick\nimport QtQuick.Window\nimport "."\nWindow { visible: true; width: 1400; height: 800; Cover { objectName: "cover"; property int changes: 0; onArtworkAspectChanged: changes++; width: Math.min(%d, %d * artworkAspect); height: width / artworkAspect; source: art } }' % (box_width, box_height)).encode(), QUrl.fromLocalFile(str(PACKAGE / 'qml' / 'components' / 'test.qml')))
window = engine.rootObjects()[0]
cover = window.findChild(QObject, 'cover')
QTest.qWait(1500)
settled = cover.property('changes')
QTest.qWait(1500)
assert cover.property('changes') == settled, (settled, cover.property('changes'))
assert abs(cover.property('artworkAspect') - image_width / image_height) < 0.01, cover.property('artworkAspect')
print('ok')
'''
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software", "QT_SCALE_FACTOR": scale, "PYTHONPATH": str(Path(__file__).parents[1] / "src")}
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path), *map(str, image_size + box)], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0 and "ok" in result.stdout, result.stdout + result.stderr[-2000:]
