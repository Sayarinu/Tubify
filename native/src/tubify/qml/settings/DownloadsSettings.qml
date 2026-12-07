import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import "../components"
import "../Theme.js" as Theme

// The two download styles: private offline copies kept by the app, or tagged audio files in a folder.
SettingsPage {
    id: root
    property alias scrollView: optionsScroll
    objectName: "downloadsSettings"
    title: "Downloads"
    readonly property bool asFiles: downloadsState.downloadStyle === "files"
    function bytesLabel(value) {
        if (value >= 1073741824) return (value / 1073741824).toFixed(1) + " GB"
        return (value / 1048576).toFixed(1) + " MB"
    }
    FolderDialog {
        id: folderDialog
        title: "Choose Where to Save Audio Files"
        onAccepted: downloadsState.setFilesFolder(selectedFolder)
    }
    contentItem: ScrollView {
        id: optionsScroll
        contentWidth: availableWidth
        implicitHeight: options.implicitHeight
        clip: true
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ColumnLayout {
            id: options
            width: optionsScroll.availableWidth
            spacing: Theme.space3
            SettingsHeading { text: "Download To" }
            DownloadStyleChoice {}
            Rectangle { Layout.fillWidth: true; height: 1; color: themeState.borderSubtle }
            // The total space downloads take, then how much is local audio files and how much the app keeps, videos included.
            SettingsHeading { text: "Storage" }
            Text {
                objectName: "downloadStorageTotal"
                Layout.fillWidth: true
                text: "Total: " + root.bytesLabel(downloadsState.fileBytes + downloadsState.usedBytes + downloadsState.videoBytes)
                textFormat: Text.PlainText; color: themeState.foreground; wrapMode: Text.Wrap
            }
            SettingsNote { objectName: "downloadStorageLocal"; text: "Local: " + root.bytesLabel(downloadsState.fileBytes) }
            SettingsNote { objectName: "downloadStorageApp"; text: "App: " + root.bytesLabel(downloadsState.usedBytes + downloadsState.videoBytes) }
            Rectangle { Layout.fillWidth: true; height: 1; color: themeState.borderSubtle }
            SettingsCheckBox { objectName: "downloadVideosOption"; text: "Also Download Music Videos"; checked: downloadsState.downloadVideos; onToggled: downloadsState.setDownloadVideos(checked) }
            Rectangle { Layout.fillWidth: true; height: 1; color: themeState.borderSubtle }
            SettingsHeading { text: "Audio Files Folder" }
            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.space3
                // Typing a path and pressing Enter, or leaving the field, applies it; a path that can't be used reverts.
                ThemedTextField {
                    id: folderField
                    objectName: "audioFilesFolder"
                    Layout.fillWidth: true
                    text: downloadsState.filesFolder
                    Accessible.name: "Audio files folder"
                    onEditingFinished: {
                        if (text.trim() !== downloadsState.filesFolder) downloadsState.setFilesFolder(text.trim())
                        text = Qt.binding(() => downloadsState.filesFolder)
                    }
                }
                AppButton { objectName: "audioFilesFolderChange"; text: "Change…"; onClicked: folderDialog.open() }
                AppButton { text: "Open"; onClicked: downloadsState.openFilesFolder() }
            }
        }
    }
}
