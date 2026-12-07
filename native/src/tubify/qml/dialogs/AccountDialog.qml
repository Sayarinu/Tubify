import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import "../Theme.js" as Theme
import "../components"

// Sign in through the browser or a session export, and sign out.
ThemedDialog {
    id: accountDialog
    objectName: "accountDialog"
    width: Math.min(parent ? parent.width - 64 : 440, 440)
    title: "Connection Settings"
    contentItem: ColumnLayout {
        spacing: Theme.space3
        Label { Layout.fillWidth: true; text: "Current User:"; horizontalAlignment: Text.AlignHCenter; color: themeState.secondary; font.pixelSize: Theme.body }
        Label { Layout.fillWidth: true; text: accountState.profile.name || "Not Signed In"; horizontalAlignment: Text.AlignHCenter; color: themeState.foreground; font.pixelSize: Theme.section; font.bold: true; elide: Text.ElideRight }
        AppButton {
            objectName: "browserSignIn"
            Layout.fillWidth: true; size: "lg"
            variant: "primary"
            text: accountState.signingIn ? "Waiting for Browser Sign-In…" : "Sign in via Browser"
            visible: accountState.signInAvailable && !accountState.connected; enabled: !accountState.busy && !accountState.signingIn
            onClicked: accountState.signIn()
        }
        AppButton {
            Layout.alignment: Qt.AlignHCenter
            variant: "tertiary"
            text: "Cancel"; visible: accountState.signingIn && !accountState.connected
            onClicked: accountState.cancelSignIn()
        }
        AppButton {
            Layout.fillWidth: true; size: "lg"
            text: "Choose Browser Session File"
            enabled: !accountState.busy && !accountState.fixtureMode
            onClicked: sessionPicker.open()
        }
        BusyIndicator { Layout.alignment: Qt.AlignHCenter; running: accountState.busy || accountState.signingIn; visible: running }
        Label { Layout.fillWidth: true; text: accountState.message; textFormat: Text.PlainText; visible: text.length > 0 && !accountState.connected; wrapMode: Text.Wrap; color: themeState.secondary }
        AppButton {
            Layout.fillWidth: true
            text: "Sign Out"; visible: accountState.connected
            onClicked: { accountState.signOut(); accountDialog.close() }
        }
        AppButton {
            Layout.fillWidth: true
            variant: "tertiary"
            text: "Export Instructions"
            onClicked: Qt.openUrlExternally("https://ytmusicapi.readthedocs.io/en/stable/setup/browser.html")
        }
    }
    FileDialog {
        id: sessionPicker
        title: "Choose a YouTube Music Session Export"
        nameFilters: ["JSON session files (*.json)", "All files (*)"]
        onAccepted: accountState.importFile(selectedFile)
    }
}
