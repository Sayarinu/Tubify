import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../Theme.js" as Theme
import "../components"
import "../settings"

// Laid out like Library: filter chips and a sort menu, playlists and albums as cards,
// and every downloaded song as a row.
Item {
    id: root
    objectName: "downloadsPane"
    // Gutters follow the content-width breakpoint and centre the content past its maximum width.
    readonly property var margins: Theme.pageMargins(width, appState.panel !== "")
    property real gutter: margins.left
    readonly property real rightGutter: margins.right
    readonly property bool songs: downloadsState.filter === "Songs"
    property var selectedEntry: ({})
    property bool blockingShortcuts: removal.opened
    function songCount(entry) { return entry.total + (entry.total === 1 ? " song" : " songs") }
    // Saved audio files are reported after the download itself.
    function filesLabel(entry) {
        var files = entry.files
        if (!files) return ""
        if (files.state === "saved") return " · Files saved"
        if (files.state === "saving") return " · Saving files · " + files.saved + " of " + files.total
        if (files.state === "pending") return entry.state === "complete" ? " · Saving files" : ""
        if (files.state === "failed") return " · Files not saved"
        return ""
    }
    function stateLabel(entry) { return downloadLabel(entry) + filesLabel(entry) }
    function downloadLabel(entry) {
        if (entry.state === "complete") return entry.error ? "Downloaded · " + entry.ready + " of " + songCount(entry) : "Downloaded · " + songCount(entry)
        if (entry.state === "damaged") return "Repair needed · " + entry.ready + " of " + entry.total + " available"
        if (entry.state === "downloading") return "Downloading · " + Math.round(entry.progress * 100) + "%"
        if (entry.state === "queued") return "Waiting to download · " + songCount(entry)
        if (entry.state === "cancelled") return "Cancelled · " + entry.ready + " of " + entry.total + " available"
        return entry.error || "Download stopped · Retry to continue"
    }
    Connections {
        target: downloadsState
        function onRemovalRequested(entry) { root.selectedEntry = entry; removal.open() }
    }
    Component {
        id: controls
        Item {
            id: toolbar
            // Wide enough for the search beside the sort order; otherwise it takes a row of its own.
            readonly property bool roomy: width >= 640
            LibraryTabs { width: parent.width; current: "Downloads" }
            ListView {
                id: filters
                objectName: "downloadFilters"
                y: 84; width: (toolbar.roomy ? filterField.x : sortOrder.x) - Theme.space4; height: 36
                orientation: ListView.Horizontal; spacing: Theme.space3; clip: true
                model: downloadsState.filters
                delegate: FilterChip {
                    required property string modelData
                    text: modelData
                    selected: downloadsState.filter === modelData
                    onClicked: downloadsState.setFilter(modelData)
                }
            }
            EdgeArrows { target: filters }
            ThemedComboBox {
                id: sortOrder
                objectName: "downloadSortOrder"
                x: moreActions.x - Theme.space3 - width; y: 84; width: 200; height: 36
                model: downloadsState.orders; currentIndex: downloadsState.orders.indexOf(downloadsState.order)
                Accessible.name: "Downloads sort order"
                onActivated: downloadsState.sort(currentText)
            }
            // Filters this page's downloads, beside the sort order; the search at the top still searches YouTube Music.
            ThemedTextField {
                id: filterField
                objectName: "downloadFilterField"
                x: toolbar.roomy ? sortOrder.x - Theme.space3 - width : 0
                y: toolbar.roomy ? sortOrder.y + (sortOrder.height - height) / 2 : 132
                width: toolbar.roomy ? Math.min(260, Math.max(160, parent.width * 0.28)) : parent.width
                height: 40
                placeholderText: "Search downloaded " + downloadsState.filter.toLowerCase()
                text: downloadsState.query
                Accessible.name: "Search Downloads"
                onTextEdited: downloadsState.setQuery(text)
                Keys.onEscapePressed: { text = ""; downloadsState.setQuery("") }
            }
            // Every page action lives in this menu, after the sort order; its badge counts the downloads that failed.
            // Where downloads are kept, and the space they use, are in Settings → Downloads.
            IconButton {
                id: moreActions
                objectName: "downloadsMore"
                x: parent.width - width
                y: sortOrder.y + (sortOrder.height - height) / 2
                iconName: "more"
                tip: downloadsState.retryableCount > 0 ? "More Download Options · " + downloadsState.retryableCount + " failed" : "More Download Options"
                onClicked: moreMenu.popup(moreActions, moreActions.width - moreMenu.implicitWidth, moreActions.height, null)
                // Inside the button's right edge: the page clips there, right beside an open panel.
                CountBadge { objectName: "downloadsMoreBadge"; x: parent.width - width; y: -2; count: downloadsState.retryableCount }
                ThemedMenu {
                    id: moreMenu
                    implicitWidth: 252
                    ContextMenuItem {
                        objectName: "retryFailedDownloads"
                        text: "Retry Failed (" + downloadsState.retryableCount + ")"
                        visible: downloadsState.retryableCount > 0; height: visible ? implicitHeight : 0
                        Accessible.description: "Download every failed song and audio file again"
                        onTriggered: downloadsState.retryFailed()
                    }
                    ContextMenuItem {
                        objectName: "downloadAllPlaylists"
                        text: "Download All Playlists"
                        enabled: (accountState.connected || appState.fixtureMode) && appState.playlists.length > 0
                        onTriggered: downloadsState.downloadAll(appState.playlists)
                    }
                    ContextMenuItem { objectName: "refreshDownloads"; text: "Refresh Download Status"; onTriggered: downloadsState.refresh() }
                    ThemedMenuSeparator {}
                    ContextMenuItem { text: "Open Audio Files Folder"; onTriggered: downloadsState.openFilesFolder() }
                    ContextMenuItem {
                        objectName: "deleteAllAudioFiles"
                        text: "Delete Audio Files…"
                        enabled: downloadsState.savedFileCount > 0
                        Accessible.description: "Delete every audio file Tubify saved"
                        onTriggered: downloadsState.requestAllFilesDeletion()
                    }
                }
            }
            implicitHeight: (toolbar.roomy ? sortOrder.y + sortOrder.height : filterField.y + filterField.height) + 24
        }
    }
    GridView {
        id: grid
        reuseItems: true
        objectName: "downloadsGrid"
        WheelScroll { view: grid }
        anchors.fill: parent; anchors.leftMargin: root.gutter; anchors.rightMargin: root.rightGutter
        visible: !root.songs; clip: true; bottomMargin: Theme.space6
        // As many columns as fit, with the cards stretched to fill the row exactly.
        property int columns: Theme.columns(width, Theme.cardWidthFor(root.width), Theme.cardGap)
        readonly property real cardWidth: Theme.span(width, columns, Theme.cardGap)
        cellWidth: width / columns; cellHeight: Theme.cardHeightFor(cardWidth) + Theme.cardRowGap
        model: downloadsState.collectionsModel; ScrollBar.vertical: ScrollBar {}
        header: Loader { width: grid.width; height: item ? item.implicitHeight : 220; sourceComponent: controls; active: grid.visible }
        delegate: MediaCard {
            required property var modelData
            required property int index
            width: grid.cardWidth; height: Theme.cardHeightFor(width)
            transform: Translate { x: Theme.cellShift(index, grid.columns, Theme.cardGap) }
            // The subtitle carries the download's progress or outcome.
            media: Object.assign({}, modelData, {artist: root.stateLabel(modelData)})
            menuContext: ({downloadKey: modelData.key})
            onActivated: downloadsState.open(modelData.key)
            onPlayRequested: downloadsState.play(modelData.key, false)
        }
    }
    ListView {
        id: songList
        reuseItems: true
        objectName: "downloadsSongs"
        WheelScroll { view: songList }
        anchors.fill: parent; anchors.leftMargin: root.gutter; anchors.rightMargin: root.rightGutter
        visible: root.songs; clip: true; bottomMargin: Theme.space6
        model: downloadsState.songsModel
        ScrollBar.vertical: ScrollBar {}
        header: Loader { width: songList.width; height: item ? item.implicitHeight : 220; sourceComponent: controls; active: songList.visible }
        delegate: SongRow {
            required property var modelData
            required property int index
            width: songList.width; media: modelData
            onActivated: downloadsState.playSongs(index)
        }
    }
    Column {
        anchors.centerIn: parent; width: parent.width - 80; spacing: Theme.space4
        visible: downloadsState.count === 0
        Text { width: parent.width; visible: !downloadsState.query; text: "Music Wherever You Go"; color: themeState.foreground; font.bold: true; font.pixelSize: Theme.page; horizontalAlignment: Text.AlignHCenter }
        Text { width: parent.width; text: downloadsState.query && downloadsState.collections.length ? "No downloaded " + downloadsState.filter.toLowerCase() + " match “" + downloadsState.query + "”." : downloadsState.collections.length ? "No downloaded " + downloadsState.filter.toLowerCase() + " yet." : "Download songs, albums and playlists from their menus.\nCompleted music stays available offline."; color: themeState.secondary; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter; font.pixelSize: Theme.title }
    }
    ThemedDialog {
        id: removal
        objectName: "downloadRemovalDialog"
        parent: Overlay.overlay
        width: Math.min(460, root.width - 48)
        title: "Remove Download?"
        contentItem: ColumnLayout {
            spacing: Theme.space4
            Label { Layout.fillWidth: true; text: "Remove “" + (root.selectedEntry.title || "this music") + "” from this device? Songs used by another download will stay."; textFormat: Text.PlainText; color: themeState.foreground; wrapMode: Text.Wrap }
            // Saved audio files stay unless the person chooses to delete them too.
            SettingsCheckBox {
                id: alsoFiles
                objectName: "removeAlsoDeletesFiles"
                Layout.fillWidth: true
                visible: !!(root.selectedEntry.files && root.selectedEntry.files.state === "saved")
                text: "Also delete its audio files"
            }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                AppButton { text: "Cancel"; onClicked: removal.reject() }
                AppButton { text: "Remove"; variant: "primary"; onClicked: removal.accept() }
            }
        }
        onAboutToShow: alsoFiles.checked = false
        onAccepted: downloadsState.remove(root.selectedEntry.key, alsoFiles.visible && alsoFiles.checked)
    }
}
