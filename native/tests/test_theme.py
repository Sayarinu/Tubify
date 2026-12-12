import json

import pytest

from PySide6.QtCore import QCoreApplication, QSettings
from PySide6.QtGui import QColor, QImage

from tubify.theme import CLASSIC_LIGHT_COLORS, DEFAULT_COLORS, DEFAULT_THEME_ID, PRESETS, ThemeState, dominant_color


def _app():
    return QCoreApplication.instance() or QCoreApplication([])


def test_builtin_themes_and_role_palette(tmp_path):
    _app()
    theme = ThemeState(tmp_path / "theme.ini")
    assert len([entry for entry in theme.themes if entry["builtin"]]) == 15
    assert sum(entry["light"] for entry in theme.themes) == 4
    assert theme.activeThemeId == DEFAULT_THEME_ID
    assert theme.activeThemeName == "Tubify"
    assert theme.themes[0]["id"] == DEFAULT_THEME_ID
    assert {entry["name"] for entry in theme.themes if entry["id"] in ("classic-dark", "classic-light")} == {"Classic", "Classic Light"}
    assert {entry["key"] for entry in theme.palette} == set(DEFAULT_COLORS)


def test_the_default_theme_is_black_with_readable_yellow(tmp_path):
    _app()
    theme = ThemeState(tmp_path / "theme.ini")
    assert (theme.background, theme.accent, theme.onAccent) == ("#0A0A0A", "#FFC414", "#000000")
    for plane in (theme.background, theme.surface):
        assert ThemeState._contrast(theme.accent, plane) >= 4.5
    for fill in (theme.accent, theme.accentHover):
        assert ThemeState._contrast(theme.onAccent, fill) >= 4.5


def test_an_existing_install_keeps_classic_when_the_default_changes(tmp_path):
    _app()
    path = tmp_path / "theme.ini"
    path.write_text("[theme]\nactive=classic-dark\n")
    theme = ThemeState(path)
    assert theme.activeThemeId == "classic-dark"
    assert theme.accent == DEFAULT_COLORS["accent"]


def test_select_custom_palette_is_reactive_and_persists(tmp_path):
    _app()
    path = tmp_path / "theme.ini"
    theme = ThemeState(path)
    changed = []
    theme.paletteChanged.connect(lambda: changed.append(theme.accent))
    assert theme.createCustomTheme("Night Mix")
    theme.setColor("accent", "#12abef")
    assert theme.accent == "#12ABEF"
    assert changed[-1] == "#12ABEF"

    restored = ThemeState(path)
    assert restored.activeThemeName == "Night Mix"
    assert restored.accent == "#12ABEF"
    assert restored.activeThemeIsCustom


@pytest.mark.parametrize("preset", PRESETS, ids=lambda preset: preset["id"])
def test_error_color_is_readable_on_every_builtin_theme(preset):
    colors = preset["colors"]
    assert ThemeState._contrast(colors["error"], colors["background"]) >= 4.5
    assert ThemeState._contrast(colors["error"], colors["surface"]) >= 4.5


@pytest.mark.parametrize("theme_id", ["mint", "mint-light"])
def test_mint_themes_keep_their_green_accent_readable(theme_id):
    colors = next(preset for preset in PRESETS if preset["id"] == theme_id)["colors"]
    for role in ("background", "surface"):
        assert ThemeState._contrast(colors["accent"], colors[role]) >= 4.5
    assert ThemeState._contrast(colors["onAccent"], colors["accent"]) >= 4.5


def test_saved_theme_missing_a_newer_role_is_kept_and_filled(tmp_path):
    _app()
    path = tmp_path / "theme.ini"
    dark = {role: color for role, color in DEFAULT_COLORS.items() if role != "error"}
    light = dict(dark, background="#FAFAFA")
    saved = [{"id": "custom-dark", "name": "Old Dark", "colors": dict(dark, accent="#123456")},
             {"id": "custom-light", "name": "Old Light", "colors": light}]
    settings = QSettings(str(path), QSettings.Format.IniFormat)
    settings.setValue("theme/custom", json.dumps(saved))
    settings.setValue("theme/active", "custom-dark")
    settings.sync()
    theme = ThemeState(path)
    assert theme.activeThemeName == "Old Dark"
    assert theme.accent == "#123456"
    assert theme.error == DEFAULT_COLORS["error"]
    theme.selectTheme("custom-light")
    assert theme.error == CLASSIC_LIGHT_COLORS["error"]


