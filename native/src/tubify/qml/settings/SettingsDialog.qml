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
    background: Rectangle { radius: Theme.radiusSurface; color: themeState.surface; border.color: themeState.border }
    function showPage(page) {
        currentPage = page
        open()
    }
    contentItem: ColumnLayout {
        spacing: Theme.space4
        RowLayout {
            Layout.fillWidth: true
            Label { text: "Settings"; font.pixelSize: Theme.section; font.bold: true; color: themeState.foreground; Layout.fillWidth: true }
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
                    spacing: Theme.space4
                    Repeater {
                        model: root.sections
                        Column {
                            required property var modelData
                            width: parent.width
                            spacing: Theme.space1
                            Label { width: parent.width; leftPadding: Theme.space4; bottomPadding: Theme.space1; text: modelData.title; wrapMode: Text.Wrap; font.pixelSize: Theme.body; font.bold: true; color: themeState.foreground }
                            Repeater {
                                model: modelData.pages
                                AppButton {
                                    required property var modelData
                                    objectName: "settingsNav-" + modelData.objectName
                                    width: parent.width
                                    variant: "tertiary"
                                    size: "lg"
                                    horizontalAlignment: Text.AlignLeft
                                    text: modelData.title
                                    checkable: true
                                    autoExclusive: true
                                    checked: root.currentPage === modelData
                                    onClicked: root.showPage(modelData)
                                }
                            }
                        }
                    }
                }
            }
            Rectangle { Layout.fillHeight: true; width: 1; color: themeState.border }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.fillHeight: true
                spacing: Theme.space4
                Label {
                    Layout.fillWidth: true
                    visible: root.currentPage && !root.currentPage.ownHeading
                    text: root.currentPage ? root.currentPage.title : ""
                    font.pixelSize: Theme.title; font.bold: true; color: themeState.foreground; wrapMode: Text.Wrap
                }
                Item { id: pageArea; objectName: "settingsPageArea"; Layout.fillWidth: true; Layout.fillHeight: true; clip: true }
            }
        }
    }
}
