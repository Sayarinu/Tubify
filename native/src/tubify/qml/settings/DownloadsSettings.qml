import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import "../components"
import "../Theme.js" as Theme

// The two download styles: private offline copies inside Tubify, or tagged audio files in a folder.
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
            // The space downloads take in the chosen style, then anything still on its way between the two.
            SettingsHeading { text: "Storage" }
            Text {
                objectName: "downloadStorageUsed"
                Layout.fillWidth: true
                text: root.asFiles ? "Songs: " + root.bytesLabel(downloadsState.fileBytes) + " as audio files in the folder below"
                                   : "Songs: " + root.bytesLabel(downloadsState.usedBytes) + " inside Tubify"
                textFormat: Text.PlainText; color: themeState.foreground; wrapMode: Text.Wrap
            }
            Text {
                objectName: "downloadStorageVideos"
                Layout.fillWidth: true
                visible: downloadsState.videoBytes > 0
                text: "Music videos: " + root.bytesLabel(downloadsState.videoBytes) + " inside Tubify"
                textFormat: Text.PlainText; color: themeState.foreground; wrapMode: Text.Wrap
            }
            SettingsNote {
                objectName: "downloadStorageMoving"
                Layout.fillWidth: true
                readonly property real waiting: root.asFiles ? downloadsState.usedBytes : downloadsState.fileBytes
                visible: waiting > 0
                text: root.asFiles ? root.bytesLabel(waiting) + " is still inside Tubify, waiting to be saved as audio files."
                                   : root.bytesLabel(waiting) + " still plays from audio files, waiting to be copied into Tubify."
                textFormat: Text.PlainText
            }
            SettingsNote {
                objectName: "downloadStorageFree"
                Layout.fillWidth: true
                text: root.bytesLabel(downloadsState.freeBytes) + " free"
                textFormat: Text.PlainText
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: themeState.borderSubtle }
            SettingsCheckBox { objectName: "downloadVideosOption"; text: "Also Download Music Videos"; checked: downloadsState.downloadVideos; onToggled: downloadsState.setDownloadVideos(checked) }
            Rectangle { Layout.fillWidth: true; height: 1; color: themeState.borderSubtle }
            SettingsHeading { text: "Audio Files Folder" }
            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.space3
                Text { objectName: "audioFilesFolder"; Layout.fillWidth: true; text: downloadsState.filesFolder; textFormat: Text.PlainText; color: themeState.foreground; elide: Text.ElideMiddle }
                AppButton { objectName: "audioFilesFolderChange"; text: "Change…"; onClicked: folderDialog.open() }
                AppButton { text: "Open"; onClicked: downloadsState.openFilesFolder() }
            }
        }
    }
}
