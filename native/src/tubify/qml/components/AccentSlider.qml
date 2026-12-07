import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

Slider {
    id: root
    property color trackColor: themeState.progressTrack
    property color fillColor: themeState.accent
    background: Rectangle {
        x: root.leftPadding; y: root.topPadding + root.availableHeight / 2 - 2
        width: root.availableWidth; height: 4; radius: height / 2; color: root.trackColor
        Rectangle { width: root.visualPosition * parent.width; height: parent.height; radius: height / 2; color: root.fillColor }
    }
    handle: Rectangle {
        x: root.leftPadding + root.visualPosition * (root.availableWidth - width)
        y: root.topPadding + root.availableHeight / 2 - height / 2
        width: 12; height: 12; radius: width / 2; color: root.enabled ? root.fillColor : themeState.muted
        border.width: root.visualFocus ? Theme.focusRing : 0; border.color: themeState.foreground
    }
}
