import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

MenuSeparator {
    topPadding: Theme.space1
    bottomPadding: Theme.space1
    leftPadding: Theme.space3
    rightPadding: Theme.space3
    contentItem: Rectangle { implicitHeight: 1; color: themeState.borderSubtle }
}
