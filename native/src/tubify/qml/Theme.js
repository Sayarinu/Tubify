.pragma library

// Design tokens from the "Tubify design language" document. Use these names in new code;
// when a value is missing, add it to the document first, then here.
// Colours are not here: they come from themeState (palette roles plus runtime roles such
// as textSecondary, hoverOverlay and artTint, which are derived and never saved).

// The app font (Roboto, 13 px, Theme.body) is set once in app.py; components inherit it.

// Responsive layout. Breakpoints use the content width left after the sidebar and any open
// side panel, never the window width, so opening a panel can step a page down a breakpoint.
var breakpointRegular = 760
var breakpointWide = 1280
var breakpointXwide = 1920
function breakpoint(width) {
    return width >= breakpointXwide ? "xwide" : width >= breakpointWide ? "wide" : width >= breakpointRegular ? "regular" : "compact"
}
// Per breakpoint: the smallest card width and the page gutter.
var cardWidths = { compact: 160, regular: 184, wide: 208, xwide: 224 }
var gutters = { compact: 16, regular: 24, wide: 32, xwide: 40 }
function cardWidthFor(width) { return cardWidths[breakpoint(width)] }
function gutterFor(width) { return gutters[breakpoint(width)] }
// Content stops at this width; wider pages centre it and widen the gutters instead.
var maxContentWidth = 1680
// The page's left and right gutters. Next to an open panel the panel's own gap replaces the right gutter.
function pageMargins(width, panelOpen) {
    var gutter = gutterFor(width)
    var right = panelOpen ? 0 : gutter
    var spare = Math.max(0, width - gutter - right - maxContentWidth) / 2
    return { left: gutter + spare, right: right + spare }
}
// Cards: a square cover with two lines of text under it. Rows of cards are separated by cardGap
// across and cardRowGap down.
var cardTextHeight = 52
var cardGap = 16
var cardRowGap = 24
function cardHeightFor(cardWidth) { return cardWidth + cardTextHeight }
// How many items of at least `minimum` fit across `available`, with `gap` between them.
function columns(available, minimum, gap) { return Math.max(1, Math.floor((available + gap) / (minimum + gap))) }
// The width of each of `count` items that fill `available`: no half-cut item, and no trailing gap beyond the
// pixel or two left by rounding down to whole pixels (fractional heights make list positions drift).
function span(available, count, gap) { return Math.max(0, Math.floor((available - gap * (count - 1)) / count)) }
// A GridView cell is available / count wide; an item spanning less than that shifts by this much
// in its cell so the gaps stay equal and the last column ends flush with the edge.
function cellShift(index, count, gap) { return (index % count) * gap / count }
// The navigation rail's width when the sidebar collapses to icons.
var railWidth = 72
function timeLabel(value) {
    var seconds = Math.max(0, Math.floor(value || 0))
    return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0")
}

// Spacing, on a 4 px grid.
var space1 = 4   // icon to label, tight pairs
var space2 = 8   // related controls
var space3 = 12  // control groups
var space4 = 16  // card gap, panel padding
var space5 = 24  // page gutter (regular)
var space6 = 32  // shelf gap, page gutter (wide)
var space7 = 48  // hero padding

// Every page's top: padding above its title, the header's height, and the gap to the toolbar or chips under it.
var pageTop = 24
var pageHeaderHeight = 52
var pageHeaderGap = 16
var pageToolbarY = pageTop + pageHeaderHeight + pageHeaderGap

// Type ramp (Roboto, 13 px body): size and weight per role.
var caption = 11            // timestamps, counts
var small = 12              // secondary metadata
var body = 13               // rows, menus, settings
var bodyStrong = 13         // row titles, with weightStrong
var title = 15              // card and dialog titles, with weightStrong
var section = 20            // shelf titles, with weightBold
var page = 28               // page titles, with weightBold
var hero = 40               // artist and collection names, with weightHeavy
var lyricSizes = [22, 26, 30] // lyrics keep their own responsive ramp, with weightBold
var weightRegular = 400     // caption, small, body (Font.Normal)
var weightStrong = 600      // bodyStrong, title (Font.DemiBold)
var weightBold = 700        // section, page, lyrics (Font.Bold)
var weightHeavy = 800       // hero (Font.ExtraBold)

// Corner radii. A pill is height / 2 and an avatar is a circle; compute those in place.
var radiusArtSmall = 4   // row artwork
var radiusArt = 8        // card artwork
var radiusControl = 8    // buttons, fields
var radiusSurface = 12   // dialogs, popups, menus

// Control heights and their icon sizes. Hit targets are never smaller than 28 px.
var buttonSmall = 28
var buttonMedium = 32
var buttonLarge = 40
var buttonIcon = 16
var iconButtonSmall = 28   // with iconSmall
var iconButtonMedium = 32  // with iconMedium
var iconButtonLarge = 40   // with iconMedium
var transportButton = 44   // with iconLarge
var playButtonCard = 40    // with iconMedium
var playButtonBar = 44     // with iconLarge
var playButtonHero = 56    // with playIconHero
var playIconHero = 28

// Row heights.
var rowSong = 56
var rowCompact = 44
var rowMenuItem = 32       // with iconSmall

// Icon sizes.
var iconSmall = 16
var iconMedium = 20
var iconLarge = 24

// Keyboard focus: one ring width for every control, drawn in the accent colour
// (or the foreground where the control itself is filled with the accent).
var focusRing = 2

// Motion: every animation passes appState.reducedMotion so it can switch off entirely.
var motionFast = 120
var motionMedium = 200
var motionSlow = 280
function duration(ms, reduced) { return reduced ? 0 : ms }

