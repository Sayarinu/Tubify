"""Layout matrix for smoke_visual.py --matrix ci|full.

Each pixel density needs its own process, since Qt reads QT_SCALE_FACTOR only at start-up.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import traceback
from typing import NamedTuple

from PySide6.QtCore import QObject, QMetaObject, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QImage
from PySide6.QtQml import QQmlExpression
from PySide6.QtTest import QTest

from tubify import app
from tubify.shell import first_launch_geometry


class Panel(NamedTuple):
    name: str
    side_panel: str
    expanded: bool


class Screen(NamedTuple):
    available: tuple
    density: float


SIZES = [(920, 620), (1280, 720), (1280, 820), (1366, 768), (1440, 900), (1470, 956), (1512, 982), (1536, 864),
         (1600, 900), (1920, 1080), (960, 1080), (2560, 1440), (3440, 1440)]
LAYOUT_DENSITY = 1.0
DENSITIES = [LAYOUT_DENSITY, 1.25, 1.5, 2.0]
SCALES = [80, 100, 150]
NO_PANEL = Panel("", "", False)
QUEUE = Panel("queue", "Queue", False)
PANELS = [NO_PANEL, QUEUE, Panel("lyrics", "Lyrics", False), Panel("immersive", "Queue", True)]
PANEL_SCREENS = {"home", "library", "album", "search"}
CI_SIZES = {"rail": (920, 620), "regular": (1280, 820), "wide": (1600, 900), "extra_wide": (2560, 1440)}
CI_SCALED = ((1920, 1080), 150)
TASK_BAR_HEIGHT = 40
FIRST_LAUNCH_SCREENS = [Screen((1366, 768), 1.0), Screen((1920, 1080), 1.0), Screen((2560, 1440), 1.0),
                        Screen((2560, 1440), 1.5)]  # 3840x2160 at 150%
OVERSIZED_ART = 1200
FADE_IN_MS = 200
ELIDE_NONE = Qt.TextElideMode.ElideNone.value
# A custom theme at the edges of what the colour editor accepts: pure primaries, a light
# background with a saturated surface, and text roles close to their backgrounds.
EXTREME_THEME = {"background": "#FFFFFF", "surface": "#FFFF00", "hover": "#00FFFF", "foreground": "#000000",
                 "secondary": "#FF00FF", "border": "#000000", "accent": "#00FF00", "accentHover": "#0000FF",
                 "onAccent": "#FFFFFF", "selected": "#FF0000", "muted": "#EEEEEE", "error": "#FF8800"}


def apply_theme(theme_state, theme):
    if theme == "extreme":
        theme_state.createCustomTheme("Extreme")
        for role, colour in EXTREME_THEME.items():
            theme_state.setColor(role, colour)
    elif theme:
        theme_state.selectTheme(theme)
        assert theme_state.activeThemeId == theme, theme


def plan(matrix, density):
    if matrix == "ci":
        return [(size, 100, panel) for size in CI_SIZES.values() for panel in (NO_PANEL, QUEUE)] + [(*CI_SCALED, NO_PANEL)]
    if density == LAYOUT_DENSITY:
        return [(size, scale, panel) for scale in SCALES for size in SIZES for panel in PANELS]
    return [(size, 100, NO_PANEL) for size in SIZES]


def densities(matrix):
    return [LAYOUT_DENSITY] if matrix == "ci" else DENSITIES


def items(item):
    yield item
    for child in item.childItems():
        yield from items(child)


def scene(item):
    return item.mapRectToScene(item.boundingRect())


def shown(item):
    if not item.isVisible():
        return False
    opacity = 1.0
    while item is not None:
        opacity *= item.opacity()
        item = item.parentItem()
    return opacity > 0.05


def clip_rect(item, window_rect):
    area = QRectF(window_rect)
    parent = item.parentItem()
    while parent is not None:
        if parent.clip():
            area = area.intersected(scene(parent))
        parent = parent.parentItem()
    return area


def enums(engine, item, *names):
    """PySide6 has no converter for Qt Quick's enum properties, so QML reads them as numbers."""
    expression = QQmlExpression(engine.rootContext(), item, "[" + ", ".join(names) + "].join()")
    return [int(value) for value in expression.evaluate()[0].split(",")]


