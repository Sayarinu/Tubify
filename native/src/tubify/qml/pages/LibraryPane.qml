import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme
import "../components"

Item {
    id: root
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
            LibraryTabs { id: tabs; width: parent.width; current: "Library"; visible: !root.history }
            // The tabs head the Library sections, so a background refresh runs along their bottom edge.
            RefreshBar { objectName: "libraryRefreshBar"; y: tabs.height; width: parent.width; height: 2; running: !root.history && catalogState.refreshing }
            PageHeader { objectName: "historyHeader"; visible: root.history; width: parent.width; height: 72; title: "History"; refreshing: catalogState.refreshing }
            ListView {
                // Route views may be replaced immediately; avoid unfinished offscreen delegates.
                cacheBuffer: 0
                id: filters
                y: 84; width: parent.width - (sortOrder.visible ? 216 : 0); height: 36
                visible: !root.history; orientation: ListView.Horizontal; spacing: Theme.space3; clip: true
                model: libraryState.sections
                delegate: FilterChip {
                    required property string modelData
                    text: modelData
                    selected: libraryState.selectedSection === modelData
                    onClicked: libraryState.choose(modelData)
                }
            }
            EdgeArrows { target: filters; visible: filters.visible }
            ThemedComboBox {
                id: sortOrder
                x: parent.width - width; y: 84; width: 200; height: 36
                visible: !root.history
                model: libraryState.orders; currentIndex: libraryState.orders.indexOf(libraryState.selectedOrder)
                Accessible.name: "Library sort order"
                onActivated: libraryState.sort(currentText)
            }
            // Filters the section on this page; the search at the top still searches YouTube Music.
            ThemedTextField {
                objectName: "libraryFilterField"
                y: 132; width: Math.min(280, Math.max(160, parent.width * 0.38)); height: 40
                visible: !root.history
                placeholderText: "Search your " + libraryState.selectedSection.toLowerCase()
                text: catalogState.query
                Accessible.name: "Search Library"
                onTextEdited: catalogState.setQuery(text)
                Keys.onEscapePressed: { text = ""; catalogState.setQuery("") }
            }
        }
    }
    readonly property real headerHeight: history ? 96 : 196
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
        visible: !root.rows; clip: true; bottomMargin: Theme.space6
        // As many columns as fit, with the cards stretched to fill the row exactly.
        property int columns: Theme.columns(width, Theme.cardWidthFor(root.width), Theme.cardGap)
        readonly property real cardWidth: Theme.span(width, columns, Theme.cardGap)
        cellWidth: width / columns; cellHeight: Theme.cardHeightFor(cardWidth) + Theme.cardRowGap
        model: root.current ? catalogState.itemsModel : null; ScrollBar.vertical: ScrollBar {}
        header: Loader { width: grid.width; height: root.headerHeight; sourceComponent: controls }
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
        visible: root.rows; clip: true; bottomMargin: Theme.space6; model: root.current ? catalogState.itemsModel : null
        ScrollBar.vertical: ScrollBar {}
        header: Loader { width: songs.width; height: root.headerHeight; sourceComponent: controls }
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
