import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme
import "../components"
import "../dialogs"

Rectangle {
    id: root
    objectName: "playerBar"
    function focusPanelToggle(name) { (root.overflow ? moreButton : name === "Lyrics" ? lyricsToggle : name === "NowPlaying" ? nowPlayingToggle : queueToggle).forceActiveFocus() }
    function focusImmersiveToggle() { immersiveToggle.forceActiveFocus() }
    height: 92
    color: themeState.surface
    readonly property bool sleepMenuOpen: sleepMenu.opened
    // As the bar narrows it drops controls in a fixed order, so it never wraps or clips:
    // compact turns the volume slider into a popup, dense shrinks the controls and the cover,
    // and overflow moves the sleep timer, the panel toggles and Stop Listening Along into More.
    // Each tier starts at a fixed width or as soon as the tier above no longer fits.
    readonly property bool following: typeof listenAlongState !== "undefined" && listenAlongState.following
    readonly property bool hasSleepTimer: typeof playbackOptions !== "undefined"
    // More, now playing, queue, lyrics, volume and the immersive toggle, plus the sleep timer.
    readonly property int toolCount: hasSleepTimer ? 7 : 6
    readonly property real volumeSliderWidth: 84
    // The bar's fixed insets: the track's left inset, the gaps either side of the transport and the tools' right inset.
    readonly property real insets: Theme.space4 + Theme.space2 + 2 * Theme.space3
    readonly property real transportWidth: 4 * Theme.transportButton + Theme.playButtonBar + 4 * Theme.space1
    readonly property real denseTransportWidth: 4 * Theme.iconButtonLarge + Theme.playButtonCard + 4 * Theme.space1
    readonly property real extraTools: following ? listenAlongStop.implicitWidth : 0
    function transportRoom(trackWidth, toolsWidth) { return width - insets - trackWidth - toolsWidth - extraTools }
    readonly property bool compact: width < 1100 || transportRoom(Math.min(380, width * 0.34), toolCount * Theme.iconButtonLarge + volumeSliderWidth) < transportWidth
    readonly property bool dense: width < 850 || transportRoom(Math.min(380, width * 0.34), toolCount * Theme.iconButtonLarge) < transportWidth
    readonly property bool overflow: transportRoom(width * 0.28, toolCount * Theme.iconButtonMedium) < denseTransportWidth
    // The cover's side; the next song's artwork is preloaded at this size.
    readonly property int coverSize: dense ? 48 : 68
    // Two sizes per tier: one for shuffle, previous, next and repeat, one for every other button.
    readonly property string controlSize: dense ? "lg" : "transport"
    readonly property string toolSize: dense ? "md" : "lg"
    // Titles scroll only while someone can see them.
    readonly property bool marqueeAllowed: !appState.reducedMotion && Window.window !== null && Window.window.visible && Window.window.visibility !== Window.Minimized
    onMarqueeAllowedChanged: { titleViewport.updateScroll(); artistViewport.updateScroll() }
    Connections {
        target: appState
        function onAppearanceChanged() { titleViewport.updateScroll(); artistViewport.updateScroll() }
    }
    readonly property var primaryArtist: playerState.currentTrack.artists && playerState.currentTrack.artists.length ? playerState.currentTrack.artists[0] : ({})
    // Empty bar space acts like the immersive toggle; it sits below the seek slider (z: -1) and every control.
    // A right-click anywhere on the bar, the playing song included, opens that song's menu.
    // It takes hover and clicks even with no song, so nothing on the page behind the bar reacts.
    MouseArea {
        objectName: "playerBarBackground"
        anchors.fill: parent; z: -2
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: playerState.hasTrack ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: mouse => {
            if (!playerState.hasTrack) return
            if (mouse.button === Qt.RightButton) appState.showMenu(playerState.currentTrack, {nowPlaying: true}); else appState.requestAction("expandPlayer")
        }
    }

    Item {
        id: track
        x: 16; width: root.dense ? root.width * 0.28 : Math.min(380, root.width * 0.34); height: parent.height
        // Wide artwork, such as a music video's, widens its slot up to 16:9. The slot eases to the new
        // width while the cover takes it at once, so the cover never decodes again at each step.
        Item {
            id: coverSlot
            width: Math.round(root.coverSize * Math.min(Math.max(cover.artworkAspect, 1), 16 / 9))
            height: parent.height
            Behavior on width { enabled: !appState.reducedMotion; NumberAnimation { duration: Theme.motionMedium; easing.type: Easing.OutCubic } }
        }
        Cover { id: cover; objectName: "playerBarCover"; sampleTint: true; anchors.verticalCenter: parent.verticalCenter; width: Math.round(root.coverSize * Math.min(Math.max(artworkAspect, 1), 16 / 9)); height: root.coverSize; radius: Theme.radiusControl; source: playerState.currentTrack.thumbnail || ""; mediaKey: playerState.currentTrack.videoId || playerState.currentTrack.id || ""; accent: themeState.selected }
        Column {
            x: coverSlot.width + (root.dense ? 8 : 12); width: parent.width - x; anchors.verticalCenter: parent.verticalCenter; spacing: Theme.space1
            Item {
                id: titleViewport
                width: parent.width
                height: titleText.implicitHeight
                implicitHeight: height
                clip: true
                function updateScroll() {
                    titleScroll.stop(); titleText.x = 0
                    if (root.marqueeAllowed && titleText.implicitWidth > width) titleScroll.start()
                }
                onWidthChanged: updateScroll()
                Text {
                    id: titleText
                    objectName: "playerTitleText"
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                    width: appState.reducedMotion ? parent.width : implicitWidth; elide: Text.ElideRight; height: parent.height
                    text: playerState.currentTrack.title || "Nothing Playing"
                    textFormat: Text.PlainText; color: themeState.foreground; font.bold: true; font.pixelSize: Theme.body
                    onImplicitWidthChanged: titleViewport.updateScroll()
                }
                SequentialAnimation {
                    id: titleScroll
                    objectName: "playerTitleScroll"
                    loops: Animation.Infinite
                    PauseAnimation { duration: 900 }
                    NumberAnimation { target: titleText; property: "x"; to: titleViewport.width - titleText.implicitWidth; duration: Math.max(1200, (titleText.implicitWidth - titleViewport.width) * 35); easing: Easing.Linear }
                    PauseAnimation { duration: 900 }
                    NumberAnimation { target: titleText; property: "x"; to: 0; duration: Math.max(1200, (titleText.implicitWidth - titleViewport.width) * 35); easing: Easing.Linear }
                }
            }
            Item {
                id: artistViewport
                function updateScroll() {
                    artistScroll.stop(); artistContent.x = 0
                    if (root.marqueeAllowed && artistContent.width > width) artistScroll.start()
                }
                onWidthChanged: updateScroll()
                width: parent.width; height: 18; clip: true
                Row {
                    id: artistContent
                    x: 0; width: childrenRect.width; height: parent.height
                    onWidthChanged: artistViewport.updateScroll()
                    Repeater {
                        model: playerState.currentTrack.artists || []
                        delegate: Item {
                            required property var modelData
                            required property int index
                            width: artistName.implicitWidth + (separator.visible ? separator.implicitWidth : 0)
                            height: artistViewport.height
                            Link {
                                id: artistName
                                width: implicitWidth; height: parent.height
                                text: modelData.name || ""
                                font.pixelSize: Theme.caption
                                linked: !!modelData.name
                                onActivated: {
                                    var artistId = modelData.id || modelData.browseId || modelData.channelId
                                    browseState.openArtist({id: artistId, browseId: modelData.browseId, channelId: modelData.channelId, name: modelData.name})
                                }
                            }
                            Text { id: separator; x: artistName.implicitWidth; visible: index < playerState.currentTrack.artists.length - 1; height: parent.height; text: " • "; color: themeState.secondary; font.pixelSize: Theme.caption }
                        }
                    }
                    Text {
                        visible: !playerState.currentTrack.artists || !playerState.currentTrack.artists.length
                        text: playerState.currentTrack.artist || (playerState.currentTrack.title ? "" : "Choose a Song")
                        textFormat: Text.PlainText; color: themeState.secondary; font.pixelSize: Theme.caption
                    }
                }
                SequentialAnimation {
                    id: artistScroll
                    loops: Animation.Infinite
                    PauseAnimation { duration: 900 }
                    NumberAnimation { target: artistContent; property: "x"; to: artistViewport.width - artistContent.width; duration: Math.max(1200, (artistContent.width - artistViewport.width) * 35); easing: Easing.Linear }
                    PauseAnimation { duration: 900 }
                    NumberAnimation { target: artistContent; property: "x"; to: 0; duration: Math.max(1200, (artistContent.width - artistViewport.width) * 35); easing: Easing.Linear }
                }
            }
            Item {
                id: albumViewport
                objectName: "playerAlbum"
                width: parent.width; height: 14; clip: true
                Link {
                    width: Math.min(implicitWidth, parent.width); height: parent.height
                    text: typeof playerState.currentTrack.album === "string" ? playerState.currentTrack.album : playerState.currentTrack.album && playerState.currentTrack.album.name || playerState.currentTrack.albumName || playerState.currentTrack.albumTitle || ""
                    elide: Text.ElideRight; font.pixelSize: Theme.caption
                    linked: !!(playerState.currentTrack.album && (playerState.currentTrack.album.id || playerState.currentTrack.album.browseId))
                    onActivated: {
                        var album = playerState.currentTrack.album
                        browseState.open({kind: "album", id: album.id || album.browseId, title: album.name})
                    }
                }
            }
        }
    }
    // The seek bar runs the full width of the bar's top edge, between its rounded corners.
    AccentSlider {
        id: progress
        objectName: "playbackSeek"
        // Sits right above the bar: the 4 px track's bottom meets the bar's top edge, and the handle rides above it.
        x: 0; y: -8; width: root.width; height: 12
        padding: 0
        fillColor: themeState.progressFill
        from: 0; to: 1; value: playerState.progress
        enabled: playerState.hasTrack; Accessible.name: "Playback position"
        onMoved: playerState.seekFraction(value)
        HoverHandler { id: seekHover }
        // The slider takes every button, so a right-click on it opens the song's menu as it does on the rest of the bar.
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.RightButton
            onClicked: if (playerState.hasTrack) appState.showMenu(playerState.currentTrack, {nowPlaying: true})
        }
        // The only place the time shows: above the cursor while it hovers or drags the bar.
        ToolTip {
            objectName: "seekPreview"
            visible: progress.enabled && (seekHover.hovered || progress.pressed)
            delay: 150
            text: Theme.timeLabel(playerState.duration * (progress.pressed ? progress.value : Math.max(0, Math.min(1, (seekHover.point.position.x - progress.leftPadding) / Math.max(1, progress.availableWidth)))))
            x: Math.max(0, Math.min(progress.width - width, seekHover.point.position.x - width / 2))
            y: -height - 8
        }
    }
    Item {
        anchors.left: track.right; anchors.leftMargin: Theme.space2
        anchors.right: tools.left; anchors.rightMargin: Theme.space3
        height: parent.height
        Row {
            id: transport
            objectName: "playerTransport"
            anchors.centerIn: parent; spacing: Theme.space1
            IconButton { size: root.controlSize; iconName: "shuffle"; iconColor: playerState.shuffled ? themeState.accent : themeState.secondary; tip: "Shuffle"; enabled: playerState.hasTrack; onClicked: appState.requestAction("shuffle") }
            IconButton { size: root.controlSize; iconName: "previous"; tip: "Previous"; enabled: playerState.hasTrack; onClicked: playerState.previous() }
            PlayButton { objectName: "playerPlayPause"; anchors.verticalCenter: parent.verticalCenter; size: root.dense ? "card" : "bar"; playing: playerState.playing; enabled: playerState.hasTrack; onClicked: playerState.togglePlayback() }
            IconButton { size: root.controlSize; iconName: "next"; tip: "Next"; enabled: playerState.hasTrack; onClicked: playerState.next() }
            IconButton {
                id: repeatButton
                objectName: "repeatButton"
                size: root.controlSize
                iconName: playerState.repeat === "one" ? "repeatOne" : "repeat"
                iconColor: playerState.repeat !== "off" || playerState.loopStart >= 0 ? themeState.accent : themeState.secondary
                tip: (playerState.loopStart >= 0 ? "A " + Theme.timeLabel(playerState.loopStart)
                     + (playerState.loopEnd >= 0 ? " – B " + Theme.timeLabel(playerState.loopEnd) : "") : "Repeat: " + playerState.repeat)
                     + " · Right-click for A–B loop"
                enabled: playerState.hasTrack
                onClicked: if (playerState.loopStart >= 0) playerState.clearLoop(); else appState.requestAction("repeat")
                function showLoop() { loopMenu.popup(repeatButton, (width - loopMenu.width) / 2, -loopMenu.height - Theme.space2) }
                TapHandler { acceptedButtons: Qt.RightButton; onTapped: repeatButton.showLoop() }
                Keys.onPressed: event => {
                    if (event.key === Qt.Key_Menu || event.key === Qt.Key_F10 && event.modifiers & Qt.ShiftModifier) {
                        event.accepted = true
                        showLoop()
                    }
                }
                ThemedMenu {
                    id: loopMenu
                    objectName: "loopMenu"
                    ContextMenuItem { objectName: "markLoopStart"; text: "Set A at " + Theme.timeLabel(loopMenu.opened ? playerState.position : 0); onTriggered: playerState.markLoopStart() }
                    ContextMenuItem {
                        objectName: "markLoopEnd"
                        text: "Loop to B at " + Theme.timeLabel(loopMenu.opened ? playerState.position : 0)
                        enabled: loopMenu.opened && playerState.loopStart >= 0 && playerState.position >= playerState.loopStart + 0.5
                        onTriggered: playerState.markLoopEnd()
                    }
                    ContextMenuItem { text: "Clear A–B Loop"; enabled: playerState.loopStart >= 0; onTriggered: playerState.clearLoop() }
                }
            }
        }
        BusyIndicator { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; width: 28; height: 28; visible: playerState.busy; running: visible }
    }
    Row {
        id: tools
        anchors.right: parent.right; anchors.rightMargin: Theme.space3
        anchors.verticalCenter: parent.verticalCenter
        AppButton {
            id: listenAlongStop
            objectName: "listenAlongStop"
            anchors.verticalCenter: parent.verticalCenter
            visible: root.following && !root.overflow
            size: "sm"
            text: "Listening Along · Stop"
            Accessible.name: "Stop Listening Along"
            onClicked: listenAlongState.stop()
        }
        IconButton {
            id: moreButton
            objectName: "playerMoreButton"
            size: root.toolSize; iconName: "more"
            tip: root.overflow ? "More" : "Current Song Options"
            enabled: playerState.hasTrack || root.overflow
            onClicked: {
                songMenu.media = playerState.hasTrack ? playerState.currentTrack : ({})
                songMenu.popup(moreButton, (moreButton.width - songMenu.width) / 2, -songMenu.height - Theme.space2)
            }
        }
        IconButton {
            id: sleepButton
            objectName: "sleepTimerButton"
            size: root.toolSize
            visible: root.hasSleepTimer && !root.overflow
            iconName: "timer"
            iconColor: visible && playbackOptions.sleepRemaining > 0 ? themeState.accent : themeState.secondary
            tip: visible && playbackOptions.sleepRemaining > 0 ? "Sleep Timer: pauses in " + Theme.timeLabel(playbackOptions.sleepRemaining) : "Sleep Timer"
            onClicked: root.toggleSleepMenu(sleepButton)
        }
        IconButton { size: root.toolSize; id: nowPlayingToggle; objectName: "nowPlayingViewToggle"; visible: !root.overflow; iconName: "nowPlaying"; tip: appState.nowPlayingOpen ? "Close Now Playing" : "Now Playing"; checked: appState.nowPlayingOpen; iconColor: checked ? themeState.accent : themeState.secondary; onClicked: appState.toggleNowPlaying() }
        IconButton { size: root.toolSize; id: queueToggle; objectName: "queueToggle"; visible: !root.overflow; iconName: "queue"; tip: appState.queueOpen ? "Close Queue" : "Queue"; checked: appState.queueOpen; iconColor: checked ? themeState.accent : themeState.secondary; onClicked: appState.toggleQueue() }
        IconButton { size: root.toolSize; id: lyricsToggle; objectName: "lyricsToggle"; visible: !root.overflow; iconName: "lyrics"; tip: appState.lyricsOpen ? "Close Lyrics" : "Lyrics"; checked: appState.lyricsOpen; iconColor: checked ? themeState.accent : themeState.secondary; onClicked: appState.toggleLyrics() }
        IconButton { size: root.toolSize; id: volume; objectName: "volumeButton"; iconName: appState.volume > 0 ? "volume" : "muted"; tip: root.compact ? "Volume" : appState.volume > 0 ? "Mute" : "Unmute"; onClicked: root.compact ? volumePopup.open() : appState.toggleMute() }
        AccentSlider { anchors.verticalCenter: parent.verticalCenter; width: root.volumeSliderWidth; height: Theme.iconButtonLarge; visible: !root.compact; from: 0; to: 100; value: appState.volume; Accessible.name: "Volume"; onMoved: appState.setVolume(Math.round(value)) }
        IconButton { size: root.toolSize; id: immersiveToggle; objectName: "immersiveToggle"; enabled: playerState.hasTrack; iconName: appState.expanded ? "down" : "up"; tip: appState.expanded ? "Return to Browsing" : "Open Immersive Player"; onClicked: appState.requestAction("expandPlayer") }
    }
    function toggleSleepMenu(anchor) { sleepMenu.opened ? sleepMenu.close() : sleepMenu.popup(anchor, (anchor.width - sleepMenu.width) / 2, -sleepMenu.height - Theme.space2) }
    // The current song's options; once the bar is too narrow for every control, the controls it dropped follow them.
    MediaMenu {
        id: songMenu
        objectName: "playerSongMenu"
        context: ({nowPlaying: true})
        ThemedMenuSeparator { visible: root.overflow && playerState.hasTrack; height: visible ? implicitHeight : 0 }
        ContextMenuItem { objectName: "overflowNowPlaying"; visible: root.overflow; height: visible ? implicitHeight : 0; text: appState.nowPlayingOpen ? "Close Now Playing" : "Now Playing"; onTriggered: appState.toggleNowPlaying() }
        ContextMenuItem { objectName: "overflowQueue"; visible: root.overflow; height: visible ? implicitHeight : 0; text: appState.queueOpen ? "Close Queue" : "Queue"; onTriggered: appState.toggleQueue() }
        ContextMenuItem { objectName: "overflowLyrics"; visible: root.overflow; height: visible ? implicitHeight : 0; text: appState.lyricsOpen ? "Close Lyrics" : "Lyrics"; onTriggered: appState.toggleLyrics() }
        ContextMenuItem {
            objectName: "overflowSleepTimer"
            visible: root.overflow && root.hasSleepTimer; height: visible ? implicitHeight : 0
            text: visible && playbackOptions.sleepRemaining > 0 ? "Sleep Timer: pauses in " + Theme.timeLabel(playbackOptions.sleepRemaining) : "Sleep Timer"
            // Opens once this menu has closed, so the timer menu isn't closed with it.
            onTriggered: Qt.callLater(root.toggleSleepMenu, moreButton)
        }
        ContextMenuItem { objectName: "overflowListenAlongStop"; visible: root.overflow && root.following; height: visible ? implicitHeight : 0; text: "Stop Listening Along"; onTriggered: listenAlongState.stop() }
    }
    // A small popover above the timer button, not a dialog: pick a time, turn it off, or click away.
    ThemedMenu {
        id: sleepMenu
        objectName: "sleepTimerMenu"
        implicitWidth: 200
        ContextMenuItem {
            objectName: "sleepTimerRemaining"
            visible: typeof playbackOptions !== "undefined" && playbackOptions.sleepRemaining > 0
            height: visible ? implicitHeight : 0
            enabled: false
            text: visible ? "Pauses in " + Theme.timeLabel(playbackOptions.sleepRemaining) : ""
        }
        ContextMenuItem { objectName: "sleepPreset-5"; text: "5 minutes"; onTriggered: playbackOptions.startSleep(5) }
        ContextMenuItem { objectName: "sleepPreset-10"; text: "10 minutes"; onTriggered: playbackOptions.startSleep(10) }
        ContextMenuItem { objectName: "sleepPreset-15"; text: "15 minutes"; onTriggered: playbackOptions.startSleep(15) }
        ContextMenuItem { objectName: "sleepPreset-30"; text: "30 minutes"; onTriggered: playbackOptions.startSleep(30) }
        ContextMenuItem { objectName: "sleepPreset-45"; text: "45 minutes"; onTriggered: playbackOptions.startSleep(45) }
        ContextMenuItem { objectName: "sleepPreset-60"; text: "60 minutes"; onTriggered: playbackOptions.startSleep(60) }
        ThemedMenuSeparator { visible: sleepOff.visible; height: visible ? implicitHeight : 0 }
        ContextMenuItem {
            id: sleepOff
            objectName: "cancelSleep"
            visible: typeof playbackOptions !== "undefined" && playbackOptions.sleepRemaining > 0
            height: visible ? implicitHeight : 0
            text: "Turn Off Timer"
            onTriggered: playbackOptions.cancelSleep()
        }
    }
    Popup {
        id: volumePopup
        objectName: "volumePopup"
        x: root.width - width - 12; y: -height - 8; width: 188; height: 56; padding: Theme.space2
        background: Rectangle { color: themeState.surfaceRaised; radius: Theme.radiusSurface; border.color: themeState.borderSubtle; border.width: 1 }
        contentItem: AccentSlider { objectName: "volumePopupSlider"; from: 0; to: 100; value: appState.volume; Accessible.name: "Volume"; onMoved: appState.setVolume(Math.round(value)) }
    }
}
