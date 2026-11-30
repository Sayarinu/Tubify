import QtQuick
import "../Theme.js" as Theme

// The one hover and selection background for list rows: song rows, the queue and Recently played.
// It uses the foreground overlays, so it reads on any theme and on artwork backdrops.
Rectangle {
    property bool hovered: false
    property bool selected: false
    // A focus ring for rows that take keyboard focus themselves.
    property bool focused: false
    radius: Theme.radiusControl
    color: selected ? themeState.selectedOverlay : hovered ? themeState.hoverOverlay : "transparent"
    border.color: focused ? themeState.accent : "transparent"
    border.width: focused ? 1 : 0
    Behavior on color { enabled: typeof appState === "undefined" || !appState.reducedMotion; ColorAnimation { duration: Theme.motionFast } }
}
