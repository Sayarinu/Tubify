import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

// Pill that selects one filter in a row of filters; the selected chip is filled with the accent.
// For an action that selects nothing, use AppButton.
Button {
    id: root
    property bool selected: false
    height: 36
    leftPadding: Theme.space4
    rightPadding: Theme.space4
    Accessible.name: text
    Accessible.checkable: true
    Accessible.checked: selected
    contentItem: Text {
        text: root.text
        textFormat: Text.PlainText
        color: root.selected ? themeState.onAccent : themeState.foreground
        font: root.font
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }
    background: Rectangle {
        radius: height / 2
        color: root.selected ? themeState.accent : root.hovered ? themeState.hover : themeState.surface
        border.width: root.visualFocus ? Theme.focusRing : 0
        border.color: root.selected ? themeState.foreground : themeState.accent
    }
}
