import QtQuick
import "../Theme.js" as Theme

// The one hover and selection background for list rows: song rows, the queue and Recently played.
// It uses the foreground overlays, so it reads on any theme and on artwork backdrops.
Rectangle {
    property bool hovered: false
    property bool selected: false
    // A focus ring for rows that take keyboard focus themselves.
    property bool focused: false
    // Off for lists of choices, where a new selection shows at once.
    property bool animated: true
    radius: Theme.radiusControl
    color: selected ? themeState.selectedOverlay : hovered ? themeState.hoverOverlay : "transparent"
    border.color: focused ? themeState.accent : "transparent"
    border.width: focused ? Theme.focusRing : 0
    Behavior on color { enabled: animated && (typeof appState === "undefined" || !appState.reducedMotion); ColorAnimation { duration: Theme.motionFast } }
}
