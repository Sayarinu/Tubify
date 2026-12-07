import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"
import "../Theme.js" as Theme

SettingsPage {
    id: root
    objectName: "aboutSettings"
    title: "About"
    contentItem: ColumnLayout {
        spacing: Theme.space3
        Label { objectName: "aboutVersion"; text: maintenanceState.versionName; textFormat: Text.PlainText; color: themeState.foreground; font.pixelSize: Theme.title; font.weight: Font.DemiBold }
        SettingsNote { text: "Tubify is open source under the MIT License. It is not affiliated with Google or YouTube." }
        Flow {
            Layout.fillWidth: true; Layout.preferredHeight: childrenRect.height; spacing: Theme.space2
            AppButton { objectName: "licensesButton"; text: "Open-Source Licenses"; onClicked: Qt.openUrlExternally(maintenanceState.noticesUrl) }
            AppButton { text: "Project Page"; onClicked: Qt.openUrlExternally("https://github.com/Sayarinu/Tubify") }
        }
        Item { Layout.fillHeight: true }
    }
}
