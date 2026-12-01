import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

// Previous and next buttons for a horizontal list, styled and placed like a shelf's: an outlined
// pair beside the list rather than over it, shown only while the list is cut off. Give the list
// reserve less width and put the pair in that space; the space stays put so the list never resizes.
Row {
    id: root
    required property Flickable target
    property real step: target.width * 0.7
    readonly property bool overflowing: target.contentWidth > target.width + 1
    // The room the list leaves for the pair, gap included.
    readonly property real reserve: 2 * Theme.iconButtonMedium + spacing + Theme.space3
    spacing: Theme.space2
    visible: overflowing

    function scrollBy(delta) {
        var minimum = target.originX
        var maximum = target.originX + Math.max(0, target.contentWidth - target.width)
        var destination = Math.max(minimum, Math.min(maximum, (glide.running ? glide.to : target.contentX) + delta))
        glide.stop()
        if (appState.reducedMotion) { target.contentX = destination; return }
        glide.from = target.contentX
        glide.to = destination
        glide.start()
    }
    NumberAnimation { id: glide; target: root.target; property: "contentX"; duration: Theme.motionSlow + 80; easing.type: Easing.OutCubic }
    Component.onDestruction: glide.stop()

    IconButton { objectName: "edgePrevious"; iconName: "left"; tip: "Scroll Left"; outlined: true; size: "md"; enabled: !root.target.atXBeginning; onClicked: root.scrollBy(-root.step) }
    IconButton { objectName: "edgeNext"; iconName: "right"; tip: "Scroll Right"; outlined: true; size: "md"; enabled: !root.target.atXEnd; onClicked: root.scrollBy(root.step) }
}
