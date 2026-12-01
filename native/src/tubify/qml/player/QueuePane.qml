import QtQuick
import QtQuick.Controls
import QtQuick.Window
import "../Theme.js" as Theme
import "../components"

Item {
    id: root
    objectName: "queuePane"
    property bool showCloseButton: true
    property real gutter: 16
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

    Item {
        id: nowPanel
        objectName: "queueNowPlayingPanel"
        x: root.gutter
        width: queueList.width
        height: nowHeading.height + nowContent.height + autoplaySwitch.height + 8
        Item {
            id: nowHeading
            width: parent.width; height: 36
            Text {
                text: "Now playing"
                color: themeState.foreground
                font.pixelSize: 16
                font.bold: true
                y: 12
            }
            IconButton {
                objectName: "queueCollapseButton"
                visible: root.showCloseButton
                anchors.right: parent.right
                y: 2
                width: 36
                height: 36
                iconSize: 20
                iconName: "right"
                tip: "Close Queue"
                onClicked: appState.toggleQueue()
            }
        }
        Item {
            id: nowContent
            y: nowHeading.height
            width: parent.width
            height: 68
            SongRow {
                objectName: "queueSidebarSong-" + (root.currentEntry.key || "current")
                anchors.left: parent.left
                anchors.right: parent.right
                height: 64
                visible: playerState.hasTrack
                queueRow: true
                media: root.currentEntry
                menuContext: root.currentEntry.key ? ({queueKey: root.currentEntry.key}) : ({})
                onActivated: if (root.currentEntry.key) playerState.selectKey(root.currentEntry.key)
            }
            Text {
                y: 18
                visible: !playerState.hasTrack
                text: "Choose a song to start listening"
                width: parent.width
                elide: Text.ElideRight
                color: themeState.secondary
                font.pixelSize: 13
            }
        }
        Switch {
            id: autoplaySwitch
            objectName: "queueAutoplay"
            y: nowContent.y + nowContent.height; width: parent.width; height: 40
            padding: 0
            spacing: Theme.spacingSmall
            text: "Autoplay"
            checked: playerState.autoplay
            Accessible.name: "Autoplay similar music"
            Accessible.checkable: true
            Keys.onShortcutOverride: event => { if (event.key === Qt.Key_Space) event.accepted = true }
            Accessible.description: checked ? "On. Play similar music after the queue." : "Off. Stop when the queue ends."
            contentItem: Text {
                objectName: "queueAutoplayLabel"
                text: autoplaySwitch.text
                color: themeState.foreground
                font.pixelSize: Theme.textBody
                verticalAlignment: Text.AlignVCenter
                rightPadding: autoplaySwitch.indicator.width + autoplayState.width + autoplaySwitch.spacing * 2
                elide: Text.ElideRight
            }
            Text {
                id: autoplayState
                objectName: "queueAutoplayState"
                x: autoplaySwitch.indicator.x - width - autoplaySwitch.spacing
                width: 32
                height: parent.height
                text: autoplaySwitch.checked ? "On" : "Off"
                color: autoplaySwitch.checked ? themeState.foreground : themeState.secondary
                font.pixelSize: 13
                horizontalAlignment: Text.AlignRight
                verticalAlignment: Text.AlignVCenter
                Accessible.ignored: true
            }
            indicator: Item {
                objectName: "queueAutoplayIndicator"
                implicitWidth: 44
                implicitHeight: 40
                x: autoplaySwitch.width - width
                y: (autoplaySwitch.height - height) / 2
                Rectangle {
                    objectName: "queueAutoplayTrack"
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    width: 44; height: 24; radius: Theme.radiusMedium
                    color: autoplaySwitch.checked ? themeState.accent : themeState.progressTrack
                    Behavior on color { enabled: !appState.reducedMotion; ColorAnimation { duration: Theme.motionMedium } }
                    border.width: autoplaySwitch.visualFocus ? 2 : 0
                    border.color: themeState.foreground
                    Rectangle {
                        objectName: "queueAutoplayThumb"
                        x: 3 + autoplaySwitch.visualPosition * (parent.width - width - 6)
                        y: 3
                        width: 18; height: 18; radius: 9
                        Behavior on x { enabled: !appState.reducedMotion && !autoplaySwitch.pressed; NumberAnimation { duration: Theme.motionMedium; easing.type: Easing.OutCubic } }
                        color: autoplaySwitch.checked ? themeState.onAccent : themeState.foreground
                        Behavior on color { enabled: !appState.reducedMotion; ColorAnimation { duration: Theme.motionMedium } }
                        border.width: autoplaySwitch.checked ? 0 : 1
                        border.color: themeState.background
                    }
                }
            }
            onClicked: playerState.toggleAutoplay()
        }
    }

    ListView {
        id: queueList
        objectName: "queueUpcomingList"
        WheelScroll { view: queueList }
        anchors.fill: parent
        anchors.topMargin: nowPanel.height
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
            height: songRow ? 64 : modelData.rowType === "empty" ? 72 : 44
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
                font.pixelSize: 16
                font.bold: true
            }
            TextLink {
                id: clearQueue
                objectName: modelData.rowType === "manualHeading" ? "queueClearButton" : ""
                visible: modelData.rowType === "manualHeading" && (playerState.manualCount > 0 || browseState.queueBusy)
                text: browseState.queueBusy ? "Cancel" : "Clear queue"
                Accessible.name: "Clear queued songs and cancel pending additions"
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                height: 32
                pixelSize: 13
                bold: true
                textColor: hovered ? themeState.foreground : themeState.secondary
                onClicked: playerState.clearManualQueue()
            }
            Text {
                visible: modelData.rowType === "empty"
                anchors.centerIn: parent
                text: "No Upcoming Songs"
                color: themeState.secondary
                font.pixelSize: 13
            }
            Rectangle {
                objectName: songRow ? "queueSidebarRowHighlight-" + modelData.key : ""
                visible: queueEntry.songRow
                anchors.fill: parent
                radius: 6
                color: queueEntry.dropTarget ? themeState.selected : rowHover.hovered || queueEntry.activeFocus ? themeState.hover : "transparent"
                border.color: queueEntry.dropTarget || queueEntry.activeFocus ? themeState.accent : "transparent"
                border.width: queueEntry.dropTarget || queueEntry.activeFocus ? 1 : 0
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
                // The text runs under the drag handle's space until the handle shows.
                anchors.rightMargin: queueEntry.actionsShown ? 28 : 0
                actionsHeld: queueEntry.actionsShown
                reorderable: queueEntry.songRow
                queueRow: true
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
            IconButton {
                objectName: queueEntry.songRow ? "queueSidebarDrag-" + queueEntry.modelData.key : ""
                visible: queueEntry.songRow
                // Hidden at rest only: it stays clickable, draggable and focusable.
                opacity: queueEntry.actionsShown ? 1 : 0
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                width: 28
                background: Rectangle { color: "transparent" }
                iconName: "drag"
                iconSize: 20
                tip: "Reorder song: Alt+Up/Down; Alt+Right moves to queued songs"
                onClicked: appState.showMenu(queueEntry.modelData, {queueKey: queueEntry.modelData.key})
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
    Rectangle {
        id: dropBand
        objectName: "queueSidebarAddToQueueDrop"
        visible: root.dragging
        x: queueList.x; y: queueList.y
        width: queueList.width; height: 44
        radius: Theme.radiusSmall
        color: root.dropToManual ? themeState.selected : themeState.surface
        border.color: root.dropToManual ? themeState.accent : themeState.border
        border.width: root.dropToManual ? 2 : 1
        Text {
            anchors.fill: parent
            anchors.margins: 8
            text: root.dropToManual ? "Drop to queue" : "Drop here to add to queue"
            color: themeState.foreground
            font.pixelSize: 13
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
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
