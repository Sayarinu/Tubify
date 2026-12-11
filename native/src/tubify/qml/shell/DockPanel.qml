import QtQuick
import "../Theme.js" as Theme

// The side panel, the left sidebar's counterpart: flush with the window's right edge, with one line between it and the page.
// Slides in past that edge when opened and back out when closed.
Rectangle {
    id: root
    // Whether the panel occupies its place in the layout.
    required property bool shown
    // Keeps the panel drawn while it slides out over the page that has already taken its space.
    readonly property bool leaving: slide.running && !shown
    visible: shown || leaving
    enabled: shown
    // Over the full-screen player the panel takes its colour, so the two read as one surface.
    property bool onStage: false
    color: onStage ? themeState.artTint : themeState.surfaceSunken
    Behavior on color { enabled: !appState.reducedMotion; ColorAnimation { duration: Theme.motionSlow } }
    Rectangle { objectName: "panelDivider"; z: 1; width: 1; height: parent.height; color: root.onStage ? themeState.selectedOverlay : themeState.borderSubtle }
    // How much of the panel's slide is done, from 0 (off screen) to 1 (in place), for what moves along with it.
    readonly property real revealed: visible && width > 0 ? 1 - shift.x / width : 0
    transform: Translate { id: shift }
    onShownChanged: {
        var reversing = slide.running
        slide.stop()
        if (appState.reducedMotion) {
            shift.x = 0
            opacity = 1
            return
        }
        // A fresh open starts off the right edge, faded; a reversal continues from where the panel is.
        if (shown && !reversing) { shift.x = width; opacity = 0 }
        slideX.to = shown ? 0 : width
        slideX.easing.type = shown ? Easing.OutCubic : Easing.InCubic
        // Closing fades out as it slides, so the page beneath shows through as the panel leaves.
        fade.to = shown ? 1 : 0
        fade.easing.type = shown ? Easing.OutCubic : Easing.InCubic
        slide.start()
    }
    ParallelAnimation {
        id: slide
        NumberAnimation { id: slideX; target: shift; property: "x"; duration: Theme.motionSlow }
        NumberAnimation { id: fade; target: root; property: "opacity"; duration: Theme.motionSlow }
    }
}
