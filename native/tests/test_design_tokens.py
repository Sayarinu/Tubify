import re
from pathlib import Path

QML = Path(__file__).resolve().parents[1] / "src" / "tubify" / "qml"
# Font sizes, corner radii, spacing, margins and padding: the sizes the design tokens own.
SIZE_PROPERTY = re.compile(r"(?<![\w.])((?:[A-Za-z]+\.)*(?:pixelSize|radius|spacing|margins|[a-z]*Margin|padding|[a-z]*Padding))\s*:\s*([^;\n}]*)")
# Not sizes: a pill or circle (/ 2), breakpoints in comparisons, and fractions of a width.
NOT_A_SIZE = re.compile(r"[/*]\s*2(?![\d.])|[<>]=?\s*\d+|\*\s*\d*\.\d+|\(1 -")
NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])")
RETIRED = ("spacingSmall", "spacingMedium", "spacingLarge", "textSmall", "textBody", "textTitle", "textHeading", "radiusSmall", "radiusMedium", "radiusLarge")


def test_qml_sizes_come_from_design_tokens():
    found = []
    for path in sorted(QML.rglob("*.qml")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("//")[0]
            for match in SIZE_PROPERTY.finditer(code):
                if any(float(value) for value in NUMBER.findall(NOT_A_SIZE.sub("", match.group(2)))):
                    found.append(f"{path.relative_to(QML)}:{number}: {match.group(0).strip()}")
    assert not found, "Use Theme.js tokens instead of literal sizes:\n" + "\n".join(found)


def test_retired_theme_aliases_are_gone():
    sources = [QML / "Theme.js", *QML.rglob("*.qml")]
    used = [f"{path.relative_to(QML)}: {name}" for path in sources for name in RETIRED if re.search(rf"\b{name}\b", path.read_text(encoding="utf-8"))]
    assert not used
