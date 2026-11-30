import QtQuick
import "../Theme.js" as Theme

// The top of every page: its title, an optional subtitle, and the page's actions on the right.
// Put action buttons in actions. refreshing is true while the page revalidates in the background;
// its RefreshBar sits in refreshSlot, along the header's bottom edge.
Item {
    id: root
    property string title: ""
    property string subtitle: ""
    property bool refreshing: false
    property alias actions: actionRow.data
    property alias refreshSlot: refreshArea
    implicitHeight: Math.max(labels.implicitHeight, actionRow.implicitHeight)
    Accessible.role: Accessible.Heading
    Accessible.name: title
    Column {
        id: labels
        anchors.left: parent.left
        anchors.right: actionRow.left
        anchors.rightMargin: actionRow.width > 0 ? Theme.space4 : 0
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.space1
        Text {
            objectName: "pageTitle"
            width: parent.width
            text: root.title
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
            color: themeState.foreground
            font.pixelSize: Theme.page
            font.weight: Font.Bold
        }
        Text {
            objectName: "pageSubtitle"
            width: parent.width
            visible: root.subtitle.length > 0
            text: root.subtitle
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: themeState.textSecondary
            font.pixelSize: Theme.body
        }
    }
    Row {
        id: actionRow
        objectName: "pageHeaderActions"
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.space2
    }
    Item {
        id: refreshArea
        objectName: "pageHeaderRefresh"
        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.bottom
        height: 2
        visible: root.refreshing
        RefreshBar { anchors.fill: parent; running: root.refreshing }
    }
}
