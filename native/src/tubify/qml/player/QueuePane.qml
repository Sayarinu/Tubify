import QtQuick
import QtQuick.Controls
import QtQuick.Window
import "../Theme.js" as Theme
import "../components"

Item {
    id: root
    objectName: "queuePane"
    property real gutter: Theme.space4
    // The colour the pane sits on, for what it draws over its rows.
    property color backing: themeState.surface
    property bool onTint: false
    property var draggedTrack: ({})
    property string draggingKey: ""
    property string dropKey: ""
    property string dropTargetList: ""
    property int dropIndex: -1
    property bool dropAfter: false
    property bool dropToManual: false
    property point dragPosition: Qt.point(0, 0)
    property point lastHandlePosition: Qt.point(0, 0)
    // Rows come from Python and change one by one; the model follows the queue only while a pane watches it.
    readonly property var queueModel: playerState.queueModel
    readonly property var currentEntry: queueModel.current
    readonly property bool dragging: draggingKey.length > 0
    // Every row, the pinned one included, keeps this slot at the right edge so trailing controls share one column.
    readonly property real handleSlot: Theme.space5
    // Pending additions show here rather than as a toast while the queue is open.
    readonly property var inlineMessages: browseState.queueBusy ? [browseState.queueMessage] : []
    Component.onCompleted: queueModel.watch()
    Component.onDestruction: queueModel.release()
    // An empty "Next in queue" section stays hidden; while dragging, the drop band stands in for it.
    Binding { target: root.queueModel; property: "manualBusy"; value: browseState.queueBusy }

    function clearDrop() {
        dropKey = ""
        dropTargetList = ""
        dropIndex = -1
        dropAfter = false
        dropToManual = false
    }
    function updateDrag(sceneX, sceneY) {
        dragPosition = root.mapFromItem(null, sceneX, sceneY)
        clearDrop()
        var point = queueList.mapFromItem(null, sceneX, sceneY)
        if (point.x < 0 || point.x > queueList.width || point.y < 0 || point.y > queueList.height) return
        if (point.y < dropBand.height) {
            dropToManual = true
            return
        }
        var contentY = point.y + queueList.contentY
        var index = queueList.indexAt(point.x + queueList.contentX, contentY)
        var row = index >= 0 ? queueModel.row(index) : null
        if (!row || !(row.rowType || row.key)) return
        if (row.rowType === "manualHeading") {
            dropToManual = true
            return
        }
        if (row.rowType || (draggedTrack.group === "Next in queue" && row.group !== "Next in queue")) return
        dropIndex = index
        dropKey = row.key
        dropTargetList = row.group === "Next in queue" ? "queue" : "next"
        var item = queueList.itemAtIndex(index)
        dropAfter = !!item && contentY >= item.y + item.height / 2
    }
    function beginDrag(track, sceneX, sceneY) {
        draggingKey = track.key
        draggedTrack = track
        updateDrag(sceneX, sceneY)
    }
    function appendToManual(key) {
        playerState.moveToManual(key, queueModel.lastManualKey(), true)
    }
    function finishDrag(sourceKey, sceneX, sceneY) {
        if (!sourceKey || !draggingKey) return
        updateDrag(sceneX, sceneY)
        var targetKey = dropKey
        var manual = dropToManual || dropTargetList === "queue"
        var append = dropToManual
        var after = dropAfter
        draggingKey = ""
        draggedTrack = ({})
        clearDrop()
        if (append) appendToManual(sourceKey)
        else if (manual) playerState.moveToManual(sourceKey, targetKey, after)
        else if (targetKey && targetKey !== sourceKey) {
            // Source rows are contiguous, so the row at the destination is a source song or the move is out of range.
            var from = queueModel.indexOfKey(sourceKey)
            var to = queueModel.indexOfKey(targetKey)
            var destination = queueModel.row(to + (after ? 1 : 0) - (from < to ? 1 : 0))
            if (from >= 0 && to >= 0 && destination.key && destination.group !== "Next in queue") playerState.moveToKey(sourceKey, destination.key)
        }
    }
    HoverHandler {
        enabled: root.draggingKey.length > 0
        onPointChanged: root.updateDrag(point.scenePosition.x, point.scenePosition.y)
    }
    Timer {
        interval: 16
        repeat: true
        running: root.draggingKey.length > 0
        onTriggered: {
            var point = queueList.mapFromItem(root, root.dragPosition.x, root.dragPosition.y)
            if (point.x < 0 || point.x > queueList.width || point.y < 0 || point.y > queueList.height) return
            var delta = point.y < 32 ? -8 : point.y > queueList.height - 32 ? 8 : 0
            if (!delta) return
            queueList.contentY = Math.max(queueList.originY, Math.min(queueList.originY + Math.max(0, queueList.contentHeight - queueList.height), queueList.contentY + delta))
            var scene = root.mapToItem(null, root.dragPosition.x, root.dragPosition.y)
            root.updateDrag(scene.x, scene.y)
        }
    }

    // Count, length and Autoplay sit above the pinned song in the dock and in the tray alike: the
    // dock header's tabs leave too little room for them at the narrowest panel widths.
    Item {
        id: queueHeader
        objectName: "queueHeaderBar"
        x: root.gutter
        width: queueList.width
        height: autoplaySwitch.height
        Text {
            objectName: "queueSummary"
            anchors.left: parent.left
            anchors.right: savedQueuesButton.left; anchors.rightMargin: Theme.space1
            anchors.verticalCenter: parent.verticalCenter
            text: root.queueModel.summary
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: themeState.textSecondary
            font.pixelSize: Theme.small
        }
        IconButton {
            id: savedQueuesButton
            objectName: "openSavedQueues"
            anchors.right: autoplaySwitch.left; anchors.rightMargin: Theme.space1
            anchors.verticalCenter: parent.verticalCenter
            iconName: "folder"
            size: "md"
            tip: "Saved Queues"
            onClicked: savedQueues.open()
        }
        SavedQueues { id: savedQueues }
        ThemedSwitch {
            id: autoplaySwitch
            objectName: "queueAutoplay"
            anchors.right: parent.right
            text: "Autoplay"
            checked: playerState.autoplay
            Accessible.name: "Autoplay similar music"
            Accessible.description: checked ? "On. Play similar music after the queue." : "Off. Stop when the queue ends."
            onClicked: playerState.toggleAutoplay()
        }
    }
    Item {
        id: nowPanel
        objectName: "queueNowPlayingPanel"
        x: root.gutter
        y: queueHeader.height
        width: queueList.width
        height: Theme.rowSong
        RowHighlight {
            anchors.fill: parent
            visible: playerState.hasTrack
            hovered: true
        }
        SongRow {
            objectName: "queueSidebarSong-" + (root.currentEntry.key || "current")
            anchors.fill: parent
            trailingInset: root.handleSlot
            visible: playerState.hasTrack
            queueRow: true
            onTint: root.onTint
            media: root.currentEntry
            menuContext: root.currentEntry.key ? ({queueKey: root.currentEntry.key}) : ({})
            onActivated: if (root.currentEntry.key) playerState.selectKey(root.currentEntry.key)
        }
        Text {
            anchors.fill: parent
            visible: !playerState.hasTrack
            text: "Choose a song to start listening"
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            color: themeState.textSecondary
            font.pixelSize: Theme.body
        }
    }
    Item {
        id: addingStatus
        objectName: "queueAddingStatus"
        x: root.gutter
        y: nowPanel.y + nowPanel.height
        width: queueList.width
        height: browseState.queueBusy ? Theme.rowCompact : 0
        visible: browseState.queueBusy
        Text {
            objectName: "queueAddingText"
            anchors.left: parent.left
            anchors.right: cancelAdding.left; anchors.rightMargin: Theme.space2
            anchors.verticalCenter: parent.verticalCenter
            text: browseState.queueMessage
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: themeState.textSecondary
            font.pixelSize: Theme.body
        }
        AppButton {
            id: cancelAdding
            objectName: "queueAddingCancel"
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            variant: "tertiary"
            size: "sm"
            text: "Cancel"
            Accessible.name: "Cancel adding songs to the queue"
            onClicked: browseState.cancelQueueAdditions()
        }
    }

    ListView {
        id: queueList
        objectName: "queueUpcomingList"
        WheelScroll { view: queueList }
        anchors.fill: parent
        anchors.topMargin: addingStatus.y + addingStatus.height
        anchors.leftMargin: root.gutter
        anchors.rightMargin: root.gutter
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        model: root.queueModel
        // Avoid pending offscreen delegates when a dock or tray queue is destroyed.
        cacheBuffer: 0
        property string focusKey: ""
        property string restoreKey: ""
        function focusSong(index, direction) {
            while (index >= 0 && index < count && root.queueModel.row(index).rowType) index += direction
            if (index < 0 || index >= count) return
            currentIndex = index
            positionViewAtIndex(index, ListView.Contain)
            if (currentItem) currentItem.focusEntry()
        }
        function restoreFocus() {
            var key = restoreKey || focusKey
            restoreKey = ""
            var index = root.queueModel.indexOfKey(key)
            if (index >= 0) focusSong(index, 1)
        }
        Connections {
            target: playerState
            function onChanged() {
                if (queueList.restoreKey || (queueList.activeFocus && queueList.focusKey)) Qt.callLater(queueList.restoreFocus)
            }
        }
        ScrollBar.vertical: ScrollBar {
            objectName: "queueSidebarScrollbar"
            parent: root
            anchors.left: queueList.right
            anchors.top: queueList.top
            anchors.bottom: queueList.bottom
        }
        delegate: FocusScope {
            id: queueEntry
            required property var modelData
            required property int index
            property bool songRow: !modelData.rowType
            property bool dropTarget: root.dropIndex === index && root.draggingKey !== modelData.key
            readonly property bool actionsShown: rowHover.hovered || activeFocus || root.draggingKey === modelData.key
            width: queueList.width
            height: songRow ? Theme.rowSong : modelData.rowType === "empty" ? 72 : Theme.rowCompact
            opacity: songRow && root.draggingKey === modelData.key ? 0.38 : 1
            function focusEntry() { if (songRow) song.forceActiveFocus() }
            HoverHandler { id: rowHover }
            Text {
                objectName: modelData.rowType === "manualHeading" ? "queueSectionHeading" : modelData.rowType === "sourceHeading" ? "queueNextHeading" : ""
                visible: modelData.rowType === "manualHeading" || modelData.rowType === "sourceHeading"
                text: modelData.rowType === "manualHeading" ? "Next in queue" : playerState.nextGroup
                textFormat: Text.PlainText
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - (clearQueue.visible ? clearQueue.width + 8 : 0)
                elide: Text.ElideRight
                color: themeState.foreground
                font.pixelSize: Theme.title
                font.bold: true
                font.capitalization: Font.Capitalize
            }
            AppButton {
                id: clearQueue
                objectName: modelData.rowType === "manualHeading" ? "queueClearButton" : ""
                visible: modelData.rowType === "manualHeading" && playerState.manualCount > 0
                variant: "tertiary"
                size: "sm"
                text: "Clear queue"
                Accessible.name: "Clear queued songs and cancel pending additions"
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                onClicked: playerState.clearManualQueue()
            }
            Text {
                visible: modelData.rowType === "empty"
                anchors.centerIn: parent
                text: "No Upcoming Songs"
                color: themeState.secondary
                font.pixelSize: Theme.body
            }
            RowHighlight {
                objectName: songRow ? "queueSidebarRowHighlight-" + modelData.key : ""
                visible: queueEntry.songRow
                anchors.fill: parent
                selected: queueEntry.dropTarget
                hovered: rowHover.hovered || queueEntry.activeFocus
                focused: queueEntry.dropTarget || queueEntry.activeFocus
            }
            Rectangle {
                objectName: songRow ? "queueSidebarDropBefore-" + modelData.key : ""
                z: 2
                width: parent.width; height: 3
                color: themeState.accent
                visible: queueEntry.songRow && queueEntry.dropTarget && !root.dropAfter
            }
            Rectangle {
                objectName: songRow ? "queueSidebarDropAfter-" + modelData.key : ""
                z: 2
                anchors.bottom: parent.bottom
                width: parent.width; height: 3
                color: themeState.accent
                visible: queueEntry.songRow && queueEntry.dropTarget && root.dropAfter
            }
            SongRow {
                id: song
                objectName: queueEntry.songRow ? "queueSidebarSong-" + queueEntry.modelData.key : ""
                visible: queueEntry.songRow
                focus: queueEntry.songRow
                anchors.fill: parent
                trailingInset: root.handleSlot
                actionsHeld: queueEntry.actionsShown
                reorderable: queueEntry.songRow
                queueRow: true
                onTint: root.onTint
                media: queueEntry.modelData
                menuContext: ({queueKey: queueEntry.modelData.key})
                onActivated: playerState.selectKey(queueEntry.modelData.key)
                onReorderDragStarted: (sceneX, sceneY) => root.beginDrag(queueEntry.modelData, sceneX, sceneY)
                onReorderDragMoved: (sceneX, sceneY) => root.updateDrag(sceneX, sceneY)
                onReorderDragFinished: (sceneX, sceneY) => root.finishDrag(queueEntry.modelData.key, sceneX, sceneY)
                Keys.onDeletePressed: {
                    queueList.restoreKey = root.queueModel.songKeyFrom(queueEntry.index + 1, 1) || root.queueModel.songKeyFrom(queueEntry.index - 1, -1)
                    playerState.removeKey(queueEntry.modelData.key)
                }
                Keys.onUpPressed: event => {
                    if (event.modifiers & Qt.AltModifier) { queueList.restoreKey = queueEntry.modelData.key; playerState.moveKey(queueEntry.modelData.key, -1) }
                    else queueList.focusSong(queueEntry.index - 1, -1)
                }
                Keys.onDownPressed: event => {
                    if (event.modifiers & Qt.AltModifier) { queueList.restoreKey = queueEntry.modelData.key; playerState.moveKey(queueEntry.modelData.key, 1) }
                    else queueList.focusSong(queueEntry.index + 1, 1)
                }
                // A focused row keeps Alt+Right for adding to the queue instead of the window's Forward shortcut.
                Keys.onShortcutOverride: event => { if (event.key === Qt.Key_Right && (event.modifiers & Qt.AltModifier)) event.accepted = true }
                Keys.onRightPressed: event => {
                    if (event.modifiers & Qt.AltModifier) { queueList.restoreKey = queueEntry.modelData.key; root.appendToManual(queueEntry.modelData.key) }
                    else event.accepted = false
                }
                onActiveFocusChanged: if (activeFocus) { queueList.currentIndex = queueEntry.index; queueList.focusKey = queueEntry.modelData.key }
            }
            // Drag only: the row's More button opens the menu, and Alt+arrows reorder from the keyboard.
            Item {
                objectName: queueEntry.songRow ? "queueSidebarDrag-" + queueEntry.modelData.key : ""
                visible: queueEntry.songRow
                // Hidden at rest only: it stays draggable.
                opacity: queueEntry.actionsShown ? 1 : 0
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                width: root.handleSlot
                height: Theme.iconButtonSmall
                Accessible.ignored: true
                Symbol {
                    anchors.centerIn: parent
                    width: Theme.iconSmall; height: width
                    name: "drag"
                    color: dragHover.hovered ? themeState.foreground : themeState.textSecondary
                }
                HoverHandler { id: dragHover; cursorShape: Qt.OpenHandCursor }
                ToolTip.text: "Drag to reorder. Alt+Up/Down moves the song; Alt+Right moves it to queued songs"
                ToolTip.visible: dragHover.hovered && !root.dragging
                ToolTip.delay: 600
                DragHandler {
                    target: null
                    onCentroidChanged: if (active) { root.lastHandlePosition = centroid.scenePosition; root.updateDrag(root.lastHandlePosition.x, root.lastHandlePosition.y) }
                    onActiveChanged: {
                        if (active) { root.lastHandlePosition = centroid.scenePosition; root.beginDrag(queueEntry.modelData, root.lastHandlePosition.x, root.lastHandlePosition.y) }
                        else root.finishDrag(queueEntry.modelData.key, root.lastHandlePosition.x, root.lastHandlePosition.y)
                    }
                }
            }
        }
    }
    // Lies over the top of the list during a drag, so the rows being reordered never shift under the pointer.
    // It reads as a queue row: the panel's colour under the row highlight, with no outline.
    Rectangle {
        id: dropBand
        objectName: "queueSidebarAddToQueueDrop"
        visible: root.dragging
        x: queueList.x; y: queueList.y
        width: queueList.width; height: 44
        radius: Theme.radiusControl
        color: root.backing
        border.width: 0
        RowHighlight {
            objectName: "queueDropHighlight"
            anchors.fill: parent
            hovered: true
            selected: root.dropToManual
        }
        Row {
            anchors.left: parent.left; anchors.leftMargin: Theme.space3
            anchors.right: parent.right; anchors.rightMargin: Theme.space3
            anchors.verticalCenter: parent.verticalCenter
            spacing: Theme.space2
            Symbol { name: "plus"; width: 18; height: 18; anchors.verticalCenter: parent.verticalCenter; color: root.dropToManual ? themeState.accent : themeState.textSecondary }
            Text {
                width: parent.width - 18 - parent.spacing
                anchors.verticalCenter: parent.verticalCenter
                text: root.dropToManual ? "Drop to add to queue" : "Drag here to add to queue"
                color: root.dropToManual ? themeState.foreground : themeState.textSecondary
                font.pixelSize: Theme.body
                elide: Text.ElideRight
            }
        }
        Accessible.role: Accessible.StaticText
        Accessible.name: "Drop songs here to add them to the end of queued songs"
    }
    QueueDragPreview {
        objectName: "queueDragPreview"
        dragging: root.draggingKey.length > 0
        track: root.draggedTrack
        position: root.dragPosition
    }
}
