import QtQuick
import QtQuick.Layouts
import "../Theme.js" as Theme

// A group heading inside a settings page.
Text {
    Layout.fillWidth: true
    Layout.topMargin: Theme.space2
    textFormat: Text.PlainText
    color: themeState.foreground
    font.pixelSize: Theme.bodyStrong
    font.weight: Font.DemiBold
    font.capitalization: Font.AllUppercase
    wrapMode: Text.Wrap
    Accessible.role: Accessible.Heading
}