def painted(text, modes):
    elide, _, horizontal, vertical = modes
    width, height = min(text.property("contentWidth"), text.width()) if elide != ELIDE_NONE else text.property("contentWidth"), text.property("contentHeight")
    x = text.width() - width if horizontal & Qt.AlignmentFlag.AlignRight.value else (text.width() - width) / 2 if horizontal & Qt.AlignmentFlag.AlignHCenter.value else 0
    y = text.height() - height if vertical & Qt.AlignmentFlag.AlignBottom.value else (text.height() - height) / 2 if vertical & Qt.AlignmentFlag.AlignVCenter.value else 0
    return text.mapRectToScene(QRectF(x, y, width, height))


def popup_of(item):
    while item is not None:
        if item.inherits("QQuickPopupItem"):
            return item
        item = item.parentItem()
    return None


def under(item, ancestor):
    while item is not None:
        if item is ancestor:
            return True
        item = item.parentItem()
    return False


def horizontal_view(engine, item):
    if item.inherits("QQuickListView"):
        return enums(engine, item, "orientation") == [1]
    return item.inherits("QQuickGridView") and enums(engine, item, "flow") == [1]


def inside_shelf(engine, item):
    parent = item.parentItem()
    while parent is not None and not (parent.clip() and horizontal_view(engine, parent)):
        parent = parent.parentItem()
    return parent is not None


def is_vector(source):
    return source.endswith(".svg") or source.startswith("data:image/svg") or source.startswith("qrc:")


def decoded_size(image):
    if is_vector(image.property("source").toString()):
        size = image.property("sourceSize")
        return size.width(), size.height()
    return image.property("implicitWidth"), image.property("implicitHeight")


def overlaps(boxes, margin):
    for index, (first, first_box, first_name) in enumerate(boxes):
        for second, second_box, second_name in boxes[index + 1:]:
            overlap = first_box.intersected(second_box)
            if overlap.width() > margin and overlap.height() > margin and not under(first, second) and not under(second, first):
                yield first_name, second_name


def check_text(engine, window_rect, everything, active_popup):
    problems, texts = [], []
    # The page runs behind the floating player bar, so text the bar covers is hidden, not overlapping.
    bar = next((item for item in everything if item.objectName() == "playerBar"), None)
    bar_box = scene(bar) if bar is not None else QRectF()
    for text in everything:
        if not text.inherits("QQuickText") or not text.property("text") or popup_of(text) is not active_popup:
            continue
        modes = enums(engine, text, "elide", "wrapMode", "horizontalAlignment", "verticalAlignment")
        box = painted(text, modes)
        area = clip_rect(text, window_rect)
        visible = box.intersected(area)
        if bar is not None and not under(text, bar) and visible.intersects(bar_box):
            visible.setBottom(bar_box.top())
        if visible.isEmpty() or visible.height() <= 0 or box.width() < 1:
            continue
        name = text.objectName() or repr(text.property("text"))[:40]
        if modes[0] == ELIDE_NONE and not modes[1] and text.property("contentWidth") > text.width() + 1 and text.width() > 0:
            problems.append(f"text overflows its box: {name} ({text.property('contentWidth'):.0f} > {text.width():.0f})")
        cut = box.left() < area.left() - 1 or box.right() > area.right() + 1
        if cut and visible.width() > 0 and not inside_shelf(engine, text):
            problems.append(f"text cut off sideways: {name}")
        texts.append((text, visible, name))
    problems += [f"text overlaps: {first} / {second}" for first, second in overlaps(texts, 2)]
    return problems


def check_horizontal_scrolling(engine, everything):
    problems = []
    for view in everything:
        if view.inherits("QQuickFlickable") and not horizontal_view(engine, view) and view.width() > 0:
            if view.property("contentWidth") > view.width() + 1 and enums(engine, view, "flickableDirection") != [2]:
                problems.append(f"horizontal scrolling: {view.objectName() or view.metaObject().className()} ({view.property('contentWidth'):.0f} > {view.width():.0f})")
        if view.inherits("QQuickScrollBar") and enums(engine, view, "orientation") == [1] and view.property("size") < 0.999:
            problems.append(f"horizontal scrollbar: {view.objectName() or view.parentItem().objectName()}")
    return problems


