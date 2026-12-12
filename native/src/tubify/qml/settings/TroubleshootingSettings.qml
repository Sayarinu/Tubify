import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import "../components"
import "../Theme.js" as Theme

SettingsPage {
    id: root
    objectName: "troubleshootingSettings"
    property alias scrollView: scroll
    title: "Troubleshooting"
    contentItem: ScrollView {
        id: scroll
        contentWidth: availableWidth
        implicitHeight: body.implicitHeight
        clip: true
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ColumnLayout {
            id: body
            width: scroll.availableWidth
            spacing: Theme.space3
            SettingsCheckBox {
                objectName: "monitorMemory"
                text: "Warn about rapid memory growth"
                checked: maintenanceState.monitorMemory
                onToggled: maintenanceState.setMonitorMemory(checked)
            }
            SettingsNote {
                objectName: "memoryPeak"
                text: !maintenanceState.monitorMemory ? "" : maintenanceState.peakMemoryMiB
                    ? "Peak player memory this session: " + maintenanceState.peakMemoryMiB + " MiB. Included in saved diagnostics."
                    : "Memory data unavailable."
            }
            SettingsNote { text: "Save version numbers, renderer, window size and display scale. The report excludes account information, listening history, music metadata, paths, credentials and logs. Nothing is uploaded." }
            AppButton { objectName: "exportDiagnosticsButton"; text: "Save Diagnostics…"; enabled: !maintenanceState.busy; onClicked: saveReport.open() }
            Label { Layout.fillWidth: true; text: maintenanceState.exportStatus; visible: !!text; color: themeState.foreground; wrapMode: Text.Wrap }
        }
    }
    FileDialog {
        id: saveReport
        title: "Save Local Diagnostics"
        fileMode: FileDialog.SaveFile
        nameFilters: ["JSON report (*.json)"]
        defaultSuffix: "json"
        onAccepted: maintenanceState.exportDiagnostics(selectedFile)
    }
}
