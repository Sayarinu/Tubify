import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

// Dropdown whose button and list match the app's context menus.
ComboBox {
    id: root
    implicitHeight: 40
    leftPadding: Theme.space3
    rightPadding: Theme.buttonLarge
    font.pixelSize: Theme.body
    contentItem: Text {
        text: root.displayText; textFormat: Text.PlainText
        color: root.enabled ? themeState.foreground : themeState.muted
        font: root.font; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
    }
    indicator: Symbol { x: root.width - width - 12; anchors.verticalCenter: parent.verticalCenter; width: 18; height: 18; name: "down"; color: themeState.secondary }
    background: Rectangle { radius: Theme.radiusControl; color: root.hovered || root.down ? themeState.hover : themeState.surface; border.width: root.visualFocus ? Theme.focusRing : 1; border.color: root.visualFocus ? themeState.accent : themeState.border }
    delegate: ItemDelegate {
        id: option
        required property var model
        required property int index
        width: ListView.view.width
        implicitHeight: Theme.rowMenuItem
        leftPadding: Theme.space3; rightPadding: Theme.space3
        highlighted: root.highlightedIndex === index
        contentItem: Text {
            text: root.textRole ? option.model[root.textRole] : option.model.modelData
            textFormat: Text.PlainText
            color: themeState.foreground; font: root.font
            verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
        }
        background: Rectangle { radius: Theme.radiusControl; color: option.highlighted || option.hovered ? themeState.hoverOverlay : "transparent" }
    }
    popup: Popup {
        y: root.height + 4
        width: root.width
        implicitHeight: Math.min(contentItem.implicitHeight + topPadding + bottomPadding, 320)
        padding: Theme.space1
        contentItem: ListView {
            clip: true
            spacing: 0
            implicitHeight: contentHeight
            model: root.popup.visible ? root.delegateModel : null
            currentIndex: root.highlightedIndex
            ScrollBar.vertical: ScrollBar {}
        }
        background: Rectangle { radius: Theme.radiusSurface; color: themeState.surfaceRaised; border.color: themeState.borderSubtle; border.width: 1 }
    }
}
