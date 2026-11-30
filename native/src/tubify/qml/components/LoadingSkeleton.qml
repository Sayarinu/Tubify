import QtQuick
import "../Theme.js" as Theme
import "../ShelfLayout.js" as ShelfLayout

// Placeholder shapes shown beneath a list's real header while its first page loads.
// Use it as (part of) the ListView/GridView footer and pass the view, so the skeleton fills
// the space left under the header without covering it. The "header" mode stands in for a hero's
// kind, title and details instead; give it no view and bind active to the page's own loading state.
Item {
    id: root
    objectName: "loadingSkeleton"
    property Item view: null
    property string mode: "rows"   // "rows", "shelves", "feed" (Home), "grid" or "header"
    // Loading with nothing to show yet; refreshes and further pages keep their content instead.
    property bool active: catalogState.busy && !populated
    readonly property bool populated: !!view && view.count > 0
    // Horizontal inset of the content inside the footer; views that already apply the page
    // gutter through their anchors leave this at 0.
    property real gutter: 0
    property real rightGutter: gutter
    property bool showTitle: false
    // Rows match SongRow: 64px tall, cover inset from the row edge, text after the cover.
    property real rowHeight: 64
    property real coverInset: Theme.space2
    property real coverSize: 48
    property real textInset: coverSize > 0 ? coverInset + coverSize + Theme.space4 : coverInset
    property bool showDuration: false
    // Shelves match Shelf.qml inside a list using shelfSpacing between delegates.
    property real headingHeight: 40
    property real shelfSpacing: Theme.space6
    // Grids and shelves match the page's cards: as many columns as fit, stretched to fill the row.
    // Pass the page's Theme.cardWidthFor(page width), since breakpoints use the page width.
    property real minimumCardWidth: Theme.cardWidthFor(width)
    readonly property int columns: Theme.columns(contentWidth, minimumCardWidth, Theme.cardGap)
    readonly property real cardWidth: Theme.span(contentWidth, columns, Theme.cardGap)
    readonly property real cardHeight: Theme.cardHeightFor(cardWidth)
    readonly property real contentWidth: Math.max(0, width - gutter - rightGutter)
    readonly property real titleHeight: showTitle ? 54 : 0
    // Fill what the viewport has left under the header, so the skeleton never adds scrolling.
    readonly property real available: view ? view.height - view.topMargin - view.bottomMargin - (view.headerItem ? view.headerItem.height : 0) : 0
    // A hero's kind label, title and one line of details, spaced like the hero's own column.
    readonly property real heroHeight: Theme.small + Theme.hero + Theme.body + Theme.space3 * 2
    readonly property real minimumHeight: mode === "header" ? heroHeight : titleHeight + (mode === "rows" ? rowHeight : mode === "grid" ? cardHeight + Theme.cardRowGap : headingHeight + Theme.space4 + cardHeight)
    readonly property color block: themeState.surface
    readonly property int fadeDuration: Theme.duration(Theme.motionMedium, appState.reducedMotion)
    // Height follows loading state, never effective visibility: hiding the page (for example
    // behind the expanded player) must not shrink the list and clamp its scroll position.
    // Once rows arrive the footer collapses at once so a populated list keeps its contentY;
    // the fade-out only plays when loading ends with nothing to show.
    readonly property bool holding: active || !populated && opacity > 0
    implicitHeight: holding ? Math.max(minimumHeight, available) : 0
    visible: holding
    clip: true
    Accessible.role: Accessible.Indicator
    Accessible.name: "Loading"
    Accessible.ignored: !active

    // Fade out once loading ends; the header above is never touched.
    opacity: active ? 1 : 0
    Behavior on opacity { OpacityAnimator { duration: root.fadeDuration } }

    Item {
        id: shapes
        x: root.gutter; width: root.contentWidth; height: root.height
        SequentialAnimation on opacity {
            running: root.visible && !appState.reducedMotion
            loops: Animation.Infinite
            alwaysRunToEnd: false
            NumberAnimation { from: 1; to: 0.5; duration: 750; easing.type: Easing.InOutSine }
            NumberAnimation { from: 0.5; to: 1; duration: 750; easing.type: Easing.InOutSine }
        }

        Rectangle { visible: root.showTitle; y: 12; width: Math.min(parent.width, 320); height: 30; radius: Theme.radiusControl; color: root.block }

        Column {
            y: root.titleHeight; width: parent.width; spacing: 0
            visible: root.mode === "rows"
            Repeater {
                model: root.mode === "rows" ? Math.max(1, Math.ceil((root.height - root.titleHeight) / root.rowHeight)) : 0
                SkeletonRow { width: parent.width; textWidth: root.contentWidth }
            }
        }

        Column {
            y: root.titleHeight; width: parent.width; spacing: root.shelfSpacing
            visible: root.mode === "shelves"
            Repeater {
                model: root.mode === "shelves" ? Math.max(1, Math.ceil((root.height - root.titleHeight + root.shelfSpacing) / (root.headingHeight + Theme.space4 + root.cardHeight + root.shelfSpacing))) : 0
                Column {
                    width: parent.width; spacing: Theme.space4
                    Item { width: parent.width; height: root.headingHeight; Rectangle { anchors.verticalCenter: parent.verticalCenter; width: Math.min(parent.width, 220); height: 26; radius: Theme.radiusControl; color: root.block } }
                    Row {
                        width: parent.width; height: root.cardHeight; spacing: Theme.cardGap; clip: true
                        Repeater {
                            model: root.columns
                            SkeletonCard { width: root.cardWidth; height: root.cardHeight; block: root.block }
                        }
                    }
                }
            }
        }

        // Home: the quick-access tiles, Quick picks' three columns of rows, then shelves of cards.
        Column {
            id: feedShapes
            objectName: "feedSkeleton"
            y: root.titleHeight; width: parent.width; spacing: root.shelfSpacing
            visible: root.mode === "feed"
            readonly property int tileColumns: ShelfLayout.quickColumns(width)
            readonly property int rowColumns: Math.max(1, Math.min(3, Math.floor((width + 28) / 228)))
            Grid {
                columns: parent.tileColumns; columnSpacing: Theme.space3; rowSpacing: Theme.space3
                Repeater {
                    model: root.mode === "feed" ? feedShapes.tileColumns * 2 : 0
                    Rectangle { width: Theme.span(root.contentWidth, feedShapes.tileColumns, Theme.space3); height: Theme.rowSong; radius: Theme.radiusControl; color: root.block }
                }
            }
            Column {
                width: parent.width; spacing: Theme.space1
                Item { width: parent.width; height: root.headingHeight; Rectangle { anchors.verticalCenter: parent.verticalCenter; width: Math.min(parent.width, 220); height: 26; radius: Theme.radiusControl; color: root.block } }
                Row {
                    spacing: Theme.space6
                    Repeater {
                        model: root.mode === "feed" ? feedShapes.rowColumns : 0
                        Column {
                            id: rowColumn
                            readonly property real columnWidth: (root.contentWidth - Theme.space6 * (feedShapes.rowColumns - 1)) / feedShapes.rowColumns
                            Repeater { model: 4; SkeletonRow { width: rowColumn.columnWidth; textWidth: rowColumn.columnWidth } }
                        }
                    }
                }
            }
            Repeater {
                model: root.mode === "feed" ? 2 : 0
                Column {
                    width: parent.width; spacing: Theme.space4
                    Item { width: parent.width; height: root.headingHeight; Rectangle { anchors.verticalCenter: parent.verticalCenter; width: Math.min(parent.width, 220); height: 26; radius: Theme.radiusControl; color: root.block } }
                    Row {
                        width: parent.width; height: root.cardHeight; spacing: Theme.cardGap; clip: true
                        Repeater { model: root.columns; SkeletonCard { width: root.cardWidth; height: root.cardHeight; block: root.block } }
                    }
                }
            }
        }

        Column {
            objectName: "headerSkeleton"
            width: parent.width; spacing: Theme.space3
            visible: root.mode === "header"
            Rectangle { width: Math.min(parent.width, 96); height: Theme.small; radius: height / 2; color: root.block }
            Rectangle { width: Math.min(parent.width, Math.max(160, parent.width * 0.6)); height: Theme.hero; radius: Theme.radiusControl; color: root.block }
            Rectangle { width: Math.min(parent.width, 220); height: Theme.body; radius: height / 2; color: root.block; opacity: 0.7 }
        }

        Grid {
            y: root.titleHeight; columns: root.columns; columnSpacing: Theme.cardGap; rowSpacing: Theme.cardRowGap
            visible: root.mode === "grid"
            Repeater {
                model: root.mode === "grid" ? root.columns * Math.max(1, Math.ceil((root.height - root.titleHeight) / (root.cardHeight + Theme.cardRowGap))) : 0
                SkeletonCard { width: root.cardWidth; height: root.cardHeight; block: root.block }
            }
        }
    }

    // Same frame as SongRow: cover, then a title and a shorter detail line.
    component SkeletonRow: Item {
        id: skeletonRow
        property real textWidth
        height: root.rowHeight
        Rectangle { x: root.coverInset; anchors.verticalCenter: parent.verticalCenter; width: root.coverSize; height: width; radius: Theme.radiusArtSmall; visible: root.coverSize > 0; color: root.block }
        Column {
            x: root.textInset; anchors.verticalCenter: parent.verticalCenter; spacing: Theme.space2
            Rectangle { width: Math.max(0, Math.min(280, skeletonRow.textWidth * 0.4)); height: 12; radius: height / 2; color: root.block }
            Rectangle { width: Math.max(0, Math.min(180, skeletonRow.textWidth * 0.25)); height: 10; radius: height / 2; color: root.block; opacity: 0.7 }
        }
        Rectangle { visible: root.showDuration; anchors.right: parent.right; anchors.rightMargin: Theme.iconButtonLarge + Theme.space2; anchors.verticalCenter: parent.verticalCenter; width: 32; height: 10; radius: height / 2; color: root.block; opacity: 0.7 }
    }

    // Same frame as MediaCard: a full-width square cover with two lines of text beneath.
    component SkeletonCard: Item {
        id: card
        property color block
        Rectangle { id: art; width: parent.width; height: width; radius: Theme.radiusArt; color: card.block }
        Rectangle { y: art.height + 13; width: art.width * 0.7; height: 12; radius: height / 2; color: card.block }
        Rectangle { y: art.height + 34; width: art.width * 0.45; height: 10; radius: height / 2; color: card.block; opacity: 0.7 }
    }
}
