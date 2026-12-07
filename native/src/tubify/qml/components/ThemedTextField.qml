import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

TextField {
    id: root
    property real radius: Theme.radiusControl
    implicitHeight: 40
    leftPadding: Theme.space3
    rightPadding: Theme.space3
    color: themeState.foreground
    placeholderTextColor: themeState.secondary
    selectionColor: themeState.accent
    selectedTextColor: themeState.onAccent
    selectByMouse: true
    font.pixelSize: Theme.body
    background: Rectangle { radius: root.radius; color: themeState.hover; border.width: root.activeFocus ? Theme.focusRing : 1; border.color: root.activeFocus ? themeState.accent : themeState.border }
}
