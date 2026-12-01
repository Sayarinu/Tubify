import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme
import "../ShelfLayout.js" as ShelfLayout

Item {
    id: root
    objectName: "shelf"
    required property var section
    property var profile: ({})
    // A grid shelf (Quick picks) lays every song out at once: no paging, arrows or Play All.
    // A mixed shelf (songs and collections) has no Play All either: it would skip the shelf's cards.
    // Sizes come from ShelfLayout, which pages also use to place shelves they haven't built.
    readonly property var geometry: ShelfLayout.measure(section, width, minimumCardWidth, rowLimit)
    readonly property bool grid: geometry.grid
    readonly property bool compact: geometry.compact
    // A mixed shelf shows its albums, playlists and artists as cards, then its songs as rows.
    readonly property var songItems: (section.items || []).filter(item => (item.kind || "song") === "song")
    readonly property var collectionItems: (section.items || []).filter(item => (item.kind || "song") !== "song")
    readonly property bool mixed: geometry.mixed
    // Rows fill the first strip of a rows or mixed shelf; cards fill it otherwise.
    readonly property bool rowMode: geometry.rowMode
    readonly property var rowItems: mixed ? songItems : (section.items || [])
    property bool alwaysShowMore: false
    property string moreLabel: "More"
    // More only appears when it opens something beyond this shelf (an artist's full discography),
    // never to repeat the shelf's own items on a page of their own.
    readonly property bool opensMore: alwaysShowMore || !!section.browseId || !!section.seeAll
    // A positive rowLimit shows the first songs as one full-width list (an artist's Top songs).
    property int rowLimit: 0
    readonly property int rowCount: geometry.rowCount
    // Quick picks and a mixed shelf's songs fill each row across before the next (see ShelfLayout.js).
    readonly property bool acrossFirst: rowLimit <= 0 && (grid || mixed)
    readonly property int visibleColumns: geometry.visibleColumns
    readonly property int gridRows: geometry.gridRows
    readonly property int gridColumns: Math.max(1, Math.ceil(rowCount / gridRows))
    readonly property int rowsPerColumn: geometry.rowsPerColumn
    readonly property int columnCount: Math.max(1, Math.ceil(rowCount / rowsPerColumn))
    // The song at a row of a column, in the shelf's own order.
    function rowItemIndex(group, row) { return acrossFirst ? row * columnCount + group : group * rowsPerColumn + row }
    function rowsIn(group) { return acrossFirst ? Math.min(rowsPerColumn, Math.ceil((rowCount - group) / columnCount)) : Math.min(rowsPerColumn, rowCount - group * rowsPerColumn) }
    readonly property real rowsHeight: geometry.rowsHeight
    // Charts and an artist's Top songs number their songs.
    readonly property bool numbered: section.seeAll === "charts" || (section.title || "").toLowerCase() === "top songs"
    // Show all opens the full list (the artist's songs playlist) instead of playing the shelf.
    readonly property bool showAll: compact && (!!section.showAll || !!section.seeAll)
    // Paging controls only make sense when part of the shelf is cut off. A mixed shelf's heading
    // arrows page its cards and its songs together.
    readonly property bool overflowing: cards.contentWidth > cards.width + 1 || mixed && collections.contentWidth > collections.width + 1
    readonly property bool atBeginning: cards.atXBeginning && (!mixed || collections.atXBeginning)
    readonly property bool atEnd: cards.atXEnd && (!mixed || collections.atXEnd)
    // Cards: as many columns as fit, stretched so a page of them fills the width exactly. Pages pass
    // Theme.cardWidthFor(their own width), since breakpoints use the page width.
    property real minimumCardWidth: Theme.cardWidthFor(width)
    readonly property int cardColumns: geometry.cardColumns
    readonly property real cardWidth: geometry.cardWidth
    readonly property real cardHeight: geometry.cardHeight
    readonly property real itemWidth: compact && rowLimit > 0 ? cards.width : acrossFirst ? (cards.width - cards.spacing * (Math.min(visibleColumns, columnCount) - 1)) / Math.min(visibleColumns, columnCount) : rowMode ? Math.min(436, Math.max(280, cards.width * 0.53)) : cardWidth
    // Page by whole items and glide there, so arrows never land mid-card.
    function page(direction) {
        pageList(cards, glide, itemWidth, direction)
        if (mixed) pageList(collections, collectionsGlide, cardWidth, direction)
    }
    function pageList(list, animation, width, direction) {
        var stride = width + list.spacing
        var step = Math.max(1, Math.floor((list.width + list.spacing) / stride)) * stride
        var minimum = list.originX
        var maximum = list.originX + Math.max(0, list.contentWidth - list.width)
        var start = animation.running ? animation.to : list.contentX
        var destination = Math.max(minimum, Math.min(maximum, minimum + Math.round((start - minimum) / stride) * stride + direction * step))
        animation.stop()
        if (appState.reducedMotion) { list.contentX = destination; return }
        animation.from = list.contentX
        animation.to = destination
        animation.start()
    }
    // A recycled shelf starts at its first item, not where the shelf it last showed was scrolled to.
    function resetPosition() {
        glide.stop()
        collectionsGlide.stop()
        cards.positionViewAtBeginning()
        collections.positionViewAtBeginning()
    }
    NumberAnimation { id: glide; target: cards; property: "contentX"; duration: Theme.motionSlow + 120; easing.type: Easing.OutCubic }
    NumberAnimation { id: collectionsGlide; target: collections; property: "contentX"; duration: Theme.motionSlow + 120; easing.type: Easing.OutCubic }
    // Stop both glides before the lists go: a shelf torn down mid-glide otherwise crashes in Qt.
    Component.onDestruction: { glide.stop(); collectionsGlide.stop() }
    signal activated(var item)
    signal playRequested(var item)
    signal moreRequested()
    signal playAllRequested()
    implicitHeight: geometry.height
    Row {
        id: heading
        width: parent.width - actions.width - 24
        spacing: Theme.space4
        height: root.geometry.headingHeight
        Avatar {
            width: 56; height: 56; visible: !!root.section.subtitle
            source: root.profile.avatar || ""
        }
        Column {
            width: parent.width - (root.section.subtitle ? 72 : 0)
            anchors.verticalCenter: parent.verticalCenter; spacing: Theme.space1
            Text { width: parent.width; visible: !!root.section.subtitle; text: root.section.subtitle || ""; textFormat: Text.PlainText; elide: Text.ElideRight; color: themeState.secondary; font.pixelSize: Theme.body }
            Text { width: parent.width; text: root.section.title || ""; textFormat: Text.PlainText; elide: Text.ElideRight; color: themeState.foreground; font.bold: true; font.pixelSize: Theme.section; font.capitalization: Font.AllUppercase }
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
        IconButton { objectName: "shelfPrevious"; visible: root.overflowing && !root.grid; iconName: "left"; tip: "Previous Items"; outlined: true; size: "md"; enabled: !root.atBeginning; onClicked: root.page(-1) }
        IconButton { objectName: "shelfNext"; visible: root.overflowing && !root.grid; iconName: "right"; tip: "More Items"; outlined: true; size: "md"; enabled: !root.atEnd; onClicked: root.page(1) }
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
                            number: root.numbered ? root.rowItemIndex(parent.group, index) + 1 : 0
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
}
