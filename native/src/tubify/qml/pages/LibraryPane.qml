import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme
import "../components"

Item {
    id: root
    // How far the floating player bar reaches up into the page; lists scroll their ends clear of it.
    property real bottomInset: 0
    objectName: "libraryPane"
    // Gutters follow the content-width breakpoint and centre the content past its maximum width.
    readonly property var margins: Theme.pageMargins(width, appState.panel !== "")
    property real gutter: margins.left
    readonly property real rightGutter: margins.right
    // Do not incubate delegates for another route while the page is being replaced.
    readonly property bool current: catalogState.route.indexOf("library_") === 0 || catalogState.route === "history"
    property var result: current ? catalogState.data : ({})
    property bool history: catalogState.route === "history"
    property bool rows: history || catalogState.route === "library_songs" || catalogState.route === "library_liked"
    Component {
        id: controls
        Item {
            implicitHeight: root.history ? Theme.pageTop + Theme.pageHeaderHeight + Theme.space5 : toolbar.y + toolbar.height + Theme.space5
            PageHeader {
                objectName: root.history ? "historyHeader" : "libraryHeader"
                y: Theme.pageTop; width: parent.width; height: Theme.pageHeaderHeight
                title: root.history ? "History" : "Library"
                refreshing: catalogState.refreshing
                actions: IconButton {
                    objectName: "libraryRefresh"
                    iconName: "refresh"; tip: root.history ? "Refresh History" : "Refresh Library"
                    enabled: !catalogState.busy
                    onClicked: catalogState.refresh()
                }
            }
            PageToolbar {
                id: toolbar
                y: Theme.pageToolbarY; width: parent.width
                visible: !root.history
                filters: libraryState.sections; filter: libraryState.selectedSection
                onFilterChosen: filter => libraryState.choose(filter)
                searchName: "libraryFilterField"
                searchPlaceholder: "Search your " + libraryState.selectedSection.toLowerCase()
                searchText: catalogState.query
                searchLabel: "Search Library"
                onSearchEdited: text => catalogState.setQuery(text)
                orders: libraryState.orders; order: libraryState.selectedOrder
                sortLabel: "Library sort order"
                onSortChosen: order => libraryState.sort(order)
            }
        }
    }
    readonly property real headerHeight: (rows ? songs : grid).headerItem ? (rows ? songs : grid).headerItem.height : 0
    property list<QtObject> pagers: [
        AutoPager { view: grid; active: root.current; cursor: root.result.cursor },
        AutoPager { view: songs; active: root.current; cursor: root.result.cursor }
    ]
    GridView {
        // Route views may be replaced immediately; avoid unfinished offscreen delegates.
        cacheBuffer: 0
        id: grid
        reuseItems: true
        WheelScroll { view: grid; onScrolled: catalogState.saveScroll(view.contentY) }
        anchors.fill: parent; anchors.leftMargin: root.gutter; anchors.rightMargin: root.rightGutter
        visible: !root.rows; clip: true; bottomMargin: Theme.space6 + root.bottomInset
        // As many columns as fit, with the cards stretched to fill the row exactly.
        property int columns: Theme.columns(width, Theme.cardWidthFor(root.width), Theme.cardGap)
        readonly property real cardWidth: Theme.span(width, columns, Theme.cardGap)
        cellWidth: width / columns; cellHeight: Theme.cardHeightFor(cardWidth) + Theme.cardRowGap
        model: root.current ? catalogState.itemsModel : null; ScrollBar.vertical: ScrollBar { bottomPadding: padding + root.bottomInset }
        header: Loader { width: grid.width; height: item ? item.implicitHeight : 0; sourceComponent: controls }
        delegate: MediaCard {
            required property var modelData
            required property int index
            width: grid.cardWidth; height: Theme.cardHeightFor(width)
            transform: Translate { x: Theme.cellShift(index, grid.columns, Theme.cardGap) }
            media: modelData
            onActivated: item => browseState.open(item)
            onPlayRequested: item => browseState.play(item)
        }
        onContentYChanged: if (moving) catalogState.saveScroll(contentY)
        footer: Column {
            width: grid.width
            LoadingSkeleton { width: parent.width; view: grid; mode: "grid"; minimumCardWidth: Theme.cardWidthFor(root.width) }
            PagingSpinner { width: parent.width }
        }
    }
    ListView {
        // Route views may be replaced immediately; avoid unfinished offscreen delegates.
        cacheBuffer: 0
        id: songs
        reuseItems: true
        WheelScroll { view: songs; onScrolled: catalogState.saveScroll(view.contentY) }
        objectName: "librarySongs"
        anchors.fill: parent; anchors.leftMargin: root.gutter; anchors.rightMargin: root.rightGutter
        visible: root.rows; clip: true; bottomMargin: Theme.space6 + root.bottomInset; model: root.current ? catalogState.itemsModel : null
        ScrollBar.vertical: ScrollBar { bottomPadding: padding + root.bottomInset }
        header: Loader { width: songs.width; height: item ? item.implicitHeight : 0; sourceComponent: controls }
        delegate: SongRow {
            required property var modelData
            width: songs.width; media: modelData
            // History is a log rather than a collection, so it has no numbers to sort by.
            number: root.history || modelData.position === undefined ? 0 : modelData.position + 1
            onActivated: item => browseState.play(item)
        }
        onContentYChanged: if (moving) catalogState.saveScroll(contentY)
        footer: Column {
            width: songs.width
            LoadingSkeleton { width: parent.width; view: songs; mode: "rows" }
            PagingSpinner { width: parent.width }
        }
    }
    // Nothing in the loaded section matches the Library search.
    Text {
        objectName: "libraryNoMatches"
        anchors.horizontalCenter: parent.horizontalCenter; y: root.headerHeight + 64
        width: parent.width - 80
        visible: root.current && !!catalogState.query && !root.history && !catalogState.busy && (root.result.items || []).length > 0 && (root.rows ? songs.count : grid.count) === 0
        text: "No " + libraryState.selectedSection.toLowerCase() + " match “" + catalogState.query + "”."
        textFormat: Text.PlainText; color: themeState.secondary; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter; font.pixelSize: Theme.title
    }
    Column {
        anchors.centerIn: parent; width: parent.width - 80; spacing: Theme.space5
        visible: !catalogState.busy && !(root.result.items || []).length
        Text { width: parent.width; text: catalogState.error || (!accountState.connected && !appState.fixtureMode ? "Connect YouTube Music to browse your library." : root.history ? "No listening history yet." : "Your " + libraryState.selectedSection.toLowerCase() + " will appear here."); textFormat: Text.PlainText; color: themeState.secondary; font.pixelSize: Theme.title; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter }
        AppButton { anchors.horizontalCenter: parent.horizontalCenter; text: "Retry"; visible: !!catalogState.error; onClicked: catalogState.refresh() }
        AppButton { anchors.horizontalCenter: parent.horizontalCenter; variant: "primary"; text: "Connect YouTube Music"; visible: !accountState.connected && !appState.fixtureMode; onClicked: appState.openAccount() }
    }
    property int revision: -1
    function restoreScroll() {
        if (catalogState.busy || revision === catalogState.revision) return
        revision = catalogState.revision
        Qt.callLater(function() { var view = root.rows ? songs : grid; if (catalogState.hasScrollPosition) view.contentY = catalogState.scrollPosition; else view.contentY = view.originY - view.topMargin })
    }
    Component.onCompleted: restoreScroll()
    Connections { target: catalogState; function onChanged() { root.restoreScroll() } }
}
