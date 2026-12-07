import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

// The one icon button. size picks both the button and its icon from the design scale:
// sm 28 with a 16 icon, md 32 with 20, lg 40 with 20, transport 44 with 24.
// Callers choose a size; they don't set their own width, height or icon size.
ToolButton {
    id: root
    property string iconName: "more"
    property string tip: ""
    property string size: "lg"
    property color iconColor: themeState.foreground
    // A disabled button that still reports a state, such as a finished download, can keep its colour.
    property color disabledIconColor: themeState.muted
    readonly property int buttonSize: size === "sm" ? Theme.iconButtonSmall : size === "md" ? Theme.iconButtonMedium : size === "transport" ? Theme.transportButton : Theme.iconButtonLarge
    readonly property int iconSize: size === "sm" ? Theme.iconSmall : size === "transport" ? Theme.iconLarge : Theme.iconMedium
    property bool outlined: false
    // No hover fill or focus ring, for buttons inside rows that draw their own highlight.
    property bool quiet: false
    // A surface disc with a border, for buttons that float over scrolling content.
    property bool raised: false
    // A dark disc behind the icon, for buttons that sit on artwork.
    property bool onArtwork: false
    // checked (for example an open panel's toggle) keeps a selected fill behind the icon.
    implicitWidth: buttonSize
    implicitHeight: buttonSize
    padding: 0
    Accessible.name: tip
    ToolTip.text: tip
    ToolTip.visible: hovered && tip.length > 0
    ToolTip.delay: 600
    background: Rectangle {
        radius: width / 2
        color: root.onArtwork ? Qt.rgba(0, 0, 0, root.hovered ? 0.65 : 0.4)
            : root.quiet ? "transparent"
            : root.down ? themeState.pressedOverlay
            : root.checked ? themeState.selectedOverlay
            : root.hovered ? (root.raised ? themeState.hover : themeState.hoverOverlay)
            : root.raised ? themeState.surface : "transparent"
        Behavior on color { enabled: typeof appState === "undefined" || !appState.reducedMotion; ColorAnimation { duration: Theme.motionFast } }
        border.width: root.visualFocus && !root.quiet ? Theme.focusRing : root.outlined || root.raised ? 1 : 0
        border.color: root.visualFocus ? themeState.accent : themeState.border
    }
    contentItem: Item {
        Symbol {
            anchors.centerIn: parent
            width: root.iconSize
            height: root.iconSize
            name: root.iconName
            color: root.enabled ? root.iconColor : root.disabledIconColor
        }
    }
}
