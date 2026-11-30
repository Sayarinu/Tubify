import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../Theme.js" as Theme
import "../components"

CheckBox {
    id: root
    Layout.fillWidth: true
    implicitWidth: 240
    implicitHeight: Math.max(48, contentItem.implicitHeight + topPadding + bottomPadding)
    padding: Theme.space3
    spacing: Theme.space3
    Accessible.name: text
    Accessible.checkable: true
    contentItem: Text {
        text: root.text
        font.pixelSize: Theme.body
        color: root.enabled ? themeState.foreground : themeState.textTertiary
        rightPadding: Theme.space5 + Theme.space3
        verticalAlignment: Text.AlignVCenter
        wrapMode: Text.Wrap
    }
    indicator: Rectangle {
        x: root.width - width - root.rightPadding
        y: (root.height - height) / 2
        implicitWidth: 24; implicitHeight: 24; radius: height / 2
        color: root.checked ? themeState.accent : themeState.background
        border.width: 1
        border.color: root.checked ? themeState.accent : themeState.secondary
        opacity: root.enabled ? 1 : 0.6
        Symbol { anchors.centerIn: parent; width: 16; height: 16; name: "check"; visible: root.checked; color: themeState.onAccent }
    }
    background: Rectangle {
        radius: Theme.radiusControl
        color: root.down || root.checked ? themeState.selected : root.hovered ? themeState.hover : themeState.background
        border.width: root.visualFocus ? Theme.focusRing : 1
        border.color: root.visualFocus || root.checked ? themeState.accent : themeState.border
    }
}
