import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"
import "../Theme.js" as Theme

ThemedDialog {
    id: root
    objectName: "savedQueues"
    title: "Saved Queues"
    width: Math.min(400, Overlay.overlay.width - 24)
    property bool confirming: false
    function refresh() {
        queues.model = playerState.savedQueues()
        confirming = false
    }
    onAboutToShow: { name.clear(); result.text = ""; refresh() }
    contentItem: ColumnLayout {
        spacing: Theme.space3
        RowLayout {
            Layout.fillWidth: true
            ThemedTextField {
                id: name
                objectName: "queueName"
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                maximumLength: 60
                placeholderText: "New queue name"
                Accessible.name: placeholderText
                onAccepted: if (save.enabled) save.clicked()
            }
            AppButton {
                id: save
                objectName: "saveQueue"
                text: "Save"
                enabled: playerState.hasTrack && !!name.text.trim()
                onClicked: {
                    result.text = playerState.saveQueue(name.text)
                    if (!result.text) { name.clear(); root.refresh() }
                }
            }
        }
        Label {
            Layout.fillWidth: true
            text: "Queues stay on this device until you sign out. Restoring replaces the current queue and pauses playback."
            color: themeState.secondary
            wrapMode: Text.Wrap
        }
        ThemedComboBox {
            id: queues
            objectName: "savedQueueList"
            Layout.fillWidth: true
            visible: count > 0
            Accessible.name: "Saved queues"
            onCurrentIndexChanged: root.confirming = false
        }
        Label {
            id: result
            Layout.fillWidth: true
            visible: !!text
            color: themeState.foreground
            wrapMode: Text.Wrap
        }
        RowLayout {
            Layout.fillWidth: true
            visible: queues.count > 0
            Item { Layout.fillWidth: true }
            AppButton {
                objectName: "removeSavedQueue"
                text: root.confirming ? "Confirm removal" : "Remove"
                onClicked: {
                    if (!root.confirming) { root.confirming = true; return }
                    result.text = playerState.removeSavedQueue(queues.currentText)
                    root.refresh()
                }
            }
            AppButton {
                objectName: "restoreQueue"
                text: "Restore"
                variant: "primary"
                onClicked: {
                    result.text = playerState.restoreQueue(queues.currentText)
                    if (!result.text) root.close()
                }
            }
        }
    }
}
