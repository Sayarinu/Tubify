import QtQuick
import QtQuick.Layouts
import "../Theme.js" as Theme

// Explanatory text under a settings control.
Text {
    Layout.fillWidth: true
    color: themeState.textSecondary
    font.pixelSize: Theme.small
    wrapMode: Text.Wrap
    // A note with nothing to say takes no space.
    visible: text.length > 0
    Accessible.role: Accessible.StaticText
}
