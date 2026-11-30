import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

Item {
    id: root
    objectName: "shelf"
    required property var section
    property var profile: ({})
    // A grid shelf (Quick picks) lays every song out at once: no paging, arrows or Play All.
    // A mixed shelf (Listen again) has no Play All either: it would skip the shelf's cards.
    readonly property bool grid: section.layout === "grid"
    property bool compact: section.layout === "rows" || grid
    // A mixed shelf shows its albums, playlists and artists as cards, then its songs as rows.
    readonly property var songItems: (section.items || []).filter(item => (item.kind || "song") === "song")
    readonly property var collectionItems: (section.items || []).filter(item => (item.kind || "song") !== "song")
    readonly property bool mixed: !compact && section.layout === "mixed" && songItems.length > 0 && collectionItems.length > 0
    // Rows fill the first strip of a rows or mixed shelf; cards fill it otherwise.
    readonly property bool rowMode: compact || mixed
    readonly property var rowItems: mixed ? songItems : (section.items || [])
    property bool alwaysShowMore: false
    property string moreLabel: "More"
    // More only appears when it opens something beyond this shelf (an artist's full discography),
    // never to repeat the shelf's own items on a page of their own.
    readonly property bool opensMore: alwaysShowMore || !!section.browseId || !!section.seeAll
    // A positive rowLimit shows the first songs as one full-width list (an artist's Top songs).
    property int rowLimit: 0
    readonly property int rowCount: rowLimit > 0 ? Math.min(rowLimit, rowItems.length) : rowItems.length
    // Quick picks and a mixed shelf's songs fill each row across before the next. Quick picks has three
    // columns, so 20 songs are 7 rows of 3 with one gap in the last row; fewer only where a column would
    // be under 200 pixels. A mixed shelf uses as many columns as fit, up to four rows, then scrolls.
    readonly property bool acrossFirst: rowLimit <= 0 && (grid || mixed)
    readonly property int visibleColumns: Math.max(1, Math.min(rowCount, grid ? 3 : rowCount, Math.floor((width + 28) / ((grid ? 200 : 280) + 28))))
    readonly property int gridRows: Math.max(1, Math.ceil(rowCount / visibleColumns))
    readonly property int gridColumns: Math.max(1, Math.ceil(rowCount / gridRows))
    readonly property int rowsPerColumn: rowLimit > 0 ? rowLimit : grid ? gridRows : mixed ? Math.min(4, gridRows) : 4
    readonly property int columnCount: Math.max(1, Math.ceil(rowCount / rowsPerColumn))
    // The song at a row of a column, in the shelf's own order.
    function rowItemIndex(group, row) { return acrossFirst ? row * columnCount + group : group * rowsPerColumn + row }
    function rowsIn(group) { return acrossFirst ? Math.min(rowsPerColumn, Math.ceil((rowCount - group) / columnCount)) : Math.min(rowsPerColumn, rowCount - group * rowsPerColumn) }
    readonly property real rowsHeight: rowLimit > 0 ? rowCount * 64 : rowsPerColumn * 64
    // Show all opens the full list (the artist's songs playlist) instead of playing the shelf.
    readonly property bool showAll: compact && (!!section.showAll || !!section.seeAll)
    // Paging controls only make sense when part of the shelf is cut off.
    readonly property bool overflowing: cards.contentWidth > cards.width + 1
    // Cards: as many columns as fit, stretched so a page of them fills the width exactly. Pages pass
    // Theme.cardWidthFor(their own width), since breakpoints use the page width.
    property real minimumCardWidth: Theme.cardWidthFor(width)
    readonly property int cardColumns: Theme.columns(width, minimumCardWidth, Theme.cardGap)
    readonly property real cardWidth: Theme.span(width, cardColumns, Theme.cardGap)
    readonly property real cardHeight: Theme.cardHeightFor(cardWidth)
    readonly property real itemWidth: compact && rowLimit > 0 ? cards.width : acrossFirst ? (cards.width - cards.spacing * (Math.min(visibleColumns, columnCount) - 1)) / Math.min(visibleColumns, columnCount) : rowMode ? Math.min(436, Math.max(280, cards.width * 0.53)) : cardWidth
    // Page by whole items and glide there, so arrows never land mid-card.
    function page(direction) {
        var stride = itemWidth + cards.spacing
        var step = Math.max(1, Math.floor((cards.width + cards.spacing) / stride)) * stride
        var minimum = cards.originX
        var maximum = cards.originX + Math.max(0, cards.contentWidth - cards.width)
        var start = glide.running ? glide.to : cards.contentX
        var destination = Math.max(minimum, Math.min(maximum, minimum + Math.round((start - minimum) / stride) * stride + direction * step))
        glide.stop()
        if (appState.reducedMotion) { cards.contentX = destination; return }
        glide.from = cards.contentX
        glide.to = destination
        glide.start()
    }
    // A recycled shelf starts at its first item, not where the shelf it last showed was scrolled to.
    function resetPosition() {
        glide.stop()
        cards.positionViewAtBeginning()
        collections.positionViewAtBeginning()
    }
    NumberAnimation { id: glide; target: cards; property: "contentX"; duration: Theme.motionSlow + 120; easing.type: Easing.OutCubic }
    signal activated(var item)
    signal playRequested(var item)
    signal moreRequested()
    signal playAllRequested()
    implicitHeight: mixed ? heading.height + 16 + cardHeight + 32 + rowsHeight : heading.height + (rowMode ? 4 : 16) + (rowMode ? rowsHeight : cardHeight)
    Row {
        id: heading
        width: parent.width - actions.width - 24
        spacing: Theme.space4
        height: root.section.subtitle ? 56 : 40
        Avatar {
            width: 56; height: 56; visible: !!root.section.subtitle
            source: root.profile.avatar || ""
        }
        Column {
            width: parent.width - (root.section.subtitle ? 72 : 0)
            anchors.verticalCenter: parent.verticalCenter; spacing: Theme.space1
            Text { width: parent.width; visible: !!root.section.subtitle; text: root.section.subtitle || ""; textFormat: Text.PlainText; elide: Text.ElideRight; color: themeState.secondary; font.pixelSize: Theme.body }
            Text { width: parent.width; text: root.section.title || ""; textFormat: Text.PlainText; elide: Text.ElideRight; color: themeState.foreground; font.bold: true; font.pixelSize: Theme.section }
        }
    }
    Row {
        id: actions
        anchors.right: parent.right; anchors.verticalCenter: heading.verticalCenter; spacing: Theme.space4
        AppButton {
            id: more
            objectName: "shelfPrimaryAction"
            // See all opens a Home section's full page (Charts, New releases, a mood).
            text: root.section.seeAll ? "See all" : root.showAll ? "Show all" : root.compact ? "Play All" : root.moreLabel
            visible: root.compact && !root.grid || root.opensMore
            onClicked: root.compact && !root.showAll ? root.playAllRequested() : root.moreRequested()
        }
        IconButton { objectName: "shelfPrevious"; visible: root.overflowing && !root.grid; iconName: "left"; tip: "Previous Items"; outlined: true; size: "md"; enabled: !cards.atXBeginning; onClicked: root.page(-1) }
        IconButton { objectName: "shelfNext"; visible: root.overflowing && !root.grid; iconName: "right"; tip: "More Items"; outlined: true; size: "md"; enabled: !cards.atXEnd; onClicked: root.page(1) }
    }
    ListView {
        // Route views may be replaced immediately; avoid unfinished offscreen delegates.
        cacheBuffer: 0
        id: cards
        reuseItems: true
        anchors.top: root.mixed ? collections.bottom : heading.bottom; anchors.topMargin: root.mixed ? Theme.space6 : root.rowMode ? Theme.space1 : Theme.space4
        width: parent.width; height: root.rowMode ? root.rowsHeight : root.cardHeight
        clip: true; orientation: ListView.Horizontal; spacing: root.rowMode ? Theme.space6 : Theme.cardGap
        model: root.rowMode ? root.columnCount : (root.section.items || [])
        boundsBehavior: Flickable.StopAtBounds
        interactive: !root.grid
        delegate: Loader {
            required property int index
            property var media: root.rowMode ? ({}) : root.section.items[index]
            width: root.itemWidth
            height: cards.height
            sourceComponent: root.rowMode ? rowColumn : mediaCard
            Component {
                id: rowColumn
                Column {
                    property int group: parent.index
                    width: parent.width
                    Repeater {
                        model: Math.max(0, root.rowsIn(parent.group))
                        delegate: SongRow {
                            required property int index
                            width: parent.width
                            media: root.rowItems[root.rowItemIndex(parent.group, index)]
                            number: (root.section.title || "").toLowerCase() === "top songs" ? root.rowItemIndex(parent.group, index) + 1 : 0
                            onActivated: item => root.activated(item)
                        }
                    }
                }
            }
            Component { id: mediaCard; MediaCard { width: parent.width; media: parent.media; onActivated: item => root.activated(item); onPlayRequested: item => root.playRequested(item) } }
        }
    }
    ListView {
        // Route views may be replaced immediately; avoid unfinished offscreen delegates.
        cacheBuffer: 0
        id: collections
        reuseItems: true
        objectName: "shelfCollections"
        visible: root.mixed
        anchors.top: heading.bottom; anchors.topMargin: Theme.space4
        width: parent.width; height: root.mixed ? root.cardHeight : 0
        clip: true; orientation: ListView.Horizontal; spacing: Theme.cardGap
        boundsBehavior: Flickable.StopAtBounds
        model: root.mixed ? root.collectionItems : []
        delegate: MediaCard {
            required property var modelData
            width: root.cardWidth; height: collections.height
            media: modelData
            onActivated: item => root.activated(item)
            onPlayRequested: item => root.playRequested(item)
        }
    }
    // The heading arrows page the songs, so the cards below page with their own edge arrows.
    EdgeArrows { target: collections; visible: root.mixed; step: root.cardColumns * (root.cardWidth + Theme.cardGap) }
}
