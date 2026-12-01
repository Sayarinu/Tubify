import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

// The one row of tabs: a label per view, the current one bright with an accent underline.
// Each tab is named objectPrefix + its label, and counts can put a CountBadge beside a label.
// Choosing a tab only emits selected(tab); the owner updates current.
Item {
    id: root
    property var tabs: []
    property string current: ""
    property string objectPrefix: "tab-"
    // Tab label -> number shown in a badge beside it, such as failed downloads.
    property var counts: ({})
    property int fontSize: Theme.body
    signal selected(string tab)
    function focusCurrent() {
        var index = tabs.indexOf(current)
        if (index < 0) return false
        repeater.itemAt(index).forceActiveFocus()
        return true
    }
    implicitWidth: row.implicitWidth
    implicitHeight: Theme.buttonLarge
    Row {
        id: row
        height: parent.height
        spacing: Theme.space5
        Repeater {
            id: repeater
            model: root.tabs
            AbstractButton {
                id: tab
                required property string modelData
                readonly property bool active: root.current === modelData
                readonly property int count: root.counts[modelData] || 0
                objectName: root.objectPrefix + modelData
                height: row.height
                padding: 0
                rightPadding: count > 0 ? badge.width + Theme.space2 : 0
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                text: modelData
                Accessible.role: Accessible.PageTab
                Accessible.name: count > 0 ? modelData + " tab, " + count + " failed" : modelData + " tab"
                Accessible.checkable: true
                Accessible.checked: active
                onClicked: root.selected(modelData)
                contentItem: Text {
                    text: tab.text
                    textFormat: Text.PlainText
                    color: tab.active || tab.hovered ? themeState.foreground : themeState.textSecondary
                    font.pixelSize: root.fontSize
                    font.weight: Font.DemiBold
                    font.capitalization: Font.AllUppercase
                    verticalAlignment: Text.AlignVCenter
                }
                background: Rectangle {
                    color: "transparent"
                    border.width: tab.visualFocus ? Theme.focusRing : 0
                    border.color: themeState.accent
                    radius: Theme.radiusArtSmall
                    Rectangle {
                        objectName: root.objectPrefix + "Underline-" + tab.modelData
                        visible: tab.active
                        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
                        height: 2; radius: height / 2
                        color: themeState.accent
                    }
                }
                CountBadge { id: badge; objectName: root.objectPrefix + "Badge-" + tab.modelData; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; count: tab.count }
            }
        }
    }
}
