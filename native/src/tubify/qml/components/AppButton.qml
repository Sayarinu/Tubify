import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

// The one text button. variant is primary (accent fill; at most one per view), secondary
// (outlined) or tertiary (quiet, no frame); size is sm, md or lg (28, 32 or 40 high).
// An iconName adds a 16 px icon before the label. A checkable button shows the selected
// colour while checked. Labels show in capitals, like every header.
Button {
    id: root
    property string variant: "secondary"
    property string size: "md"
    property string iconName: ""
    property string disabledReason: ""
    property int horizontalAlignment: Text.AlignHCenter
    readonly property bool primary: variant === "primary"
    readonly property bool tertiary: variant === "tertiary"
    readonly property color labelColor: !enabled ? themeState.textTertiary : primary ? themeState.onAccent : themeState.foreground
    implicitHeight: size === "sm" ? Theme.buttonSmall : size === "lg" ? Theme.buttonLarge : Theme.buttonMedium
    implicitWidth: Math.max(implicitHeight, implicitContentWidth + leftPadding + rightPadding)
    leftPadding: size === "sm" ? Theme.space3 : Theme.space4
    rightPadding: leftPadding
    topPadding: 0
    bottomPadding: 0
    spacing: Theme.space2
    hoverEnabled: true
    font.pixelSize: size === "sm" ? Theme.small : Theme.body
    font.weight: Font.DemiBold
    font.capitalization: Font.AllUppercase
    Accessible.name: text
    ToolTip.text: !root.enabled ? root.disabledReason : ""
    ToolTip.visible: !root.enabled && root.disabledReason.length > 0 && disabledHover.hovered
    ToolTip.delay: 450

    HoverHandler {
        id: disabledHover
        objectName: "disabledActionHover"
        enabled: !root.enabled && root.disabledReason.length > 0
    }

    contentItem: Item {
        readonly property real iconSpace: root.iconName.length > 0 ? Theme.buttonIcon + (root.text.length > 0 ? root.spacing : 0) : 0
        implicitWidth: iconSpace + (root.text.length > 0 ? label.implicitWidth : 0)
        implicitHeight: Math.max(Theme.buttonIcon, label.implicitHeight)
        Row {
            id: content
            spacing: root.spacing
            height: parent.height
            x: root.horizontalAlignment === Text.AlignLeft ? 0 : root.horizontalAlignment === Text.AlignRight ? parent.width - width : Math.max(0, (parent.width - width) / 2)
            Symbol {
                visible: root.iconName.length > 0
                anchors.verticalCenter: parent.verticalCenter
                width: Theme.buttonIcon; height: Theme.buttonIcon
                name: root.iconName
                color: root.labelColor
            }
            Text {
                id: label
                anchors.verticalCenter: parent.verticalCenter
                visible: root.text.length > 0
                width: Math.max(0, Math.min(implicitWidth, content.parent.width - content.parent.iconSpace))
                text: root.text
                textFormat: Text.PlainText
                color: root.labelColor
                font: root.font
                elide: Text.ElideRight
            }
        }
    }

    background: Rectangle {
        implicitHeight: root.implicitHeight
        radius: Theme.radiusControl
        color: root.primary ? (!root.enabled ? themeState.surface : root.down ? themeState.accent : root.hovered ? themeState.accentHover : themeState.accent)
            : !root.enabled ? "transparent"
            : root.down ? themeState.pressedOverlay
            : root.checked ? themeState.selected
            : root.hovered ? themeState.hoverOverlay
            : "transparent"
        border.width: root.visualFocus ? Theme.focusRing : root.variant === "secondary" ? 1 : 0
        border.color: root.visualFocus ? (root.primary ? themeState.foreground : themeState.accent) : themeState.border
        // A choice in a list shows the new selection at once.
        Behavior on color { enabled: !root.checkable && (typeof appState === "undefined" || !appState.reducedMotion); ColorAnimation { duration: Theme.motionFast } }
    }
}
