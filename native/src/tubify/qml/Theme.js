.pragma library

// Design tokens from the "Tubify design language" document. Use these names in new code;
// when a value is missing, add it to the document first, then here.
// Colours are not here: they come from themeState (palette roles plus runtime roles such
// as textSecondary, hoverOverlay and artTint, which are derived and never saved).

// The app font (Roboto, 14 px) is set once in app.py; components inherit it.
var cardWidth = 208
var cardHeight = 260
function gutter(width) { return width > 1200 ? 40 : 24 }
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

// Motion: every animation passes appState.reducedMotion so it can switch off entirely.
var motionFast = 120
var motionMedium = 200
var motionSlow = 280
function duration(ms, reduced) { return reduced ? 0 : ms }

// Older names, kept with their current values until every caller moves to the tokens above.
// Where a value differs from the nearest token, migrating changes the look on purpose.
var radiusSmall = 8        // -> radiusArt / radiusControl
var radiusMedium = 12      // -> radiusSurface
var radiusLarge = 16       // no token; move to radiusSurface
var spacingSmall = space2
var spacingMedium = space3
var spacingLarge = space4
var textSmall = small
var textBody = 14          // -> body (13)
var textTitle = title
var textHeading = page
