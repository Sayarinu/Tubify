import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

Rectangle {
    id: root
    required property string message
    property bool busy: false
    signal retry()
    anchors.left: parent.left; anchors.right: parent.right
    anchors.leftMargin: Theme.space5; anchors.rightMargin: Theme.space5
    anchors.bottom: parent.bottom; anchors.bottomMargin: Theme.space3
    height: Math.max(48, label.implicitHeight + 24)
    radius: Theme.radiusSurface; color: themeState.surface; visible: !!message
    Text { id: label; anchors.left: parent.left; anchors.leftMargin: Theme.space3; anchors.right: button.left; anchors.rightMargin: Theme.space3; anchors.verticalCenter: parent.verticalCenter; text: root.message; textFormat: Text.PlainText; wrapMode: Text.Wrap; color: themeState.secondary; font.pixelSize: Theme.body }
    AppButton { id: button; anchors.right: parent.right; anchors.rightMargin: Theme.space3; anchors.verticalCenter: parent.verticalCenter; text: "Retry"; enabled: !root.busy; onClicked: root.retry() }
}