def test_theme_selection_no_longer_writes_legacy_color_keys(tmp_path):
    _app()
    path = tmp_path / "theme.ini"
    theme = ThemeState(path)
    theme.selectTheme("dracula")
    assert theme.createCustomTheme("Mine")
    theme.setColor("accent", "#abcdef")
    settings = QSettings(str(path), QSettings.Format.IniFormat)
    assert "colors" not in settings.childGroups()
    assert ThemeState(path).accent == "#ABCDEF"


def test_complete_import_without_inspection_fails_cleanly(tmp_path):
    _app()
    theme = ThemeState(tmp_path / "theme.ini")
    before = theme.activeThemeId
    assert not theme.completeImport("Anything", False)
    assert theme.message == "Choose a theme file to import."
    invalid = tmp_path / "invalid.json"
    invalid.write_text("{}", encoding="utf-8")
    assert not theme.inspectImport(str(invalid))["ok"]
    assert not theme.completeImport("Anything", False)
    assert theme.activeThemeId == before


def test_custom_theme_crud_and_active_delete_falls_back(tmp_path):
    _app()
    theme = ThemeState(tmp_path / "theme.ini")
    assert theme.createCustomTheme("My colors")
    theme_id = theme.activeThemeId
    assert theme.renameCustomTheme(theme_id, "Evening")
    assert theme.activeThemeName == "Evening"
    assert not theme.renameCustomTheme(theme_id, "Dracula")
    assert theme.deleteCustomTheme(theme_id)
    assert theme.activeThemeId == DEFAULT_THEME_ID
    assert not theme.deleteCustomTheme(DEFAULT_THEME_ID)


def test_legacy_non_default_colors_migrate_to_custom_theme(tmp_path):
    _app()
    path = tmp_path / "theme.ini"
    path.write_text("[colors]\naccent=#ff0000\n", encoding="utf-8")
    theme = ThemeState(path)
    assert theme.activeThemeIsCustom
    assert theme.activeThemeName == "My Custom Theme"
    assert theme.accent == "#FF0000"
    assert "colors" not in QSettings(str(path), QSettings.Format.IniFormat).childGroups()
    restored = ThemeState(path)
    assert restored.activeThemeName == "My Custom Theme"
    assert restored.accent == "#FF0000"


def test_import_export_and_conflict_rules(tmp_path):
    _app()
    path = tmp_path / "theme.ini"
    theme = ThemeState(path)
    assert theme.createCustomTheme("Export me")
    theme.setColor("accent", "#abcdef")
    exported = tmp_path / "shared-theme.json"
    assert theme.exportTheme(str(exported))
    document = json.loads(exported.read_text(encoding="utf-8"))
    assert document["version"] == 1
    assert document["appearance"] == "dark"
    assert set(document["colors"]) == set(DEFAULT_COLORS)

    imported = ThemeState(tmp_path / "other.ini")
    result = imported.inspectImport(str(exported))
    assert result["ok"] and not result["conflict"]
    assert imported.completeImport(result["name"], False)
    assert imported.accent == "#ABCDEF"

    conflict = imported.inspectImport(str(exported))
    assert conflict["conflict"] and not conflict["builtIn"]
    assert not imported.completeImport(result["name"], False)
    assert imported.completeImport(result["name"], True)

    built_in = dict(document, name="Dracula")
    built_in_path = tmp_path / "built-in.json"
    built_in_path.write_text(json.dumps(built_in), encoding="utf-8")
    result = imported.inspectImport(str(built_in_path))
    assert result["builtIn"]
    assert not imported.completeImport("Dracula", True)
    assert imported.completeImport("Dracula Personal", False)

    light_document = dict(document, name="Imported Light", colors=dict(document["colors"], background="#FFFFFF"))
    light_path = tmp_path / "light-theme.json"
    light_path.write_text(json.dumps(light_document), encoding="utf-8")
    result = imported.inspectImport(str(light_path))
    assert result["ok"] and imported.completeImport(result["name"], False)
    assert next(theme for theme in imported.themes if theme["id"] == imported.activeThemeId)["light"]


def test_invalid_import_does_not_change_active_theme(tmp_path):
    _app()
    theme = ThemeState(tmp_path / "theme.ini")
    before = theme.activeThemeId, theme.accent
    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"version": 99, "name": "Broken", "colors": {}}', encoding="utf-8")
    assert not theme.inspectImport(str(invalid))["ok"]
    assert theme.message == "Invalid theme format."
    assert (theme.activeThemeId, theme.accent) == before


