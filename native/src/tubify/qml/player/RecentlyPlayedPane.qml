import QtQuick
import QtQuick.Controls
import "../components"
import "../Theme.js" as Theme

// The queue panel's second tab: songs played earlier this session, newest first.
Item {
    id: root
    objectName: "recentlyPlayedPane"
    property bool onTint: false
    ListView {
        id: list
        objectName: "recentlyPlayedList"
        WheelScroll { view: list }
        anchors.fill: parent
        anchors.topMargin: Theme.space2
        anchors.leftMargin: Theme.space4; anchors.rightMargin: Theme.space4
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        // Avoid pending offscreen delegates when the side panel unloads the pane.
        cacheBuffer: 0
        model: playerState.recentTracks
        ScrollBar.vertical: ScrollBar { parent: root; anchors.left: list.right; anchors.top: list.top; anchors.bottom: list.bottom }
        delegate: Item {
            id: entry
            required property var modelData
            required property int index
            width: list.width
            height: 64
            HoverHandler { id: rowHover }
            RowHighlight { anchors.fill: parent; hovered: rowHover.hovered || song.activeFocus }
            SongRow {
                id: song
                objectName: "recentlyPlayedSong-" + entry.index
                anchors.fill: parent
                queueRow: true
                onTint: root.onTint
                media: entry.modelData
                onActivated: playerState.replay(entry.modelData)
            }
        }
    }
    Text {
        anchors.left: parent.left; anchors.right: parent.right
        anchors.margins: Theme.space4; y: 24
        visible: list.count === 0
        text: "Songs you play will show up here"
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        color: themeState.secondary
        font.pixelSize: Theme.body
    }
}
