import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"
import "../Theme.js" as Theme

SettingsPage {
    id: root
    property alias scrollView: scroll
    objectName: "castSettingsDialog"
    title: "Mobile Sync"
    contentItem: ScrollView {
        id: scroll
        clip: true
        contentWidth: availableWidth
        implicitHeight: Math.min(body.implicitHeight, Overlay.overlay ? Overlay.overlay.height - 160 : 480)
        ColumnLayout {
            id: body
            width: scroll.availableWidth
            spacing: Theme.space3
            SettingsCheckBox { objectName: "castEnabledOption"; text: "Enable Mobile Sync"; checked: castState.enabled; onClicked: castState.setEnabled(checked) }
            Label { text: "Device Name"; color: themeState.foreground }
            ThemedTextField {
                id: deviceName
                objectName: "castDeviceName"
                Layout.fillWidth: true
                text: castState.name
                maximumLength: 60
                Accessible.name: "Mobile Sync device name"
                onEditingFinished: castState.setName(text)
            }
            AppButton {
                objectName: "castForgetPairings"
                text: "Forget Paired Phones"
                Accessible.description: "Disconnects every paired phone. Each one needs approving again."
                onClicked: castState.forgetPairings()
            }
            Label { objectName: "castStatus"; Layout.fillWidth: true; wrapMode: Text.Wrap; text: castState.status; color: themeState.foreground }
        }
    }
}
