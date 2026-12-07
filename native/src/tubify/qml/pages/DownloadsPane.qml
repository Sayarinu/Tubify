import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../Theme.js" as Theme
import "../components"
import "../settings"

// Laid out like Library: the shared toolbar, playlists and albums as cards,
// and every downloaded song as a row.
Item {
    id: root
    // How far the floating player bar reaches up into the page; lists scroll their ends clear of it.
    property real bottomInset: 0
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
    // A finished download says only whether its audio files are saved; counts run off the card.
    function stateLabel(entry) {
        if (entry.state === "complete" && entry.files && entry.files.state === "saved") return "Downloaded - Local"
        return downloadLabel(entry) + filesLabel(entry)
    }
    function downloadLabel(entry) {
        if (entry.state === "complete") return "Downloaded"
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
            implicitHeight: toolbar.y + toolbar.height + Theme.space5
            // The page header is the one place on the page that counts failed downloads.
            PageHeader {
                objectName: "downloadsHeader"
                y: Theme.pageTop; width: parent.width; height: Theme.pageHeaderHeight
                title: "Downloads"
                Accessible.name: downloadsState.retryableCount > 0 ? title + ", " + downloadsState.retryableCount + " failed" : title
                count: downloadsState.retryableCount
                actions: IconButton {
                    objectName: "refreshDownloads"
                    iconName: "refresh"; tip: "Refresh Download Status"
                    onClicked: downloadsState.refresh()
                }
            }
            PageToolbar {
                id: toolbar
                y: Theme.pageToolbarY; width: parent.width
                filters: downloadsState.filters; filter: downloadsState.filter
                filtersName: "downloadFilters"
                onFilterChosen: filter => downloadsState.setFilter(filter)
                searchName: "downloadFilterField"
                searchPlaceholder: "Search downloaded " + downloadsState.filter.toLowerCase()
                searchText: downloadsState.query
                searchLabel: "Search Downloads"
                onSearchEdited: text => downloadsState.setQuery(text)
                orders: downloadsState.orders; order: downloadsState.order
                sortName: "downloadSortOrder"
                sortLabel: "Downloads sort order"
                onSortChosen: order => downloadsState.sort(order)
                // The rest of the page's actions live in this menu.
                // Where downloads are kept, and the space they use, are in Settings → Downloads.
                actions: IconButton {
                    id: moreActions
                    objectName: "downloadsMore"
                    anchors.verticalCenter: parent.verticalCenter
                    iconName: "more"
                    tip: "More Download Options"
                    onClicked: moreMenu.popup(moreActions, moreActions.width - moreMenu.implicitWidth, moreActions.height, null)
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
            }
        }
    }
    GridView {
        id: grid
        reuseItems: true
        objectName: "downloadsGrid"
        WheelScroll { view: grid }
        anchors.fill: parent; anchors.leftMargin: root.gutter; anchors.rightMargin: root.rightGutter
        visible: !root.songs; clip: true; bottomMargin: Theme.space6 + root.bottomInset
        // As many columns as fit, with the cards stretched to fill the row exactly.
        property int columns: Theme.columns(width, Theme.cardWidthFor(root.width), Theme.cardGap)
        readonly property real cardWidth: Theme.span(width, columns, Theme.cardGap)
        cellWidth: width / columns; cellHeight: Theme.cardHeightFor(cardWidth) + Theme.cardRowGap
        model: downloadsState.collectionsModel; ScrollBar.vertical: ScrollBar { bottomPadding: padding + root.bottomInset }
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
        footer: LoadingSkeleton { width: grid.width; view: grid; mode: "grid"; minimumCardWidth: Theme.cardWidthFor(root.width); active: !downloadsState.initialized && !populated }
    }
    ListView {
        id: songList
        reuseItems: true
        objectName: "downloadsSongs"
        WheelScroll { view: songList }
        anchors.fill: parent; anchors.leftMargin: root.gutter; anchors.rightMargin: root.rightGutter
        visible: root.songs; clip: true; bottomMargin: Theme.space6 + root.bottomInset
        model: downloadsState.songsModel
        ScrollBar.vertical: ScrollBar { bottomPadding: padding + root.bottomInset }
        header: Loader { width: songList.width; height: item ? item.implicitHeight : 220; sourceComponent: controls; active: songList.visible }
        delegate: SongRow {
            required property var modelData
            required property int index
            width: songList.width; media: modelData
            onActivated: downloadsState.playSongs(index)
        }
        footer: LoadingSkeleton { width: songList.width; view: songList; active: !downloadsState.initialized && !populated }
    }
    Column {
        anchors.centerIn: parent; anchors.verticalCenterOffset: -root.bottomInset / 2; width: parent.width - 80; spacing: Theme.space4
        visible: downloadsState.initialized && downloadsState.count === 0
        Text { width: parent.width; visible: !downloadsState.query; text: "Music Wherever You Go"; color: themeState.foreground; font.bold: true; font.pixelSize: Theme.page; font.capitalization: Font.Capitalize; horizontalAlignment: Text.AlignHCenter }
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
