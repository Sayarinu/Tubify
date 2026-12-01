import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

MenuSeparator {
    topPadding: Theme.space1
    bottomPadding: Theme.space1
    leftPadding: Theme.space2
    rightPadding: Theme.space2
    contentItem: Rectangle { implicitHeight: 1; color: themeState.border }
}
