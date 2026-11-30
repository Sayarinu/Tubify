import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

MenuItem {
    id: root
    implicitWidth: 216
    implicitHeight: 38
    leftPadding: Theme.space3
    rightPadding: Theme.space3
    contentItem: Text {
        text: root.text
        color: root.enabled ? themeState.foreground : themeState.muted
        font.pixelSize: Theme.body
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    background: Rectangle {
        radius: Theme.radiusControl
        color: root.highlighted ? themeState.hover : "transparent"
        border.width: root.visualFocus ? 1 : 0
        border.color: themeState.accent
    }
}
