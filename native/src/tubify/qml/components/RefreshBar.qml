import QtQuick
import "../Theme.js" as Theme

// The 2 px accent bar under a page header while content already on screen reloads in the background.
// A segment sweeps across the track; under Reduced motion the bar stays still at full width.
Item {
    id: root
    objectName: "refreshBar"
    property bool running: false
    readonly property bool still: appState.reducedMotion
    implicitHeight: 2
    visible: running
    clip: true
    Accessible.role: Accessible.ProgressBar
    Accessible.name: "Refreshing"
    Accessible.ignored: !running

    Rectangle {
        anchors.fill: parent
        color: themeState.accent
        opacity: root.still ? 0.8 : 0.2
    }
    Rectangle {
        id: sweep
        objectName: "refreshBarSweep"
        visible: !root.still
        width: Math.max(Theme.space7, root.width * 0.3)
        height: root.height
        radius: height / 2
        color: themeState.accent
        NumberAnimation on x {
            running: root.visible && !root.still
            loops: Animation.Infinite
            from: -sweep.width
            to: root.width
            duration: 1200
            easing.type: Easing.InOutQuad
        }
    }
}
