import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

// The one play button: an accent circle with a play or pause icon. size is card (40, on
// artwork and cards), bar (44, the player bar) or hero (56, collection pages). It can take
// keyboard focus and always has an accessible name; set label to name what it plays.
Button {
    id: root
    property string size: "card"
    property bool playing: false
    property string label: ""
    readonly property int buttonSize: size === "hero" ? Theme.playButtonHero : size === "bar" ? Theme.playButtonBar : Theme.playButtonCard
    readonly property int iconSize: size === "hero" ? Theme.playIconHero : size === "bar" ? Theme.iconLarge : Theme.iconMedium
    implicitWidth: buttonSize
    implicitHeight: buttonSize
    padding: 0
    hoverEnabled: true
    Accessible.name: (playing ? "Pause" : "Play") + (label ? " " + label : "")
    ToolTip.text: Accessible.name
    ToolTip.visible: hovered && size !== "card"
    ToolTip.delay: 600
    background: Rectangle {
        radius: width / 2
        color: !root.enabled ? themeState.surface : root.hovered || root.down ? themeState.accentHover : themeState.accent
        border.width: root.visualFocus ? Theme.focusRing : 0
        border.color: themeState.foreground
        Behavior on color { enabled: typeof appState === "undefined" || !appState.reducedMotion; ColorAnimation { duration: Theme.motionFast } }
    }
    contentItem: Item {
        Symbol {
            anchors.centerIn: parent
            width: root.iconSize; height: root.iconSize
            name: root.playing ? "pause" : "play"
            color: root.enabled ? themeState.onAccent : themeState.textTertiary
        }
    }
}
