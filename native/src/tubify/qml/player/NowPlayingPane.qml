import QtQuick
import QtQuick.Controls
import "../components"
import "../Theme.js" as Theme

// The now-playing side panel: artwork, song and a preview of the first artist.
Item {
    id: root
    objectName: "nowPlayingPane"
    ScrollView {
        id: scroller
        objectName: "nowPlayingScroll"
        WheelScroll { view: scroller.contentItem }
        anchors.fill: parent
        anchors.leftMargin: Theme.space4; anchors.rightMargin: Theme.space4
        visible: playerState.hasTrack
        clip: true
        contentWidth: availableWidth
        contentHeight: details.height + 2 * Theme.space4
        NowPlayingDetails { id: details; y: Theme.space4; width: scroller.availableWidth }
    }
    Text {
        anchors.left: parent.left; anchors.right: parent.right
        anchors.margins: Theme.space4; y: Theme.space4
        visible: !playerState.hasTrack
        text: "Choose a song to start listening"
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        color: themeState.textSecondary
        font.pixelSize: Theme.body
    }
}
