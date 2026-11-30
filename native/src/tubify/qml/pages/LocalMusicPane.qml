import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import "../Theme.js" as Theme
import "../components"

// Music already on this computer, laid out like Downloads: filter chips, a sort menu, a filter
// field, albums, artists and folders as cards, and every song as a row. Files are played where
// they are; nothing here changes or deletes them.
Item {
    id: root
    objectName: "localMusicPane"
    // Gutters follow the content-width breakpoint and centre the content past its maximum width.
    readonly property var margins: Theme.pageMargins(width, appState.panel !== "")
    property real gutter: margins.left
    readonly property real rightGutter: margins.right
    readonly property bool songs: localState.filter === "Songs"
    readonly property bool empty: localState.initialized && localState.folders.length === 0
    property var selectedFolder: ({})
    property bool blockingShortcuts: removal.opened || folderDialog.visible
    Connections {
        target: localState
        function onFolderRemovalRequested(folder) { root.selectedFolder = folder; removal.open() }
    }
    FolderDialog {
        id: folderDialog
        title: "Choose a Music Folder"
        onAccepted: localState.addFolder(selectedFolder)
    }
    Component {
        id: controls
        Item {
            PageHeader { width: parent.width; height: 52; title: "Local Music" }
            ListView {
                id: filters
                objectName: "localFilters"
                y: 84; width: parent.width - 216; height: 36
                orientation: ListView.Horizontal; spacing: Theme.space3; clip: true
                model: localState.filters
                delegate: FilterChip {
                    required property string modelData
                    text: modelData
                    selected: localState.filter === modelData
                    onClicked: localState.setFilter(modelData)
                }
            }
            EdgeArrows { target: filters }
            ThemedComboBox {
                objectName: "localSortOrder"
                x: parent.width - width; y: 84; width: 200; height: 36
                model: localState.orders; currentIndex: localState.orders.indexOf(localState.order)
                Accessible.name: "Local Music sort order"
                onActivated: localState.sort(currentText)
            }
            ThemedTextField {
                id: filterField
                objectName: "localFilterField"
                y: 132; width: Math.min(280, parent.width * 0.38); height: 40
                placeholderText: "Filter " + localState.filter.toLowerCase()
                text: localState.query
                Accessible.name: "Filter Local Music"
                onTextEdited: localState.setQuery(text)
                Keys.onEscapePressed: { text = ""; localState.setQuery("") }
            }
            Text {
                objectName: "localSummary"
                anchors.left: filterField.right; anchors.leftMargin: Theme.space4
                anchors.right: folderActions.left; anchors.rightMargin: Theme.space3
                anchors.verticalCenter: filterField.verticalCenter
                text: localState.scanning ? localState.scanLabel : localState.summary
                textFormat: Text.PlainText; color: themeState.secondary; elide: Text.ElideRight; font.pixelSize: Theme.body
            }
            Row {
                id: folderActions
                anchors.right: parent.right; anchors.verticalCenter: filterField.verticalCenter; spacing: Theme.space2
                IconButton {
                    objectName: "localRescan"
                    iconName: "refresh"; tip: localState.scanning ? "Scanning Local Music" : "Rescan Local Music"
                    enabled: !localState.scanning && localState.folders.length > 0
                    onClicked: localState.rescan(-1)
                }
                AppButton {
                    objectName: "localAddFolder"
                    anchors.verticalCenter: parent.verticalCenter
                    iconName: "folderPlus"
                    text: "Add Folder"
                    onClicked: folderDialog.open()
                }
            }
            // Scan progress; it fills in place, so rows below never move.
            Rectangle {
                objectName: "localScanProgress"
                y: 180; width: parent.width; height: 3; radius: height / 2
                color: themeState.border
                opacity: localState.scanning ? 1 : 0
                Behavior on opacity { enabled: !appState.reducedMotion; NumberAnimation { duration: Theme.motionFast } }
                Rectangle {
                    height: parent.height; radius: parent.radius; color: themeState.accent
                    width: parent.width * Math.max(0.02, Math.min(1, localState.scanProgress))
                    Behavior on width { enabled: !appState.reducedMotion; NumberAnimation { duration: Theme.motionFast } }
                }
            }
            Text {
                objectName: "localMessage"
                y: 190; width: parent.width
                visible: !!localState.message
                text: localState.message
                textFormat: Text.PlainText; color: themeState.secondary; elide: Text.ElideRight; font.pixelSize: Theme.small
            }
        }
    }
    GridView {
        id: grid
        reuseItems: true
        objectName: "localGrid"
        WheelScroll { view: grid }
        anchors.fill: parent; anchors.leftMargin: root.gutter; anchors.rightMargin: root.rightGutter
        visible: !root.songs && !root.empty; clip: true; bottomMargin: Theme.space6
        // As many columns as fit, with the cards stretched to fill the row exactly.
        property int columns: Theme.columns(width, Theme.cardWidthFor(root.width), Theme.cardGap)
        readonly property real cardWidth: Theme.span(width, columns, Theme.cardGap)
        cellWidth: width / columns; cellHeight: Theme.cardHeightFor(cardWidth) + Theme.cardRowGap
        model: localState.cardsModel; ScrollBar.vertical: ScrollBar {}
        header: Loader { width: grid.width; height: 216; sourceComponent: controls; active: grid.visible }
        delegate: MediaCard {
            required property var modelData
            required property int index
            width: grid.cardWidth; height: Theme.cardHeightFor(width)
            transform: Translate { x: Theme.cellShift(index, grid.columns, Theme.cardGap) }
            media: modelData
            onActivated: localState.open(modelData.key)
            onPlayRequested: localState.play(modelData.key, false)
        }
    }
    ListView {
        id: songList
        reuseItems: true
        objectName: "localSongs"
        WheelScroll { view: songList }
        anchors.fill: parent; anchors.leftMargin: root.gutter; anchors.rightMargin: root.rightGutter
        visible: root.songs && !root.empty; clip: true; bottomMargin: Theme.space6
        model: localState.songsModel
        ScrollBar.vertical: ScrollBar {}
        header: Loader { width: songList.width; height: 216; sourceComponent: controls; active: songList.visible }
        delegate: SongRow {
            required property var modelData
            required property int index
            width: songList.width; media: modelData
            onActivated: localState.playSongs(index)
        }
    }
    Text {
        anchors.horizontalCenter: parent.horizontalCenter; y: 260
        width: parent.width - 80
        visible: !root.empty && localState.initialized && localState.count === 0
        text: localState.query ? "No " + localState.filter.toLowerCase() + " match “" + localState.query + "”." : localState.scanning ? "Looking for music…" : "No " + localState.filter.toLowerCase() + " in your music folders yet."
        textFormat: Text.PlainText; color: themeState.secondary; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter; font.pixelSize: Theme.title
    }
    // First run: no folders chosen yet.
    Item {
        anchors.fill: parent
        visible: root.empty
        PageHeader { x: root.gutter; width: parent.width - root.gutter - root.rightGutter; height: 52; title: "Local Music" }
        Column {
            objectName: "localEmptyState"
            anchors.centerIn: parent; width: Math.min(520, parent.width - 80); spacing: Theme.space4
            Text { width: parent.width; text: "Play Your Own Music"; color: themeState.foreground; font.bold: true; font.pixelSize: Theme.page; horizontalAlignment: Text.AlignHCenter }
            Text { width: parent.width; text: "Add a folder with music you already have. Tubify plays the files where they are and never changes them."; color: themeState.secondary; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter; font.pixelSize: Theme.title }
            AppButton {
                objectName: "localAddFirstFolder"
                anchors.horizontalCenter: parent.horizontalCenter
                text: "Add Music Folder"; variant: "primary"
                onClicked: folderDialog.open()
            }
        }
    }
    ThemedDialog {
        id: removal
        objectName: "localFolderRemovalDialog"
        parent: Overlay.overlay
        width: Math.min(460, root.width - 48)
        title: "Remove Folder?"
        contentItem: ColumnLayout {
            spacing: Theme.space4
            Label {
                Layout.fillWidth: true
                text: "Stop listing “" + (root.selectedFolder.name || "this folder") + "” in Local Music? " + (root.selectedFolder.songs || 0).toLocaleString() + " songs will disappear from Tubify. The files stay where they are and aren't changed."
                textFormat: Text.PlainText; color: themeState.foreground; wrapMode: Text.Wrap
            }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                AppButton { text: "Cancel"; onClicked: removal.reject() }
                AppButton { text: "Remove Folder"; variant: "primary"; onClicked: removal.accept() }
            }
        }
        onAccepted: localState.removeFolder(root.selectedFolder.id)
    }
}
