.pragma library
.import "Theme.js" as Theme

// A shelf's geometry from its section and width alone. Shelf.qml lays itself out with it, and a
// page uses it to size shelves it hasn't built yet, so their places never shift once they are.
//
// Quick picks (layout "grid") and a mixed shelf's songs fill each row across before the next. Quick
// picks has three columns, so 20 songs are 7 rows of 3 with one gap in the last row; fewer only where
// a column would be under 200 pixels. A mixed shelf uses as many columns as fit, up to four rows, then
// scrolls. A positive rowLimit shows the first songs as one full-width list (an artist's Top songs).
var songRowHeight = 64

// Home's quick-access tiles: two to four columns, from the width the page leaves.
var quickTileMinimum = 240
function quickColumns(width) { return Math.max(2, Math.min(4, Theme.columns(width, quickTileMinimum, Theme.space3))) }

function isSong(item) { return (item.kind || "song") === "song" }

function measure(section, width, minimumCardWidth, rowLimit) {
    var items = section.items || []
    var songs = items.filter(isSong).length
    var grid = section.layout === "grid"
    var compact = section.layout === "rows" || grid
    var mixed = !compact && section.layout === "mixed" && songs > 0 && songs < items.length
    var rowMode = compact || mixed
    var rowCount = mixed ? songs : items.length
    if (rowLimit > 0) rowCount = Math.min(rowLimit, rowCount)
    var visibleColumns = Math.max(1, Math.min(rowCount, grid ? 3 : rowCount, Math.floor((width + 28) / ((grid ? 200 : 280) + 28))))
    var gridRows = Math.max(1, Math.ceil(rowCount / visibleColumns))
    var rowsPerColumn = rowLimit > 0 ? rowLimit : grid ? gridRows : mixed ? Math.min(4, gridRows) : 4
    var rowsHeight = (rowLimit > 0 ? rowCount : rowsPerColumn) * songRowHeight
    var cardColumns = Theme.columns(width, minimumCardWidth, Theme.cardGap)
    var cardWidth = Theme.span(width, cardColumns, Theme.cardGap)
    var cardHeight = Theme.cardHeightFor(cardWidth)
    var headingHeight = section.subtitle ? 56 : 40
    var height = mixed ? headingHeight + Theme.space4 + cardHeight + Theme.space6 + rowsHeight
        : headingHeight + (rowMode ? Theme.space1 : Theme.space4) + (rowMode ? rowsHeight : cardHeight)
    return {
        grid: grid, compact: compact, mixed: mixed, rowMode: rowMode, rowCount: rowCount,
        visibleColumns: visibleColumns, gridRows: gridRows, rowsPerColumn: rowsPerColumn, rowsHeight: rowsHeight,
        cardColumns: cardColumns, cardWidth: cardWidth, cardHeight: cardHeight, headingHeight: headingHeight, height: height
    }
}