@pytest.mark.parametrize("theme_id,expected", [
    ("classic-dark", "#6F6F6F"), ("classic-light", "#909090"),
    ("youtube-music-purple", "#6C6B74"), ("catppuccin-mocha", "#777C93"),
    ("dracula", "#808289"), ("nord", "#898E99"),
    ("gruvbox-dark", "#8B816E"), ("solarized-dark", "#647F7F"),
    ("tokyo-night", "#6A718F"), ("rose-pine", "#706E84"),
    ("solarized-light", "#718886"), ("catppuccin-latte", "#808397"),
])
def test_progress_track_has_contrast_without_changing_palette(theme_id, expected, tmp_path):
    _app()
    theme = ThemeState(tmp_path / "theme.ini")
    theme.selectTheme(theme_id)
    track = theme.progressTrack
    assert ThemeState._contrast(track, theme.surface) >= 3
    assert track == expected
    assert {role["key"] for role in theme.palette} == set(DEFAULT_COLORS)


@pytest.mark.parametrize("surface,expected", [("#FFFFFF", "#000000"), ("#000000", "#FFFFFF"), ("#777777", "#000000")])
def test_progress_track_handles_low_contrast_custom_themes_and_import(surface, expected, tmp_path):
    _app()
    theme = ThemeState(tmp_path / "theme.ini")
    assert theme.createCustomTheme("Low contrast")
    updates = []
    theme.paletteChanged.connect(lambda: updates.append(theme.progressTrack))
    theme.setColor("surface", surface)
    theme.setColor("foreground", surface)
    assert updates[-1] == expected
    assert ThemeState._contrast(theme.progressTrack, surface) >= 3
    assert ThemeState._contrast("#FFFFFF", "#000000") == 21
    exported = tmp_path / "custom.json"
    assert theme.exportTheme(str(exported))
    assert set(json.loads(exported.read_text())["colors"]) == set(DEFAULT_COLORS)
    imported = ThemeState(tmp_path / "imported.ini")
    assert imported.inspectImport(str(exported))["ok"]
    assert imported.completeImport("Imported", False)
    assert imported.progressTrack == expected


def test_progress_fill_keeps_a_visible_accent_and_steps_toward_text_when_it_blends_in(tmp_path):
    _app()
    theme = ThemeState(tmp_path / "theme.ini")
    for preset in PRESETS:
        theme.selectTheme(preset["id"])
        assert ThemeState._contrast(theme.progressFill, theme.surface) >= 3, preset["id"]
    theme.selectTheme("classic-dark")
    assert theme.progressFill == theme.accent
    assert theme.createCustomTheme("Hidden accent")
    theme.setColor("surface", "#202020")
    theme.setColor("accent", "#222222")
    assert theme.progressFill not in (theme.accent, theme.surface)
    assert ThemeState._contrast(theme.progressFill, theme.surface) >= 3


RUNTIME_ROLES = ("textSecondary", "textTertiary", "hoverOverlay", "pressedOverlay", "selectedOverlay",
                 "borderSubtle", "surfaceRaised", "surfaceSunken", "artTint", "textTertiaryOnTint", "accentOnTint")
# Custom themes that push the palette to its limits: one colour everywhere, saturated clashes, near-black.
EXTREME_PALETTES = [
    {"background": "#000000", "surface": "#000000", "foreground": "#000000"},
    {"background": "#FFFFFF", "surface": "#FFFFFF", "foreground": "#FFFFFF"},
    {"background": "#777777", "surface": "#777777", "foreground": "#777777"},
    {"background": "#00FF00", "surface": "#00FF00", "foreground": "#FF0000"},
    {"background": "#FF00FF", "surface": "#00FFFF", "foreground": "#FFFF00"},
    {"background": "#050505", "surface": "#0A0A0A", "foreground": "#141414"},
]


def _composite(overlay, base):
    top, bottom = QColor(overlay), QColor(base)
    alpha = top.alphaF()
    return QColor(*(round(a * alpha + b * (1 - alpha)) for a, b in (
        (top.red(), bottom.red()), (top.green(), bottom.green()), (top.blue(), bottom.blue())))).name()


