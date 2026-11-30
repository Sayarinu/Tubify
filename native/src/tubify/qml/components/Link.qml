import QtQuick
import "../Theme.js" as Theme

// The one link style: text that opens something (an artist, an album, more text). It
// brightens to the foreground and underlines on hover or keyboard focus. restColor is its
// colour at rest: textSecondary for metadata, foreground for names that lead the line.
// A link with linked false is plain text: no focus, no cursor, no action.
Text {
    id: root
    property bool linked: true
    property color restColor: themeState.textSecondary
    readonly property bool hovered: area.containsMouse
    signal activated()
    textFormat: Text.PlainText
    elide: Text.ElideRight
    font.pixelSize: Theme.body
    color: linked && (hovered || activeFocus) ? themeState.foreground : restColor
    font.underline: linked && (hovered || activeFocus)
    activeFocusOnTab: linked
    Accessible.role: linked ? Accessible.Link : Accessible.StaticText
    Accessible.name: text
    Accessible.onPressAction: if (linked) activated()
    Keys.onReturnPressed: if (linked) activated()
    Keys.onSpacePressed: if (linked) activated()
    MouseArea {
        id: area
        // Only the words are clickable, not the empty width after them.
        width: Math.min(root.contentWidth, root.width); height: root.height
        x: root.horizontalAlignment === Text.AlignHCenter ? (root.width - width) / 2 : root.horizontalAlignment === Text.AlignRight ? root.width - width : 0
        z: 2
        enabled: root.linked; hoverEnabled: enabled
        cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: root.activated()
    }
}
