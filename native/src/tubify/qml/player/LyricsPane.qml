import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme
import "../components"

Item {
    id: root
    objectName: "lyricsPane"
    readonly property bool hasLyrics: !!lyricState.data.available
    readonly property bool timed: hasLyrics && !!lyricState.data.timed
    readonly property bool following: !resumeFollow.running
    readonly property int lyricFontSize: Theme.lyricSizes[width < 360 ? 0 : width < 520 ? 1 : 2]

    function centerCurrent() {
        if (!visible || !timed || !following || lyricState.currentLine < 0) return
        glide.stop()
        lines.forceLayout()
        lines.positionViewAtIndex(lyricState.currentLine, ListView.Center)
    }
    // Moving to the next line during playback glides; seeks and layout changes jump.
    function glideToCurrent() {
        if (appState.reducedMotion || lines.moving) return centerCurrent()
        var from = lines.contentY
        centerCurrent()
        var to = lines.contentY
        if (!visible || !timed || !following || Math.abs(to - from) < 1) return
        lines.contentY = from
        glide.to = to
        glide.start()
    }
    function followCurrent() {
        resumeFollow.stop()
        lines.cancelFlick()
        Qt.callLater(centerCurrent)
    }
    function pauseFollow() {
        glide.stop()
        if (timed) resumeFollow.restart()
    }
    function scrollWithKey(event) {
        var distance = 0
        switch (event.key) {
        case Qt.Key_Up: distance = -48; break
        case Qt.Key_Down: distance = 48; break
        case Qt.Key_PageUp: distance = -lines.height * 0.8; break
        case Qt.Key_PageDown: distance = lines.height * 0.8; break
        case Qt.Key_Home: distance = -lines.contentHeight; break
        case Qt.Key_End: distance = lines.contentHeight; break
        default: return
        }
        pauseFollow()
        lines.cancelFlick()
        lines.contentY = Math.max(lines.originY - lines.topMargin,
                                 Math.min(lines.originY + lines.contentHeight - lines.height + lines.bottomMargin,
                                          lines.contentY + distance))
        event.accepted = true
    }
    onVisibleChanged: if (visible) followCurrent()
    onWidthChanged: Qt.callLater(centerCurrent)
    onHeightChanged: Qt.callLater(centerCurrent)
    Component.onCompleted: followCurrent()
    Keys.onPressed: event => scrollWithKey(event)

    NumberAnimation {
        id: glide
        objectName: "lyricGlide"
        target: lines; property: "contentY"
        duration: Theme.motionSlow; easing.type: Easing.OutCubic
    }

    Timer {
        id: resumeFollow
        objectName: "lyricResumeTimer"
        interval: 6000
        onTriggered: {
            if (lines.moving || scrollBar.pressed) restart()
            else root.followCurrent()
        }
    }

    // The dock header sits above the pane, so only the bottom corners follow the panel's card.
    Rectangle {
        objectName: "lyricsBackground"
        anchors.fill: parent
        color: themeState.artTint
        bottomLeftRadius: Theme.radiusSurface
        bottomRightRadius: Theme.radiusSurface
        Behavior on color { enabled: !appState.reducedMotion; ColorAnimation { duration: Theme.motionSlow } }
    }

    Column {
        id: emptyState
        objectName: "lyricEmptyState"
        anchors.centerIn: parent
        width: Math.max(0, parent.width - 64)
        spacing: Theme.space3
        visible: !root.hasLyrics && !lyricState.busy
        Text {
            width: parent.width
            text: lyricState.localFile ? "Lyrics aren’t available for local files." : lyricState.error || "Lyrics aren’t available for this song."
            textFormat: Text.PlainText
            color: themeState.secondary
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
            font.pixelSize: Theme.body
        }
        AppButton {
            objectName: "lyricRetry"
            anchors.horizontalCenter: parent.horizontalCenter
            visible: !!lyricState.error
            text: "Retry"
            onClicked: lyricState.refresh()
        }
    }

    Column {
        id: skeleton
        objectName: "lyricSkeleton"
        anchors.left: parent.left; anchors.right: parent.right
        anchors.leftMargin: Theme.space4; anchors.rightMargin: Theme.space4
        anchors.verticalCenter: parent.verticalCenter
        leftPadding: Theme.space4
        spacing: Theme.space5
        visible: !root.hasLyrics && lyricState.busy
        Accessible.role: Accessible.Indicator
        Accessible.name: "Loading lyrics"
        Repeater {
            model: [0.8, 0.55, 0.7, 0.45, 0.65]
            Rectangle {
                required property real modelData
                width: Math.max(0, skeleton.width - skeleton.leftPadding) * modelData
                height: root.lyricFontSize
                radius: height / 2
                color: themeState.selectedOverlay
            }
        }
        SequentialAnimation on opacity {
            running: skeleton.visible && !appState.reducedMotion
            loops: Animation.Infinite
            alwaysRunToEnd: false
            NumberAnimation { from: 1; to: 0.5; duration: 750; easing.type: Easing.InOutSine }
            NumberAnimation { from: 0.5; to: 1; duration: 750; easing.type: Easing.InOutSine }
        }
    }

    ListView {
        id: lines
        objectName: "lyricLines"
        anchors.fill: parent
        anchors.leftMargin: Theme.space4
        anchors.rightMargin: Theme.space4
        visible: root.hasLyrics
        clip: true
        spacing: Theme.space2
        // Space at both ends lets the first and final lines sit in the same reading position.
        topMargin: root.timed ? height / 2 : Theme.space4
        bottomMargin: root.timed ? height / 2 : Theme.space4
        model: lyricState.data.lines || []
        boundsBehavior: Flickable.StopAtBounds
        // Avoid pending offscreen delegates when the side panel unloads the pane.
        cacheBuffer: 0
        keyNavigationEnabled: false
        activeFocusOnTab: true
        Accessible.name: "Lyrics"
        Accessible.description: "Use arrow keys or Page Up and Page Down to scroll"
        onDraggingChanged: if (dragging) root.pauseFollow()
        onMovementEnded: if (!root.following) root.pauseFollow()
        onCountChanged: Qt.callLater(root.centerCurrent)
        Keys.onPressed: event => root.scrollWithKey(event)
        WheelHandler {
            target: null
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
            blocking: false
            onWheel: event => { root.pauseFollow(); event.accepted = false }
        }
        ScrollBar.vertical: ScrollBar {
            id: scrollBar
            objectName: "lyricScrollBar"
            onPressedChanged: root.pauseFollow()
            onPositionChanged: if (pressed) root.pauseFollow()
        }
        delegate: ItemDelegate {
            id: line
            required property var modelData
            required property int index
            objectName: "lyricLine-" + index
            readonly property bool seekable: root.timed && modelData.start >= 0
            readonly property bool current: !root.timed || index === lyricState.currentLine
            scale: current ? 1 : 0.95
            transformOrigin: Item.Left
            Behavior on scale { enabled: !appState.reducedMotion; NumberAnimation { duration: Theme.motionMedium; easing.type: Easing.OutCubic } }
            width: Math.max(0, lines.width - scrollBar.width - 8)
            height: Math.max(44, lineContent.implicitHeight + topPadding + bottomPadding)
            onHeightChanged: if (index === lyricState.currentLine) Qt.callLater(root.centerCurrent)
            leftPadding: Theme.space4
            rightPadding: Theme.space2
            topPadding: Theme.space3
            bottomPadding: Theme.space3
            hoverEnabled: seekable
            focusPolicy: seekable ? Qt.StrongFocus : Qt.NoFocus
            Accessible.role: seekable ? Accessible.Button : Accessible.StaticText
            Accessible.name: modelData.text || "Instrumental break"
            Accessible.description: seekable ? "Seek to " + Theme.timeLabel(modelData.start) : ""
            onClicked: if (seekable) { lyricState.seekLine(index); root.followCurrent() }
            onActiveFocusChanged: if (activeFocus && (focusReason === Qt.TabFocusReason || focusReason === Qt.BacktabFocusReason)) {
                root.pauseFollow()
                lines.positionViewAtIndex(index, ListView.Contain)
            }
            Keys.onShortcutOverride: event => {
                if (seekable && (event.key === Qt.Key_Space || event.key === Qt.Key_Return || event.key === Qt.Key_Enter)) event.accepted = true
            }
            HoverHandler { cursorShape: line.seekable ? Qt.PointingHandCursor : Qt.ArrowCursor }
            Keys.onReturnPressed: if (seekable) clicked()
            Keys.onEnterPressed: if (seekable) clicked()
            contentItem: Column {
                id: lineContent
                spacing: Theme.space1
                Text {
                    objectName: "lyricTimestamp-" + line.index
                    visible: line.seekable && lyricState.options.timestamps
                    text: Theme.timeLabel(line.modelData.start)
                    color: themeState.secondary
                    font.pixelSize: Theme.caption
                }
                Text {
                width: parent.width
                id: label
                objectName: "lyricText-" + line.index
                text: {
                    var revision = lyricState.timingRevision
                    var style = lyricState.options.style
                    return lyricState.styledLine(line.index, themeState.foreground, themeState.secondary)
                }
                textFormat: Text.StyledText
                wrapMode: Text.Wrap
                color: line.current || line.hovered && line.seekable ? themeState.foreground : themeState.textTertiaryOnTint
                Behavior on color { enabled: !appState.reducedMotion; ColorAnimation { duration: Theme.motionMedium } }
                font.bold: true
                font.pixelSize: root.lyricFontSize
                lineHeight: 1.2
                }
            }
            background: Rectangle {
                color: "transparent"
                border.color: themeState.accent
                border.width: line.visualFocus ? Theme.focusRing : 0
                radius: Theme.radiusControl
            }
        }
    }

    // Backed with the pane's colour so lines scrolling beneath stay out of the button.
    Rectangle {
        anchors.fill: follow
        visible: follow.visible
        radius: Theme.radiusControl
        color: themeState.artTint
    }
    AppButton {
        id: follow
        objectName: "followLyrics"
        variant: "secondary"
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Theme.space3
        visible: root.timed && !root.following
        text: "Follow Lyrics"
        onClicked: root.followCurrent()
    }

    Connections {
        target: lyricState
        function onChanged() {
            if (!root.hasLyrics) root.followCurrent()
            else Qt.callLater(root.centerCurrent)
        }
        function onCurrentLineChanged() { Qt.callLater(root.glideToCurrent) }
    }
    Connections {
        target: playerState
        function onSeeked(position) { root.followCurrent() }
    }
}
