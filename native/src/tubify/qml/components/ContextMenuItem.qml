import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

// The one menu item: 32 px high, with an optional 16 px icon before the label.
MenuItem {
    id: root
    property string iconName: ""
    implicitWidth: 216
    implicitHeight: Theme.rowMenuItem
    leftPadding: Theme.space3
    rightPadding: Theme.space3
    topPadding: 0
    bottomPadding: 0
    spacing: Theme.space2
    contentItem: Item {
        Symbol {
            objectName: "menuItemIcon"
            visible: root.iconName.length > 0
            anchors.verticalCenter: parent.verticalCenter
            width: Theme.iconSmall; height: Theme.iconSmall
            name: root.iconName
            color: label.color
        }
        Text {
            id: label
            x: root.iconName.length > 0 ? Theme.iconSmall + root.spacing : 0
            width: parent.width - x
            height: parent.height
            text: root.text
            textFormat: Text.PlainText
            color: root.enabled ? themeState.foreground : themeState.textTertiary
            font.pixelSize: Theme.body
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
    }
    background: Rectangle {
        radius: Theme.radiusControl
        color: root.down ? themeState.pressedOverlay : root.highlighted ? themeState.hoverOverlay : "transparent"
        border.width: root.visualFocus ? Theme.focusRing : 0
        border.color: themeState.accent
    }
}
