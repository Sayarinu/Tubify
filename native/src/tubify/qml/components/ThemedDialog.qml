import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../Theme.js" as Theme

// Modal dialog matching the app's popups: rounded raised surface, title with a close button.
// `headerAction` adds an optional control (such as an icon button) before the close button.
// Buttons go in a right-aligned row at the end of the content, the primary one last; a dialog
// has at most one primary button (test_dialog_buttons checks both).
Dialog {
    id: root
    property Component headerAction: null
    anchors.centerIn: Overlay.overlay
    modal: true
    focus: true
    padding: Theme.space5
    topPadding: Theme.space1
    standardButtons: Dialog.NoButton
    background: Rectangle { radius: Theme.radiusSurface; color: themeState.surfaceRaised; border.color: themeState.borderSubtle; border.width: 1 }
    header: RowLayout {
        spacing: Theme.space2
        Label {
            objectName: "dialogTitle"
            Layout.fillWidth: true; Layout.leftMargin: Theme.space5; Layout.topMargin: Theme.space4
            text: root.title; textFormat: Text.PlainText; elide: Text.ElideRight
            color: themeState.foreground; font.pixelSize: Theme.title; font.weight: Font.DemiBold; font.capitalization: Font.AllUppercase
        }
        Loader { Layout.topMargin: Theme.space3; active: !!root.headerAction; visible: active; sourceComponent: root.headerAction }
        IconButton { Layout.rightMargin: Theme.space3; Layout.topMargin: Theme.space3; size: "md"; iconName: "close"; tip: "Close"; onClicked: root.reject() }
    }
    Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.5) }
}