def _image(*colors, size=16):
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    for y in range(size):
        for x in range(size):
            image.setPixelColor(x, y, QColor(colors[(y * len(colors)) // size]))
    return image


def _assert_role_minimums(theme, preset):
    planes = (theme.background, theme.surface, theme.surfaceRaised)
    ink = theme._ink()
    assert min(ThemeState._contrast(theme.textSecondary, plane) for plane in planes) >= 4.5
    assert min(ThemeState._contrast(theme.textTertiary, plane) for plane in planes) >= 3
    assert min(ThemeState._contrast(theme.borderSubtle, plane) for plane in (theme.background, theme.surface)) >= 1.2
    overlays = [_composite(getattr(theme, role), theme.surface) for role in ("hoverOverlay", "pressedOverlay", "selectedOverlay")]
    steps = [ThemeState._contrast(color, theme.surface) for color in overlays]
    assert 1.1 <= steps[0] < steps[1] < steps[2]
    # Text stays readable on the strongest overlay; extreme customs only keep a large-text minimum.
    assert ThemeState._contrast(ink, overlays[2]) >= (4.5 if preset else 3)
    if preset:
        assert ThemeState._contrast(theme.foreground, theme.surfaceRaised) >= 4.5
        # The sidebar sits a step dimmer than the page and keeps its text readable.
        assert QColor(theme.surfaceSunken).lightnessF() < QColor(theme.background).lightnessF()
        assert ThemeState._contrast(theme.foreground, theme.surfaceSunken) >= 4.5
        assert ThemeState._contrast(theme.textSecondary, theme.surfaceSunken) >= 4.5
        assert ThemeState._contrast(theme.textTertiary, theme.surfaceSunken) >= 3
    assert ThemeState._contrast(ink, theme.surfaceSunken) >= min(4.5, ThemeState._contrast(ink, theme.background))
    assert theme.artTint == theme.surface and theme.textTertiaryOnTint == theme.textTertiary


@pytest.mark.parametrize("theme_id", [preset["id"] for preset in PRESETS])
def test_runtime_roles_meet_contrast_minimums_on_every_preset(theme_id, tmp_path):
    _app()
    theme = ThemeState(tmp_path / "theme.ini")
    theme.selectTheme(theme_id)
    _assert_role_minimums(theme, True)
    # Dimmed text on the artwork tint stays at 3:1 on it.
    theme.setArtwork(_image("#8E2D7A"))
    assert theme.artTint != theme.surface and ThemeState._contrast(theme.textTertiaryOnTint, theme.artTint) >= 3
    theme.clearArtwork()
    if theme_id == "classic-dark":
        assert (theme.textSecondary, theme.textTertiary, theme.borderSubtle, theme.surfaceRaised) == ("#BCBCBC", "#858585", "#333333", "#2C2C2C")
        assert (theme.hoverOverlay, theme.pressedOverlay, theme.selectedOverlay) == ("#14FFFFFF", "#1FFFFFFF", "#29FFFFFF")


@pytest.mark.parametrize("colors", EXTREME_PALETTES)
def test_runtime_roles_hold_on_extreme_custom_colours(colors, tmp_path):
    _app()
    theme = ThemeState(tmp_path / "theme.ini")
    assert theme.createCustomTheme("Extreme")
    for role, value in colors.items():
        theme.setColor(role, value)
    _assert_role_minimums(theme, False)
    for color in ("#FF0000", "#000000", "#FFFFFF", "#808080", "#0000FF"):
        theme.setArtwork(_image(color))
        assert ThemeState._contrast(theme.artTint, theme._ink()) >= 4.5 or theme.artTint == theme.surface
        assert ThemeState._contrast(theme.textTertiaryOnTint, theme.artTint) >= 3 or theme.artTint == theme.surface


def test_text_roles_take_the_closest_colour_when_no_blend_reaches_the_minimum(tmp_path):
    _app()
    theme = ThemeState(tmp_path / "theme.ini")
    assert theme.createCustomTheme("Opposites")
    theme.setColor("background", "#000000")
    theme.setColor("surface", "#FFFFFF")
    planes = (theme.background, theme.surface, theme.surfaceRaised)
    # A mid grey is the only colour readable on both black and white.
    assert min(ThemeState._contrast(theme.textSecondary, plane) for plane in planes) >= 4.5
    assert min(ThemeState._contrast(theme.textTertiary, plane) for plane in planes) >= 3


def test_runtime_roles_are_never_saved_or_exported(tmp_path):
    _app()
    path = tmp_path / "theme.ini"
    theme = ThemeState(path)
    assert theme.createCustomTheme("Roles")
    theme.setArtwork(_image("#C0392B"))
    assert theme.artTint != theme.surface
    exported = tmp_path / "roles.json"
    assert theme.exportTheme(str(exported))
    saved = json.loads(exported.read_text())
    assert saved["version"] == 1 and set(saved["colors"]) == set(DEFAULT_COLORS)
    stored = path.read_text()
    assert not any(role in stored for role in RUNTIME_ROLES)
    assert {role["key"] for role in theme.palette} == set(DEFAULT_COLORS)
    assert all(set(preset["colors"]) == set(DEFAULT_COLORS) for preset in PRESETS)
    # A fresh start has no artwork: the tint is the surface again.
    restored = ThemeState(path)
    assert restored.artTint == restored.surface


def test_dominant_color_prefers_the_colourful_majority():
    _app()
    assert dominant_color(_image("#1E5AA8", "#1E5AA8", "#1E5AA8", "#F0F0F0")) == "#1E5AA8"
    # Colourful pixels outweigh a slightly larger grey area.
    assert dominant_color(_image("#D03030", "#D03030", "#202020", "#202020", "#202020")) == "#D03030"
    assert dominant_color(_image("#808080")) == "#808080"
    transparent = QImage(8, 8, QImage.Format.Format_ARGB32)
    transparent.fill(QColor(0, 0, 0, 0))
    assert dominant_color(transparent) == ""
    assert dominant_color(QImage()) == "" and dominant_color(None) == ""
    # A larger image is scaled down first instead of being walked pixel by pixel.
    assert dominant_color(_image("#2E8B57", size=400)) == "#2E8B57"


@pytest.mark.parametrize("theme_id", [preset["id"] for preset in PRESETS])
def test_art_tint_reaches_text_contrast_and_falls_back_to_surface(theme_id, tmp_path):
    _app()
    theme = ThemeState(tmp_path / "theme.ini")
    theme.selectTheme(theme_id)
    changes = []
    theme.artTintChanged.connect(lambda: changes.append(theme.artTint))
    assert theme.artTint == theme.surface
    for color in ("#FF0033", "#FFFF00", "#000000", "#FFFFFF", "#1E5AA8", "#7F7F7F"):
        theme.setArtwork(_image(color))
        assert ThemeState._contrast(theme.artTint, theme.foreground) >= 4.5
        # The side panel puts secondary text on the tint too.
        assert ThemeState._contrast(theme.artTint, theme.textSecondary) >= 3.3
        # On the plain surface the accent is the theme's own.
        assert ThemeState._contrast(theme.artTint, theme.accentOnTint) >= 4.5 or theme.accentOnTint == theme.accent and theme.artTint == theme.surface
    theme.setArtwork(_image("#1E5AA8"))
    tinted = theme.artTint
    assert tinted != theme.surface and changes[-1] == tinted
    theme.setArtTintEnabled(False)
    assert not theme.artTintEnabled and theme.artTint == theme.surface == changes[-1]
    theme.setArtTintEnabled(True)
    assert theme.artTint == tinted
    theme.clearArtwork()
    assert theme.artTint == theme.surface == changes[-1]
    theme.setArtwork(QImage())
    assert theme.artTint == theme.surface


@pytest.mark.parametrize("preset", PRESETS, ids=lambda preset: preset["id"])
def test_optional_artwork_accent_preserves_palette_and_contrast(preset, tmp_path):
    _app()
    path = tmp_path / "theme.ini"
    theme = ThemeState(path)
    theme.selectTheme(preset["id"])
    original = theme.palette
    accent = theme.accent
    theme.setArtwork(_image("#188D72"))
    assert not theme.followArtwork and theme.accent == accent
    theme.setFollowArtwork(True)
    assert theme.accent != accent and theme.palette == original
    restored = ThemeState(path)
    assert restored.followArtwork and restored.accent == accent
    for color in ("#000000", "#FFFFFF", "#2344BB", "#E5B811"):
        theme.setArtwork(_image(color))
        for fill in (theme.accent, theme.accentHover):
            for plane in (theme.onAccent, theme.background, theme.surface):
                assert theme._contrast(fill, plane) >= 4.5
    theme.clearArtwork()
    assert theme.accent == accent
    theme.setArtwork(_image("#188D72"))
    theme.setFollowArtwork(False)
    assert theme.accent == accent and theme.palette == original
