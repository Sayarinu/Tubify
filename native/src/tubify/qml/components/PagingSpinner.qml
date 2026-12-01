import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

// The small spinner in a list's footer while its next page loads. It takes room in the footer
// only while it runs, so nothing floats over the rows or the page's message label.
Item {
    id: root
    objectName: "pagingSpinner"
    property bool running: catalogState.loadingMore
    implicitHeight: running ? Theme.buttonLarge + Theme.space4 : 0
    visible: running
    BusyIndicator {
        anchors.centerIn: parent
        width: Theme.iconButtonMedium; height: width
        running: root.running
        // The Basic style draws the dots in palette.dark, which vanishes on dark themes.
        palette.dark: themeState.textSecondary
        Accessible.name: "Loading more"
    }
}