def is_card(item):
    return item.metaObject().className().startswith("MediaCard") and shown(item)


def check_cards(engine, everything, active_popup):
    problems = []
    for view in everything:
        if horizontal_view(engine, view) and popup_of(view) is active_popup:
            box = scene(view)
            cards = [scene(card) for card in items(view) if card is not view and is_card(card)]
            visible = [card for card in cards if card.right() > box.left() + 1 and card.left() < box.right() - 1]
            cut = [card for card in visible if card.left() < box.left() - 0.5 or card.right() > box.right() + 0.5]
            if cut:
                problems.append(f"card cut off at a shelf edge: {view.parentItem().objectName() or view.objectName()} ({cut[0].left():.0f}-{cut[0].right():.0f} in {box.left():.0f}-{box.right():.0f})")
        elif view.inherits("QQuickGridView"):
            box = scene(view)
            if any(is_card(card) and scene(card).right() > box.right() + 0.5 for card in items(view)):
                problems.append(f"card past the grid's edge: {view.objectName()}")
    return problems


def check_player_bar(everything, active_popup):
    bar = next((item for item in everything if item.objectName() == "playerBar"), None)
    if bar is None or active_popup is not None:
        return []
    bounds = scene(bar).adjusted(-0.5, -0.5, 0.5, 0.5)
    label = lambda control: control.objectName() or control.property("tip") or control.metaObject().className()
    controls = [item for item in items(bar) if item is not bar and item.inherits("QQuickControl") and shown(item) and item.width() > 0]
    # The seek bar sits right above the bar, so it may reach up by its own height.
    allowed = lambda control: bounds.adjusted(0, -control.height(), 0, 0) if control.objectName() == "playbackSeek" else bounds
    problems = [f"player-bar control outside the bar: {label(control)}" for control in controls if not allowed(control).contains(scene(control))]
    buttons = [(control, scene(control), label(control)) for control in controls if control.inherits("QQuickAbstractButton")]
    return problems + [f"player-bar controls overlap: {first} / {second}" for first, second in overlaps(buttons, 1)]


def check_artwork_size(engine, root, density, active_popup):
    problems = []
    for image in items(root):
        cover = image.parentItem()
        if not image.inherits("QQuickImage") or cover is None or not shown(cover) or enums(engine, image, "status") != [1]:
            continue
        box = scene(image)
        if box.width() < 8 or box.height() < 8 or popup_of(image) is not active_popup:
            continue
        width, height = decoded_size(image)
        if width > 2 * box.width() * density + 2 and height > 2 * box.height() * density + 2:
            problems.append(f"artwork decoded too large: {cover.objectName() or cover.metaObject().className().split('_')[0]} ({width:.0f}x{height:.0f} for {box.width() * density:.0f}x{box.height() * density:.0f})")
    return problems


def check_header(everything, active_popup):
    """The header's controls span the page's content column, and search sits on its centre when there is room."""
    header = next((item for item in everything if item.objectName() == "mainHeader"), None)
    named = {item.objectName(): item for item in items(header) if shown(item)} if header is not None else {}
    page = next((item for item in everything if item.parentItem() is not None and item.parentItem().objectName() == "browseLoader"), None)
    margins = page.property("margins") if page is not None else None
    margins = margins.toVariant() if hasattr(margins, "toVariant") else margins
    if active_popup is not None or header is None or not isinstance(margins, dict):
        return []
    box = scene(page)
    scale = box.width() / page.width() if page.width() > 0 else 1
    left, right = box.left() + margins["left"] * scale, box.right() - margins["right"] * scale
    first = named.get("navigationToggle") or named["backButton"]
    problems = []
    if abs(scene(first).left() - left) > 1 or abs(scene(named["profileButton"]).right() - right) > 1:
        problems.append(f"header controls off the content column: {scene(first).left():.0f}-{scene(named['profileButton']).right():.0f} for {left:.0f}-{right:.0f}")
    search = named["searchField"]
    room = search.property("x") - search.property("start") > 0.5 and search.property("end") - search.property("x") - search.width() > 0.5
    centre = search.mapToScene(QPointF(search.width() / 2, 0)).x()
    if room and abs(centre - (left + right) / 2) > 1:
        problems.append(f"search off the content centre: {centre:.0f} for {(left + right) / 2:.0f}")
    return problems


