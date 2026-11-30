import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

// The one switch: its label on the left, then On or Off, then a 44 × 24 track whose thumb
// slides between the ends. Its parts are named after the switch's objectName (Label, State,
// Indicator, Track, Thumb) so tests can find them. It only reports clicks: bind checked to
// the setting and change the setting in onClicked.
Switch {
    id: root
    implicitHeight: Theme.buttonLarge
    padding: 0
    spacing: Theme.space2
    font.pixelSize: Theme.body
    Accessible.name: text
    Accessible.checkable: true
    // Space toggles the switch rather than a window shortcut.
    Keys.onShortcutOverride: event => { if (event.key === Qt.Key_Space) event.accepted = true }
    contentItem: Text {
        objectName: root.objectName + "Label"
        text: root.text
        textFormat: Text.PlainText
        color: themeState.foreground
        font: root.font
        verticalAlignment: Text.AlignVCenter
        rightPadding: root.indicator.width + stateLabel.width + root.spacing * 2
        elide: Text.ElideRight
    }
    Text {
        id: stateLabel
        objectName: root.objectName + "State"
        x: root.indicator.x - width - root.spacing
        width: 32
        height: parent.height
        text: root.checked ? "On" : "Off"
        color: root.checked ? themeState.foreground : themeState.textSecondary
        font.pixelSize: Theme.body
        horizontalAlignment: Text.AlignRight
        verticalAlignment: Text.AlignVCenter
        Accessible.ignored: true
    }
    indicator: Item {
        objectName: root.objectName + "Indicator"
        implicitWidth: 44
        implicitHeight: root.height
        x: root.width - width
        y: (root.height - height) / 2
        Rectangle {
            objectName: root.objectName + "Track"
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            width: 44; height: 24; radius: height / 2
            color: root.checked ? themeState.accent : themeState.progressTrack
            Behavior on color { enabled: !appState.reducedMotion; ColorAnimation { duration: Theme.motionMedium } }
            border.width: root.visualFocus ? Theme.focusRing : 0
            border.color: themeState.foreground
            Rectangle {
                objectName: root.objectName + "Thumb"
                x: 3 + root.visualPosition * (parent.width - width - 6)
                y: 3
                width: 18; height: 18; radius: width / 2
                Behavior on x { enabled: !appState.reducedMotion && !root.pressed; NumberAnimation { duration: Theme.motionMedium; easing.type: Easing.OutCubic } }
                color: root.checked ? themeState.onAccent : themeState.foreground
                Behavior on color { enabled: !appState.reducedMotion; ColorAnimation { duration: Theme.motionMedium } }
                border.width: root.checked ? 0 : 1
                border.color: themeState.background
            }
        }
    }
}
