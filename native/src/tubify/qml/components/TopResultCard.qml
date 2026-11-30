import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

// The single best match for a search, shown large like a music app's "Top result".
FocusScope {
    id: root
    objectName: "searchTopResult"
    property var media: ({})
    readonly property bool artist: media.kind === "artist"
    readonly property bool playable: !artist
    readonly property string kindLabel: artist ? "Artist" : media.kind === "album" ? (media.label || "Album") : media.kind === "playlist" ? "Playlist" : "Song"
    activeFocusOnTab: true
    implicitHeight: 248
    Accessible.role: Accessible.Button
    Accessible.name: "Top result: " + (media.title || "") + ", " + kindLabel
    Keys.onReturnPressed: browseState.open(root.media)
    Keys.onPressed: event => { if (event.key === Qt.Key_Menu || event.key === Qt.Key_F10 && event.modifiers & Qt.ShiftModifier) { appState.showMenu(root.media, {}); event.accepted = true } }
    HoverHandler { id: hover }
    // Prepare what Play starts once the pointer or keyboard focus rests here.
    Timer { interval: 200; running: (hover.hovered || root.activeFocus) && root.playable && !!(root.media.videoId || root.media.id); onTriggered: browseState.warm(root.media) }
    Rectangle {
        anchors.fill: parent; radius: Theme.radiusSurface
        color: hover.hovered ? themeState.hover : themeState.surface
        border.width: root.activeFocus ? Theme.focusRing : 0; border.color: themeState.accent
        Behavior on color { enabled: !appState.reducedMotion; ColorAnimation { duration: Theme.motionFast } }
    }
    MouseArea {
        anchors.fill: parent; cursorShape: Qt.PointingHandCursor
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onClicked: mouse => { if (mouse.button === Qt.RightButton) appState.showMenu(root.media, {}); else { root.forceActiveFocus(); browseState.open(root.media) } }
    }
    Column {
        x: 24; y: 24; width: parent.width - 48; spacing: Theme.space4
        Cover {
            width: 104; height: 104
            radius: root.artist ? width / 2 : Theme.radiusArt
            placeholder: root.artist ? "profile" : "music"
            source: root.media.thumbnail || ""
            accent: themeState.selected
        }
        Text {
            width: parent.width; text: root.media.title || ""; textFormat: Text.PlainText; elide: Text.ElideRight
            color: themeState.foreground; font.pixelSize: Theme.page; font.bold: true
        }
        Row {
            spacing: Theme.space2
            Rectangle {
                width: kind.implicitWidth + 20; height: 26; radius: height / 2; color: themeState.background
                Text { id: kind; anchors.centerIn: parent; text: root.kindLabel; color: themeState.foreground; font.pixelSize: Theme.small; font.bold: true }
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                width: Math.min(implicitWidth, root.width - kind.implicitWidth - 96)
                text: root.artist ? (root.media.subscribers ? root.media.subscribers + " subscribers" : "") : (root.media.artist || "")
                textFormat: Text.PlainText; elide: Text.ElideRight; color: themeState.secondary; font.pixelSize: Theme.body
            }
        }
    }
    PlayButton {
        objectName: "searchTopResultPlay"
        anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: Theme.space5
        size: "card"
        label: root.media.title || ""
        visible: root.playable
        opacity: hover.hovered || activeFocus || root.activeFocus ? 1 : 0
        Behavior on opacity { enabled: !appState.reducedMotion; NumberAnimation { duration: Theme.motionFast } }
        onClicked: browseState.play(root.media)
    }
}