def active_popup_of(everything):
    popups = [item for item in everything if item.inherits("QQuickPopupItem")]
    return popups[-1] if popups else None


def check_layout(engine, window, density):
    root = window.contentItem()
    window_rect = QRectF(0, 0, window.width(), window.height())
    everything = [item for item in items(root) if shown(item)]
    active_popup = active_popup_of(everything)
    problems = (check_text(engine, window_rect, everything, active_popup) + check_horizontal_scrolling(engine, everything)
                + check_cards(engine, everything, active_popup) + check_player_bar(everything, active_popup)
                + check_artwork_size(engine, root, density, active_popup) + check_header(everything, active_popup))
    return sorted(set(problems))


def largest_vertical_scroller(engine, window):
    everything = [item for item in items(window.contentItem()) if shown(item)]
    active_popup = active_popup_of(everything)
    views = [view for view in everything if view.inherits("QQuickFlickable") and popup_of(view) is active_popup and not horizontal_view(engine, view)
             and view.property("contentHeight") > view.height() + 1]
    return max(views, key=lambda view: view.width() * view.height(), default=None)


def run_density(matrix, density, output_dir, theme=None):
    original, outcome = app.load_window, {"failures": None, "cases": 0}
    with tempfile.TemporaryDirectory(prefix="tubify-visual-matrix-") as folder:
        root = Path(folder)
        art = QImage(OVERSIZED_ART, OVERSIZED_ART, QImage.Format.Format_RGB32)
        art.fill(QColor("#d04060"))
        art.save(str(root / "art.png"))
        uri = (root / "art.png").as_uri()

        def load(*values, **kwargs):
            engine = original(*values, **kwargs)
            window = engine.rootObjects()[0]
            shell, player, view, browse, library = values[0], values[2], values[3], values[5], values[9]
            apply_theme(values[11], theme)
            for section in shell._fixture["shelves"]:
                for track in section["items"]:
                    track.update(thumbnail=uri)
            for entry in player.queue.entries:
                entry["track"].update(thumbnail=uri)
            player.changed.emit()
            settings = window.findChild(QObject, "settingsDialog")
            screens = [
                ("home", lambda: shell.navigate("Home")),
                ("homeMood", lambda: (shell.navigate("Home"), browse.filterHome({"title": "Chill", "params": "fixture-chill"}))),
                ("search", lambda: shell.search("fixture music")),
                ("library", lambda: (shell.navigate("Library"), library.select("Albums"))),
                ("artists", lambda: (shell.navigate("Library"), library.select("Artists"))),
                ("album", lambda: browse.open({"kind": "album", "id": "MPREfixture", "title": "Fixture album"})),
                ("playlist", lambda: browse.open({"kind": "playlist", "id": "PLfixture", "title": "Fixture playlist"})),
                ("artist", lambda: (browse.open({"kind": "artist", "id": "UCfixture", "title": "Fixture artist"}), view.patch({"hero": uri}))),
                ("downloads", lambda: shell.navigate("Downloads")),
                ("localMusic", lambda: (shell.localState._load_fixture(), shell.navigate("Local Music"))),
                ("settings", lambda: QMetaObject.invokeMethod(settings, "open")),
            ]
            failures = []

            def still_moving():
                incubation = engine.incubationController()
                panel = window.findChild(QObject, "sidePanel")
                return (incubation and incubation.incubatingObjectCount() or window.property("immersiveClosing") or window.property("immersiveOpening")
                        or panel.isVisible() and (panel.property("leaving") or panel.property("revealed") < 1 or panel.opacity() < 1))

            def settle():
                deadline = time.monotonic() + 3
                QTest.qWait(60)
                while time.monotonic() < deadline and still_moving():
                    QTest.qWait(20)
                QTest.qWait(FADE_IN_MS)

            def record(case, problems):
                if problems:
                    failures.append({"case": case, "problems": problems})
                    print(f"FAIL {case}", *("  " + problem for problem in problems), sep="\n", flush=True)
                    if output_dir:
                        window.grabWindow().save(str(output_dir / f"fail-{case}.png"))
                elif output_dir and matrix == "ci":
                    window.grabWindow().save(str(output_dir / f"{case}.png"))
                outcome["cases"] += 1

            def run():
                try:
                    if output_dir:
                        output_dir.mkdir(parents=True, exist_ok=True)
                    started = time.monotonic()
                    assert abs(window.devicePixelRatio() - density) < 0.01, (window.devicePixelRatio(), density)
                    for size, scale, panel in plan(matrix, density):
                        print(f"{time.monotonic() - started:5.0f} s  {size[0]}x{size[1]} at {density:g}x, {scale}% {panel.name or 'no panel'}", flush=True)
                        shell.setUiScale(scale)
                        window.resize(*size)
                        for name, action in screens:
                            if panel.name and name not in PANEL_SCREENS:
                                continue
                            shell.setExpanded(False)
                            shell.setPanel("")
                            action()
                            shell.setPanel(panel.side_panel)
                            shell.setExpanded(panel.expanded)
                            settle()
                            assert not engine.property("qmlWarnings"), engine.property("qmlWarnings")
                            case = f"{name}-{size[0]}x{size[1]}-dpr{density:g}-scale{scale}" + (f"-{panel.name}" if panel.name else "")
                            record(case, check_layout(engine, window, density))
                            page = largest_vertical_scroller(engine, window)
                            if page is not None:
                                page.setProperty("contentY", page.property("originY") + page.property("contentHeight") - page.height())
                                settle()
                                record(case + "-end", check_layout(engine, window, density))
                                page.setProperty("contentY", page.property("originY"))
                            if name == "settings":
                                QMetaObject.invokeMethod(settings, "close")
                    shell.setUiScale(100)
                    for (width, height), screen_density in FIRST_LAUNCH_SCREENS:
                        if screen_density != density:
                            continue
                        available = QRect(0, 0, width, height - TASK_BAR_HEIGHT)
                        geometry = first_launch_geometry(available)
                        case = f"first-launch-{width}x{height}-dpr{density:g}"
                        fits = available.contains(geometry) and geometry.width() >= window.minimumWidth() and geometry.height() >= window.minimumHeight()
                        window.resize(geometry.width(), geometry.height())
                        shell.setExpanded(False)
                        shell.setPanel("")
                        shell.navigate("Home")
                        settle()
                        record(case, ([] if fits else [f"first-launch window {geometry} does not fit {available}"]) + check_layout(engine, window, density))
                    print(f"{outcome['cases']} cases at {density:g}x in {time.monotonic() - started:.0f} s, {len(failures)} failed", flush=True)
                    outcome["failures"] = failures
                except Exception:
                    traceback.print_exc()
                window.close()
                QGuiApplication.instance().exit(0)

            QTimer.singleShot(300, run)
            return engine

        app.load_window = load
        try:
            app.main(["--fixture", "--data-dir", str(root)])
        finally:
            app.load_window = original
    return outcome["failures"]


def run_one_density(matrix, density, output_dir, theme=None):
    failures = run_density(matrix, density, output_dir, theme)
    if output_dir:
        (output_dir / f"failures-dpr{density:g}.json").write_text(json.dumps(failures, indent=1))
    return 0 if failures == [] else 1


def run_all_densities(matrix, output_dir, theme=None):
    started, result = time.monotonic(), 0
    for value in densities(matrix):
        environment = {**os.environ, "QT_SCALE_FACTOR": str(value)}
        command = [sys.executable, str(Path(__file__).with_name("smoke_visual.py")), "--matrix", matrix, "--density", str(value)]
        if output_dir:
            command += ["--output-dir", str(output_dir)]
        if theme:
            command += ["--theme", theme]
        result |= subprocess.run(command, env=environment).returncode
    print(f"Visual matrix ({matrix}) {'passed' if not result else 'FAILED'} in {time.monotonic() - started:.0f} s.")
    return result
