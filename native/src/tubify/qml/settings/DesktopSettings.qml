import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"
import "../Theme.js" as Theme

SettingsPage {
    id: root
    property alias scrollView: optionsScroll
    objectName: "desktopSettings"
    title: "Desktop"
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
            SettingsCheckBox { objectName: "trayEnabledOption"; text: "Enable Tray Player"; checked: trayState.enabled; onToggled: trayState.setEnabled(checked) }
            AppButton { text: "Open Tray Player"; enabled: trayState.active; onClicked: { root.close(); trayState.showPlayer() } }
            Text { Layout.fillWidth: true; text: trayState.error; visible: !!text; color: themeState.foreground; wrapMode: Text.Wrap }
            AppButton { text: "Retry Tray"; visible: !!trayState.error; onClicked: trayState.setEnabled(true) }
            Rectangle { Layout.fillWidth: true; height: 1; color: themeState.borderSubtle }
            SettingsCheckBox { objectName: "autostartOption"; text: "Start at Login"; enabled: lifecycleState.startupAvailable; checked: lifecycleState.autostart; onToggled: lifecycleState.setAutostart(checked) }
            SettingsCheckBox { objectName: "startMinimizedOption"; text: "Start Minimized"; checked: lifecycleState.startMinimized; onToggled: lifecycleState.setStartMinimized(checked) }
            SettingsCheckBox { objectName: "closeToTrayOption"; text: "Close to Tray"; checked: lifecycleState.closeToTray; onToggled: lifecycleState.setCloseToTray(checked) }
            SettingsCheckBox { objectName: "trackNotificationsOption"; text: "Track Notifications"; checked: lifecycleState.trackNotifications; onToggled: lifecycleState.setTrackNotifications(checked) }
            Text { objectName: "desktopCapability"; Layout.fillWidth: true; text: lifecycleState.capability; visible: !!text; color: themeState.foreground; wrapMode: Text.Wrap }
            Text { objectName: "desktopError"; Layout.fillWidth: true; text: lifecycleState.error; visible: !!text; color: themeState.foreground; wrapMode: Text.Wrap }
            AppButton { text: "Retry Login Startup"; visible: lifecycleState.startupError; onClicked: lifecycleState.retryAutostart() }
            RowLayout {
                Layout.fillWidth: true
                visible: !!lifecycleState.status
                SettingsNote { objectName: "desktopStatus"; text: lifecycleState.status }
                IconButton { size: "md"; iconName: "close"; tip: "Dismiss Status"; onClicked: lifecycleState.dismissStatus() }
            }
        }
    }
}
