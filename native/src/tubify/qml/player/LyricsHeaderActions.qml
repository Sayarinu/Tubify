import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme
import "../components"

// The Lyrics panel's header actions: where the lyrics came from, and Reload.
Row {
    id: root
    property real sourceWidth: 0
    spacing: Theme.space1

    Text {
        id: source
        objectName: "lyricSource"
        anchors.verticalCenter: parent.verticalCenter
        visible: text.length > 0
        width: Math.min(implicitWidth, root.sourceWidth)
        text: lyricState.source
        textFormat: Text.PlainText
        elide: Text.ElideRight
        color: themeState.textSecondary
        font.pixelSize: Theme.small
        Accessible.name: "Lyrics from " + text
        HoverHandler { id: sourceHover }
        ToolTip.visible: sourceHover.hovered && source.truncated
        ToolTip.text: "Lyrics from " + source.text
        ToolTip.delay: 450
    }
    IconButton {
        objectName: "lyricReload"
        anchors.verticalCenter: parent.verticalCenter
        size: "md"
        iconName: "refresh"
        tip: "Reload Lyrics"
        enabled: !lyricState.busy && !lyricState.localFile
        onClicked: lyricState.refresh()
    }
}
