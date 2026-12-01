"""Menus and dialogs follow the shared design: 32 px menu items and one primary button, placed last."""
import re
from pathlib import Path

QML = Path(__file__).resolve().parents[1] / "src" / "tubify" / "qml"
THEME = (QML / "Theme.js").read_text(encoding="utf-8")
OPEN = re.compile(r"([A-Z][A-Za-z.]*)\s*\{")


def blocks(text, start=0, end=None):
    """Yield (type, body) for each object declared directly inside text[start:end]."""
    end = len(text) if end is None else end
    index = start
    while index < end:
        match = OPEN.search(text, index, end)
        if not match:
            return
        depth, cursor, quote = 1, match.end(), None
        while depth and cursor < end:
            char = text[cursor]
            if quote:
                if char == "\\":
                    cursor += 1
                elif char == quote:
                    quote = None
            elif char in "\"'":
                quote = char
            elif char == "/" and text.startswith("//", cursor):
                cursor = text.find("\n", cursor)
                cursor = end if cursor < 0 else cursor
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
            cursor += 1
        yield match.group(1), text, match.end(), cursor - 1
        index = cursor


def tree(text, start=0, end=None):
    for kind, source, body_start, body_end in blocks(text, start, end):
        children = list(tree(source, body_start, body_end))
        own = source[body_start:body_end]
        for child in children:
            own = own.replace(child["source"], "")
        yield {"type": kind, "own": own, "children": children, "source": source[body_start:body_end]}


def walk(nodes):
    for node in nodes:
        yield node
        yield from walk(node["children"])


def every_file():
    for path in sorted(QML.rglob("*.qml")):
        yield path, list(tree(path.read_text(encoding="utf-8")))


def token(name):
    return int(re.search(rf"var {name} = (\d+)", THEME).group(1))


def test_menu_items_are_32_px_with_16_px_icons():
    assert token("rowMenuItem") == 32 and token("iconSmall") == 16
    item = (QML / "components" / "ContextMenuItem.qml").read_text(encoding="utf-8")
    assert "implicitHeight: Theme.rowMenuItem" in item
    assert "width: Theme.iconSmall; height: Theme.iconSmall" in item
    wrong = []
    for path, nodes in every_file():
        for node in walk(nodes):
            if node["type"] in ("MenuItem", "ContextMenuItem"):
                for value in re.findall(r"implicitHeight:\s*([^;\n]+)", node["own"]):
                    if value.strip() != "Theme.rowMenuItem":
                        wrong.append(f"{path.relative_to(QML)}: {node['type']} implicitHeight {value.strip()}")
    assert not wrong, wrong


def test_dialogs_have_one_primary_button_placed_last():
    dialogs, wrong = 0, []
    for path, nodes in every_file():
        for dialog in walk(nodes):
            if dialog["type"] != "ThemedDialog":
                continue
            dialogs += 1
            primaries = [node for node in walk(dialog["children"]) if node["type"] == "AppButton" and re.search(r'variant:\s*"primary"', node["own"])]
            if len(primaries) > 1:
                wrong.append(f"{path.relative_to(QML)}: {len(primaries)} primary buttons in one dialog")
            # A vertical stack (such as Connection Settings) leads with its primary action instead.
            for row in (node for node in walk(dialog["children"]) if node["type"] in ("RowLayout", "Row", "Flow")):
                buttons = [child for child in row["children"] if child["type"] == "AppButton"]
                if any(button in primaries for button in buttons[:-1]):
                    wrong.append(f"{path.relative_to(QML)}: a primary button is not the last in its row")
    assert dialogs >= 10, dialogs
    assert not wrong, wrong
