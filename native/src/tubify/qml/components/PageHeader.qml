import QtQuick
import "../Theme.js" as Theme

// The top of every page: its title, an optional subtitle, and the page's actions on the right.
// Put action buttons in actions. refreshing is true while the page revalidates in the background;
// its RefreshBar sits in refreshSlot, along the header's bottom edge. count, when above zero,
// shows as a badge right after the title, such as how many downloads failed.
Item {
    id: root
    property string title: ""
    property int count: 0
    property string subtitle: ""
    property bool refreshing: false
    property alias actions: actionRow.data
    property alias refreshSlot: refreshArea
    implicitHeight: Math.max(labels.implicitHeight, actionRow.implicitHeight)
    Accessible.role: Accessible.Heading
    Accessible.name: title
    Accessible.ignored: title.length === 0
    Column {
        id: labels
        anchors.left: parent.left
        anchors.right: actionRow.left
        anchors.rightMargin: actionRow.width > 0 ? Theme.space4 : 0
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.space1
        Text {
            objectName: "pageTitle"
            width: Math.min(implicitWidth, parent.width - (titleBadge.visible ? titleBadge.width + Theme.space2 : 0))
            text: root.title
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
            color: themeState.foreground
            font.pixelSize: Theme.page
            font.weight: Font.Bold
            font.capitalization: Font.Capitalize
            CountBadge {
                id: titleBadge
                objectName: "pageTitleBadge"
                x: parent.width + Theme.space2
                y: (parent.font.pixelSize * 1.2 - height) / 2
                count: root.count
            }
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
