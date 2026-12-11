import QtQuick
import QtQuick.Controls
import "../components"
import "../Theme.js" as Theme

// A panel's header: its title, or tabs when it has more than one view, then the panel's
// actions and a close button.
Item {
    id: root
    required property string title
    property var tabs: []
    property string currentTab: ""
    // Buttons and switches for the panel shown, placed just left of the close button.
    property alias actions: actionRow.data
    // The title and tabs fade with the panel's content; the divider and close button stay put.
    property real labelOpacity: 1
    property bool dividerShown: true
    signal tabSelected(string tab)
    signal closeRequested()
    function focusControl() {
        if (!(tabs.length > 0 && tabRow.focusCurrent())) closeButton.forceActiveFocus()
    }
    width: parent.width
    height: 48
    Rectangle { objectName: "panelHeaderDivider"; visible: root.dividerShown; anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; height: 1; color: themeState.borderSubtle }
    Text {
        anchors.left: parent.left; anchors.leftMargin: Theme.space4; anchors.verticalCenter: parent.verticalCenter
        anchors.right: actionRow.left; anchors.rightMargin: Theme.space2
        visible: root.tabs.length === 0
        opacity: root.labelOpacity
        text: root.title
        elide: Text.ElideRight
        font.pixelSize: Theme.title; font.weight: Font.DemiBold; color: themeState.foreground
    }
    Tabs {
        id: tabRow
        x: Theme.space4; height: parent.height
        visible: root.tabs.length > 0
        opacity: root.labelOpacity
        objectPrefix: "dockTab-"
        tabs: root.tabs
        current: root.currentTab
        onSelected: tab => root.tabSelected(tab)
    }
    Row {
        id: actionRow
        objectName: "dockHeaderActions"
        anchors.right: closeButton.left; anchors.rightMargin: children.length > 0 ? Theme.space1 : 0
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.space1
        opacity: root.labelOpacity
    }
    IconButton {
        id: closeButton
        objectName: "dockClose"
        anchors.right: parent.right; anchors.rightMargin: Theme.space2; anchors.verticalCenter: parent.verticalCenter
        size: "md"; iconName: "close"; tip: "Close " + root.title
        onClicked: root.closeRequested()
    }
}
