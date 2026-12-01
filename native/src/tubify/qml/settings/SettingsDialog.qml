import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../Theme.js" as Theme
import "../components"

Popup {
    id: root
    objectName: "settingsDialog"
    property var sections: []
    property Item currentPage
    property alias pageArea: pageArea
    anchors.centerIn: Overlay.overlay
    width: Math.min(1040, Overlay.overlay ? Overlay.overlay.width - 32 : 1040)
    height: Math.min(760, Overlay.overlay ? Overlay.overlay.height - 32 : 760)
    padding: Theme.space4
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    background: Rectangle { radius: Theme.radiusSurface; color: themeState.surfaceRaised; border.color: themeState.borderSubtle; border.width: 1 }
    function showPage(page) {
        currentPage = page
        open()
    }
    contentItem: ColumnLayout {
        spacing: Theme.space4
        RowLayout {
            Layout.fillWidth: true
            Label { text: "Settings"; font.pixelSize: Theme.section; font.weight: Font.Bold; font.capitalization: Font.AllUppercase; color: themeState.foreground; Layout.fillWidth: true }
            IconButton { objectName: "closeSettings"; size: "md"; iconName: "close"; tip: "Close Settings"; onClicked: root.close() }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Theme.space4
            ScrollView {
                id: navigation
                objectName: "settingsNavigation"
                Layout.preferredWidth: root.width < 700 ? 144 : 184
                Layout.fillHeight: true
                contentWidth: availableWidth
                clip: true
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                Column {
                    width: navigation.availableWidth
                    spacing: Theme.space3
                    Repeater {
                        model: root.sections
                        Column {
                            required property var modelData
                            width: parent.width
                            spacing: 0
                            Label { width: parent.width; leftPadding: Theme.space3; bottomPadding: Theme.space1; text: modelData.title; wrapMode: Text.Wrap; font.pixelSize: Theme.small; font.weight: Font.DemiBold; color: themeState.textSecondary }
                            Repeater {
                                model: modelData.pages
                                AbstractButton {
                                    id: navItem
                                    required property var modelData
                                    objectName: "settingsNav-" + modelData.objectName
                                    width: parent.width
                                    implicitHeight: Theme.rowCompact
                                    leftPadding: Theme.space3
                                    rightPadding: Theme.space3
                                    hoverEnabled: true
                                    focusPolicy: Qt.StrongFocus
                                    text: modelData.title
                                    checkable: true
                                    autoExclusive: true
                                    checked: root.currentPage === modelData
                                    Accessible.role: Accessible.PageTab
                                    Accessible.name: text
                                    onClicked: root.showPage(modelData)
                                    contentItem: Text {
                                        text: navItem.text
                                        textFormat: Text.PlainText
                                        color: navItem.checked || navItem.hovered ? themeState.foreground : themeState.textSecondary
                                        font.pixelSize: Theme.body
                                        font.weight: navItem.checked ? Font.DemiBold : Font.Normal
                                        verticalAlignment: Text.AlignVCenter
                                        elide: Text.ElideRight
                                    }
                                    background: RowHighlight { hovered: navItem.hovered; selected: navItem.checked; focused: navItem.visualFocus; animated: false }
                                }
                            }
                        }
                    }
                }
            }
            Rectangle { Layout.fillHeight: true; width: 1; color: themeState.borderSubtle }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.fillHeight: true
                spacing: Theme.space4
                Label {
                    Layout.fillWidth: true
                    visible: root.currentPage && !root.currentPage.ownHeading
                    text: root.currentPage ? root.currentPage.title : ""
                    font.pixelSize: Theme.title; font.weight: Font.DemiBold; color: themeState.foreground; wrapMode: Text.Wrap
                }
                Item { id: pageArea; objectName: "settingsPageArea"; Layout.fillWidth: true; Layout.fillHeight: true; clip: true }
            }
        }
    }
}
