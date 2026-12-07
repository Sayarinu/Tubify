import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Window
import "Theme.js" as Theme
import "components"
import "dialogs"
import "pages"
import "player"
import "settings"
import "shell"

ApplicationWindow {
    id: window
    visible: false
    width: appState.initialWidth
    height: appState.initialHeight
    minimumWidth: 920
    minimumHeight: 620
    title: appState.fixtureMode ? "Tubify · Visual Fixture" : "Tubify"
    color: themeState.background
    font.pixelSize: Theme.body
    palette.window: themeState.surface
    palette.base: themeState.background
    palette.alternateBase: themeState.surface
    palette.button: themeState.surface
    palette.text: themeState.foreground
    palette.placeholderText: themeState.secondary
    palette.windowText: themeState.foreground
    palette.buttonText: themeState.foreground
    palette.accent: themeState.accent
    palette.highlight: themeState.accent
    palette.highlightedText: themeState.onAccent
    palette.midlight: themeState.hover
    palette.mid: themeState.border
    palette.light: themeState.border
    palette.dark: themeState.background
    palette.link: themeState.accent
    // Warm the image cache with the next song's cover at the player bar's size, so a track change never shows a blank cover.
    Image {
        objectName: "nextArtworkPreload"
        readonly property var track: (playerState.upcomingTracks || [])[0] || ({})
        readonly property string key: track.videoId || ""
        readonly property int size: Math.ceil(player.coverSize * Screen.devicePixelRatio * appState.uiScaleFactor)
        visible: false
        asynchronous: true
        // The same source the bar's cover picks: a saved cover first, then the song's thumbnail.
        source: {
            if (!key || !downloadsState.initialized) return ""
            downloadsState.artworkRevision
            return downloadsState.artworkFor(key) || track.thumbnail || ""
        }
        sourceSize.width: size
        sourceSize.height: size
    }
    // Load the playing song's full-screen artwork while the full-screen player is closed, so opening it
    // shows the large cover at once instead of fetching it then. Sized like the stage's square cover in
    // this window; it is never drawn, but stays visible so the cover asks for its large artwork.
    Cover {
        objectName: "stageArtworkPreload"
        // The full-screen player's artwork box, so this loads the size it will show.
        width: Math.min(Math.max(80, Math.min(1280, uiRoot.width - window.panelSpace - 48)), Math.max(80, Math.min(720, uiRoot.height - window.playerInset - 200)) * artworkAspect)
        height: width / artworkAspect
        opacity: 0
        enabled: false
        Accessible.ignored: true
        largeArtwork: true
        media: playerState.currentTrack
        source: playerState.currentTrack.largeThumbnail || playerState.currentTrack.thumbnail || ""
        mediaKey: playerState.currentTrack.videoId || playerState.currentTrack.id || ""
    }
    // The sidebar collapses to an icon rail when the full sidebar would leave the page in the compact breakpoint.
    // Measured with the saved widths, so collapsing never feeds back into the decision.
    readonly property bool wideNavigation: Theme.breakpoint(uiRoot.width - appState.sidebarWidth - (panelOpen ? appState.panelWidth + 2 * panelGap : 0)) !== "compact"
    readonly property bool compactNavigation: !window.chromeHidden && window.panelOpen && uiRoot.width < 780
    onCompactNavigationChanged: navigationDrawer.close()
    readonly property bool panelOpen: appState.panel !== ""
    // The panel card keeps the player bar's margin from the window edge, from the bar and from the page.
    readonly property real panelGap: Theme.space3
    // The panel never takes the last 480 px from the page; below that it stops at its 280 px minimum.
    readonly property real panelBudget: Math.max(280, uiRoot.width - navigationEdge.width - 480 - 2 * panelGap)
    readonly property real panelWidth: Math.min(appState.panelWidth, panelBudget)
    // What the panel and its gaps take from the right of the window. The full player's background runs underneath.
    readonly property real panelSpace: panelOpen ? panelWidth + 2 * panelGap : 0
    // The same space, following the panel while it slides.
    readonly property real panelSlideSpace: (panelWidth + 2 * panelGap) * sidePanel.revealed
    // The pages, the sidebar and the panel run behind the floating bar; this is how far up it reaches.
    readonly property real playerInset: player.height + player.anchors.bottomMargin
    function restorePanelFocus() {
        Qt.callLater(function() {
            // A panel sliding out is disabled at once, which drops its focus to the window root.
            var focused = window.activeFocusItem
            if (focused && (!focused.visible || !focused.enabled || !focused.parent)) {
                if (window.panelOpen) panelHeader.focusControl()
                else player.focusPanelToggle(sidePanel.page)
            }
        })
    }
    Component.onCompleted: { lyricState.setActive(appState.lyricsOpen); fitOverlay() }
    Connections { target: appState; function onPanelChanged() { lyricState.setActive(appState.lyricsOpen); window.restorePanelFocus() } }
    property var browseFocus: null
    property real browseWidth: 0
    property real browseHeight: 0
    // While the expanded player slides, it holds its full-size geometry and the page and navigation stay beneath it.
    property bool immersiveClosing: false
    property bool immersiveOpening: false
    readonly property bool chromeHidden: appState.expanded && !immersiveOpening
    function focusSearch() {
        appState.setExpanded(false)
        Qt.callLater(header.focusSearch)
    }
    Connections {
        target: appState
        function onAppearanceChanged() { Qt.callLater(window.revealActiveScrollFocus) }
        function onPlayerViewChanging(entering) {
            if (entering) {
                window.browseFocus = window.activeFocusItem
                window.browseWidth = pages.width
                window.browseHeight = pages.height
            }
            immersive.slide(entering)
        }
        function onPlayerViewChanged() {
            Qt.callLater(function() {
                if (appState.expanded && immersive.item) immersive.item.focusStage()
                else if (window.browseFocus && window.browseFocus.visible && window.browseFocus.enabled) window.browseFocus.forceActiveFocus()
                else player.focusImmersiveToggle()
            })
        }
    }
    onClosing: function(event) {
        appState.saveWindowGeometry(x, y, width, height)
        if (lifecycleState.hideOnClose()) event.accepted = false
    }
    function revealScrolledFocus(scroll) {
        var item = window.activeFocusItem
        if (!item || !scroll || !scroll.visible) return
        var ancestor = item
        while (ancestor && ancestor !== scroll) ancestor = ancestor.parent
        if (!ancestor) return
        var flick = scroll.contentItem
        var point = item.mapToItem(flick.contentItem, 0, 0)
        if (point.y < flick.contentY) flick.contentY = Math.max(0, point.y)
        else if (point.y + item.height > flick.contentY + flick.height)
            flick.contentY = Math.min(flick.contentHeight - flick.height, point.y + item.height - flick.height)
    }
    readonly property var focusedScrollView: {
        var ancestor = window.activeFocusItem
        while (ancestor && !(ancestor instanceof ScrollView)) ancestor = ancestor.parent
        return ancestor
    }
    function revealActiveScrollFocus() { revealScrolledFocus(focusedScrollView) }
    onActiveFocusItemChanged: Qt.callLater(revealActiveScrollFocus)
    // Font metrics and wrapped content can settle after focus has already moved.
    Connections {
        target: window.focusedScrollView ? window.focusedScrollView.contentItem : null
        function onContentHeightChanged() { Qt.callLater(window.revealActiveScrollFocus) }
        function onHeightChanged() { Qt.callLater(window.revealActiveScrollFocus) }
    }
    property bool editingText: activeFocusItem instanceof TextInput || activeFocusItem instanceof TextEdit
    // Open dialogs, menus and the navigation drawer take keyboard focus and sit in the overlay while shown,
    // so any of them blocks the shortcuts without being listed here. Tooltips and search suggestions don't take focus,
    // and the player bar's sleep timer popover is meant to leave the shortcuts working.
    readonly property int focusedPopups: Overlay.overlay ? Overlay.overlay.children.filter(item => item.visible && item.focus).length : 0
    readonly property bool modalOpen: focusedPopups > (player.sleepMenuOpen ? 1 : 0)
    property bool playbackShortcuts: !editingText && !modalOpen && !mediaMenu.opened

    // Content zoom is independent of the platform device-pixel ratio.
    Overlay.overlay.transform: Scale { xScale: appState.uiScaleFactor; yScale: appState.uiScaleFactor }
    // Qt's overlay resizes itself to the window on every window resize.
    function fitOverlay() {
        var overlay = window.Overlay.overlay
        if (overlay.width !== uiRoot.width) overlay.width = uiRoot.width
        if (overlay.height !== uiRoot.height) overlay.height = uiRoot.height
    }
    Connections { target: window.Overlay.overlay; function onWidthChanged() { window.fitOverlay() } function onHeightChanged() { window.fitOverlay() } }
    Item {
        id: uiRoot
        objectName: "scaledContent"
        width: window.width / appState.uiScaleFactor
        height: window.height / appState.uiScaleFactor
        scale: appState.uiScaleFactor
        transformOrigin: Item.TopLeft
        onWidthChanged: window.fitOverlay()
        onHeightChanged: window.fitOverlay()

    Item { id: navigationEdge; width: window.compactNavigation ? 0 : sidebar.width }
    Drawer {
        id: navigationDrawer
        objectName: "navigationDrawer"
        width: Math.min(appState.sidebarWidth, uiRoot.width - 48)
        height: uiRoot.height - player.height - 24
        padding: 0
        modal: true; focus: true
        onOpened: sidebar.forceActiveFocus()
        onClosed: if (window.compactNavigation) header.focusNavigationToggle()
        enter: Transition { enabled: !appState.reducedMotion }
        exit: Transition { enabled: !appState.reducedMotion }
        contentItem: Item { id: drawerContent }
    }

    NavigationSidebar {
        id: sidebar
        parent: window.compactNavigation ? drawerContent : uiRoot
        // The drawer has room for the names, so it always shows the full sidebar.
        wide: window.wideNavigation || window.compactNavigation
        collapsed: window.chromeHidden
        width: window.chromeHidden ? 0 : window.compactNavigation ? navigationDrawer.width : !window.wideNavigation ? Theme.railWidth : Math.min(appState.sidebarWidth, Math.max(180, uiRoot.width - (window.panelOpen ? 280 + 480 + 2 * window.panelGap : 320)))
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        bottomInset: window.compactNavigation ? 0 : window.playerInset
        onNavigated: navigationDrawer.close()
    }

    MainHeader {
        id: header
        anchors.left: navigationEdge.right
        // Follows the panel's slide, so its buttons never end up underneath the panel.
        anchors.right: parent.right
        anchors.rightMargin: window.panelSlideSpace
        dividerExtension: Math.min(window.panelGap, anchors.rightMargin)
        panelRevealed: sidePanel.revealed
        compactNavigation: window.compactNavigation
        collapsed: window.chromeHidden
        onNavigationRequested: navigationDrawer.open()
        onSettingsRequested: settingsDialog.open()
        onAccountRequested: accountDialog.open()
        onUpdateRequested: updateDialog.open()
    }

    PlaybackSettings { id: playbackSettings; host: settingsDialog }
    DownloadsSettings { id: downloadsSettings; host: settingsDialog }
    UpdateSettings { id: updateSettings; host: settingsDialog }
    TroubleshootingSettings { id: troubleshootingSettings; host: settingsDialog }
    AboutSettings { id: aboutSettings; host: settingsDialog }
    UpdateDialog { id: updateDialog }
    DesktopSettings { id: desktopSettings; host: settingsDialog }
    DiscordSettings { id: discordSettings; host: settingsDialog }
    CastSettings { id: castSettings; host: settingsDialog }
    Loader { active: trayState.enabled; sourceComponent: TrayPlayer { palette: window.palette } }

    SettingsDialog {
        id: settingsDialog
        currentPage: appearanceSettings
        sections: [
            { title: "General", pages: [appearanceSettings, playbackSettings, downloadsSettings, lyricsSettings] },
            { title: "Application", pages: [desktopSettings] },
            { title: "Connections", pages: [discordSettings, lastFmSettings] },
            { title: "Experimental Features", pages: [castSettings] },
            { title: "Support", pages: [updateSettings, troubleshootingSettings, aboutSettings] }
        ]
        onClosed: header.focusSettingsButton()
    }
    LyricsSettings { id: lyricsSettings; host: settingsDialog }
    LastFmSettings { id: lastFmSettings; host: settingsDialog }
    LinkPreview { id: linkPreview }
    HandoffDialog { id: handoffDialog }
    CastPairingDialog { id: castPairingDialog }
    Connections {
        target: typeof castState !== "undefined" ? castState : null
        function onPairingRequested() { castPairingDialog.open() }
    }
    Connections {
        target: typeof handoffState !== "undefined" ? handoffState : null
        function onRequested() { handoffDialog.open() }
    }
    Connections {
        target: typeof linkState !== "undefined" ? linkState : null
        function onPreviewRequested() { linkPreview.open() }
    }

    Rectangle {
        id: reconnectBanner
        objectName: "reconnectBanner"
        anchors.left: navigationEdge.right
        anchors.right: parent.right
        anchors.top: header.bottom
        // A session renews itself in the background; the bar only appears once a renewal
        // has held something up for two seconds, or when the person has to sign in again.
        readonly property bool renewing: accountState.renewalSlow && !accountState.reconnect
        visible: accountState.reconnect || renewing
        height: visible ? 44 : 0
        // A light wash of the error colour keeps the primary text readable on light and dark themes.
        color: renewing ? themeState.surface : Qt.tint(themeState.surface, Qt.alpha(themeState.error, 0.16))
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: reconnectBanner.renewing ? themeState.border : Qt.alpha(themeState.error, 0.4) }
        Text {
            anchors.left: parent.left; anchors.leftMargin: Theme.space5
            anchors.right: reconnectButton.left; anchors.rightMargin: Theme.space4
            anchors.verticalCenter: parent.verticalCenter
            text: reconnectBanner.renewing ? "Reconnecting to YouTube Music…" : "Reconnect your account. Downloaded music remains available."
            textFormat: Text.PlainText
            color: themeState.foreground; font.pixelSize: Theme.body; elide: Text.ElideRight
        }
        AppButton { id: reconnectButton; visible: !reconnectBanner.renewing; variant: "primary"; anchors.right: parent.right; anchors.rightMargin: Theme.space4; anchors.verticalCenter: parent.verticalCenter; text: accountState.signInAvailable ? "Sign In Again" : "Reconnect"; enabled: !accountState.busy && !accountState.signingIn; onClicked: accountState.signInAvailable ? accountState.signIn() : appState.openAccount() }
    }

    Item {
        id: content
        objectName: "pageContent"
        anchors.left: navigationEdge.right
        anchors.right: window.panelOpen ? sidePanel.left : parent.right
        anchors.rightMargin: window.panelOpen ? window.panelGap : 0
        anchors.top: reconnectBanner.bottom
        // Pages show through the margins around the floating bar and scroll their ends clear of it.
        anchors.bottom: parent.bottom
        Loader {
            id: pages
            objectName: "browseLoader"
            // Keep the page and its viewport alive while the stage uses the available space.
            width: window.chromeHidden ? window.browseWidth : parent.width
            height: window.chromeHidden ? window.browseHeight : parent.height
            visible: !window.chromeHidden
            enabled: !appState.expanded
            // Pages ease in on every navigation instead of swapping abruptly.
            transform: Translate { id: pageShift }
            function enter() {
                if (appState.reducedMotion) { pageEnter.stop(); opacity = 1; pageShift.y = 0; return }
                pageEnter.restart()
            }
            ParallelAnimation {
                id: pageEnter
                NumberAnimation { target: pages; property: "opacity"; from: 0; to: 1; duration: Theme.motionMedium; easing.type: Easing.OutCubic }
                NumberAnimation { target: pageShift; property: "y"; from: 12; to: 0; duration: Theme.motionSlow; easing.type: Easing.OutCubic }
            }
            onLoaded: enter()
            Connections { target: catalogState; function onNavigationStarted() { pages.enter() } }
            function syncPage() {
                var route = catalogState.route
                var target = route === "downloads" ? downloadsPage
                    : route === "local" ? localPage
                    : route === "album" || route === "playlist" ? collectionPage
                    : route === "artist" ? artistPage
                    : route === "search" ? searchPage
                    : route.indexOf("library_") === 0 || route === "history" || appState.page === "Library" && route === "home" ? libraryPage
                    : browsePage
                if (sourceComponent !== target) sourceComponent = target
            }
            // Coalesce route and shell updates before replacing an incubating page.
            Component.onCompleted: Qt.callLater(syncPage)
            Connections { target: catalogState; function onChanged() { Qt.callLater(pages.syncPage) } }
            Connections { target: appState; function onPageChanged() { Qt.callLater(pages.syncPage) } }
            Component { id: downloadsPage; DownloadsPane {} }
            Component { id: localPage; LocalMusicPane {} }
            Component { id: collectionPage; CollectionPane {} }
            Component { id: artistPage; ArtistPane {} }
            Component { id: searchPage; SearchPane {} }
            Component { id: libraryPage; LibraryPane {} }
            Component { id: browsePage; BrowsePane {} }
            Binding { target: pages.item; property: "bottomInset"; value: window.playerInset; when: pages.item !== null }
        }

        Loader {
            id: immersive
            objectName: "immersiveLoader"
            // While sliding, hold the expanded geometry so the sidebar and header beneath it don't re-lay out the pane;
            // content sits above them, and the docks and player bar above it.
            readonly property bool covering: window.immersiveOpening || window.immersiveClosing
            property rect coverArea: Qt.rect(0, 0, 0, 0)
            x: covering ? coverArea.x - content.x : 0
            y: covering ? coverArea.y - content.y : 0
            width: covering ? coverArea.width : parent.width + window.panelSpace
            // The player reaches the bar; pages keep their gap above it.
            height: covering ? coverArea.height : parent.height - window.playerInset
            z: 1
            // Loaded only while open or sliding; the page beneath keeps its route, scroll and focus.
            active: appState.expanded || window.immersiveOpening || window.immersiveClosing
            visible: appState.expanded || covering
            // The closing pane only animates; input and focus belong to the pages beneath it.
            enabled: appState.expanded
            sourceComponent: Component { ExpandedPane { rightInset: window.panelSpace; slidingInset: window.panelSlideSpace; bottomInset: window.playerInset } }
            onLoaded: if (appState.expanded) item.focusStage()
            transform: Translate { id: immersiveShift }
            property bool opening: true
            // Runs before the expanded flag flips, so the pane starts off-screen and the chrome is still laid out.
            function slide(entering) {
                immersiveSlide.stop()
                var shown = visible
                if (!covering) {
                    // Opening computes the area the pane will fill once the sidebar and header have gone.
                    var bannerHeight = reconnectBanner.visible ? reconnectBanner.height : 0
                    // The page runs behind the bar; the pane covers only what is above it.
                    var gap = -window.playerInset
                    coverArea = entering ? Qt.rect(0, bannerHeight, content.x + content.width + window.panelSpace, content.y + content.height + gap - bannerHeight)
                                         : Qt.rect(content.x, content.y, content.width + window.panelSpace, content.height + gap)
                }
                window.immersiveOpening = entering && !appState.reducedMotion
                window.immersiveClosing = !entering && !appState.reducedMotion
                if (appState.reducedMotion) {
                    immersiveShift.y = 0
                    return
                }
                // The tint runs behind the bar, so the pane starts and ends below the window's bottom edge;
                // reopening mid-close reverses from where it is.
                if (entering && !shown) immersiveShift.y = coverArea.height + window.playerInset
                opening = entering
                immersiveTarget.to = entering ? 0 : coverArea.height + window.playerInset
                immersiveSlide.start()
            }
            // The pane stays opaque: it still spans the sidebar while closing, so any fade would show its artwork over the page.
            SequentialAnimation {
                id: immersiveSlide
                NumberAnimation { id: immersiveTarget; target: immersiveShift; property: "y"; duration: Theme.motionSlow; easing.type: immersive.opening ? Easing.OutCubic : Easing.InCubic }
                // Stopping to reverse skips this, so the geometry is only released once a slide has finished.
                ScriptAction { script: { window.immersiveOpening = false; window.immersiveClosing = false } }
            }
        }

    }

    DockPanel {
        id: sidePanel
        objectName: "sidePanel"
        // Holds on to the panel being closed while it slides out.
        property string page: appState.panel
        // What's drawn: during a switch it stays on the old panel until that has faded out.
        property string shownPage: page
        property string openPanel: appState.panel
        Connections {
            target: appState
            function onPanelChanged() {
                var wasOpen = sidePanel.openPanel !== ""
                sidePanel.openPanel = appState.panel
                if (appState.panel) sidePanel.showPage(appState.panel, wasOpen)
            }
        }
        function showPage(name, animated) {
            page = name
            if (!animated || appState.reducedMotion) {
                // A closed panel opening has its own slide.
                pageSwitch.stop()
                panelBody.opacity = 1
                panelPages.shift = 0
                shownPage = name
            } else if (pageSwitch.running || shownPage !== name) {
                pageSwitch.restart()
            }
        }
        SequentialAnimation {
            id: pageSwitch
            NumberAnimation { target: panelBody; property: "opacity"; to: 0; duration: Theme.motionFast; easing.type: Easing.InCubic }
            ScriptAction { script: { sidePanel.shownPage = sidePanel.page; window.restorePanelFocus() } }
            ParallelAnimation {
                NumberAnimation { target: panelBody; property: "opacity"; to: 1; duration: Theme.motionMedium; easing.type: Easing.OutCubic }
                NumberAnimation { target: panelPages; property: "shift"; from: 12; to: 0; duration: Theme.motionMedium; easing.type: Easing.OutCubic }
            }
        }
        property string queueTab: "Queue"
        shown: window.panelOpen
        anchors.top: parent.top; anchors.topMargin: window.panelGap
        anchors.right: parent.right; anchors.rightMargin: window.panelGap
        anchors.bottom: parent.bottom; anchors.bottomMargin: window.panelGap
        width: window.panelWidth
        Item {
            id: panelBody
            objectName: "panelBody"
            anchors.fill: parent
            // Keeps the incoming pane inside the card while it slides.
            clip: pageSwitch.running
            Item {
                id: panelPages
                objectName: "panelPages"
                property real shift: 0
                anchors.fill: parent
                anchors.topMargin: panelHeader.height
                // The card runs behind the bar; its panes stop at the bar's top.
                anchors.bottomMargin: window.playerInset - window.panelGap
                transform: Translate { x: panelPages.shift }
                // Each pane is built only while the panel shows it, including its slide out.
                Loader { active: sidePanel.visible && sidePanel.shownPage === "Lyrics"; anchors.fill: parent; sourceComponent: LyricsPane {} }
                Loader { id: queueLoader; active: sidePanel.visible && sidePanel.shownPage === "Queue" && sidePanel.queueTab === "Queue"; anchors.fill: parent; sourceComponent: QueuePane {} }
                Loader { active: sidePanel.visible && sidePanel.shownPage === "Queue" && sidePanel.queueTab === "Recently played"; anchors.fill: parent; sourceComponent: RecentlyPlayedPane {} }
                Loader { active: sidePanel.visible && sidePanel.shownPage === "NowPlaying"; anchors.fill: parent; sourceComponent: NowPlayingPane {} }
            }
        }
        DockHeader {
            id: panelHeader
            // Its divider continues the line under the page header, whose height collapses in the full player.
            height: header.fullHeight - window.panelGap
            title: sidePanel.shownPage === "NowPlaying" ? "Now Playing" : sidePanel.shownPage
            tabs: sidePanel.shownPage === "Queue" ? ["Queue", "Recently played"] : []
            currentTab: sidePanel.queueTab
            labelOpacity: panelBody.opacity
            onTabSelected: tab => sidePanel.queueTab = tab
            onCloseRequested: appState.setPanel("")
        }
        Rectangle { objectName: "panelBorder"; anchors.fill: parent; radius: sidePanel.radius; color: "transparent"; border.color: themeState.border }
        PanelResizeHandle {
            objectName: "panelResizeHandle"
            panelWidth: sidePanel.width
            onResized: function(value) { appState.setPanelWidth(value) }
            onFinished: appState.saveSidebarWidths()
        }
    }

    PlayerBar {
        id: player
        // The sidebar is reparented here after the bar is built, which would stack it on top; the bar floats over it.
        z: 1
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        anchors.margins: Theme.space3
    }

    Toast {
        id: toast
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: player.top; anchors.bottomMargin: Theme.space4
        inlineMessages: ((pages.item && pages.item.inlineMessages) || []).concat(playlistDialogs.inlineMessages, (queueLoader.item && queueLoader.item.inlineMessages) || [])
        // Each source posts when its message changes, so an unchanged message is never re-queued.
        readonly property string queueText: browseState.queueMessage
        readonly property string actionsText: actionsState.message
        readonly property string libraryText: libraryState.message
        readonly property string playerText: playerState.message
        readonly property string downloadsText: downloadsState.message
        onQueueTextChanged: post("queue", queueText)
        onActionsTextChanged: post("actions", actionsText)
        onLibraryTextChanged: post("library", libraryText)
        onPlayerTextChanged: post("player", playerText, playerText.indexOf("Press Play to retry") >= 0 ? "Retry" : "", function() { if (!playerState.playing) playerState.togglePlayback() })
        onDownloadsTextChanged: post("downloads", downloadsText)
        Component.onCompleted: { post("queue", queueText); post("actions", actionsText); post("library", libraryText); post("player", playerText); post("downloads", downloadsText) }
    }

    AccountDialog { id: accountDialog }
    AppearanceSettings { id: appearanceSettings; host: settingsDialog; dialogParent: uiRoot }
    Connections { target: appState; function onAccountDialogRequested() { accountDialog.open() } }
    Connections { target: appState; function onPageChanged() { if (appState.page === "Search") header.showQuery(appState.query) } }
    MediaMenu { id: mediaMenu }
    PlaylistDialogs { id: playlistDialogs; anchors.fill: parent }
    AudioFilesDeletionDialog { }
    Connections { target: appState; function onMenuRequested(media, context) { if (trayState.popupActive) return; mediaMenu.media = media; mediaMenu.context = context; mediaMenu.popup() } }
    ThemedDialog {
        id: shortcutHelp
        objectName: "shortcutHelpDialog"
        height: Math.min(implicitHeight, uiRoot.height - 48)
        width: Math.min(580, uiRoot.width - 80)
        anchors.centerIn: parent
        title: "Keyboard Shortcuts"
        // Opened from the keyboard, so the list takes focus: Up and Down move a focus ring through it.
        onOpened: shortcutList.forceActiveFocus()
        contentItem: ListView {
            id: shortcutList
            objectName: "shortcutList"
            implicitHeight: contentHeight
            clip: true
            keyNavigationEnabled: true
            boundsBehavior: Flickable.StopAtBounds
            activeFocusOnTab: true
            ScrollBar.vertical: ScrollBar {}
            model: [
                ["Space", "Play / pause"], ["Shift+N / Shift+P", "Next / previous"], ["Left / Right", "Seek 5 seconds"],
                ["Shift+Left / Shift+Right", "Seek 10 seconds"], ["+ / −", "Volume"], ["M", "Mute"], ["S / R", "Shuffle / repeat"],
                ["F / Escape", "Open / close immersive player"], ["/ or Ctrl+F", "Search"], ["Alt+Left / Alt+Right", "Back / forward"],
                ["Alt+Up / Alt+Down", "Move focused queue entry"], ["Delete", "Remove focused queue entry"]
            ]
            delegate: Item {
                id: shortcutRow
                required property var modelData
                required property int index
                width: ListView.view.width
                height: Theme.buttonMedium
                Accessible.role: Accessible.ListItem
                Accessible.name: modelData[1] + ": " + modelData[0]
                RowHighlight { anchors.fill: parent; focused: shortcutRow.ListView.isCurrentItem && shortcutList.activeFocus }
                Text {
                    anchors.left: parent.left; anchors.leftMargin: Theme.space2; anchors.right: keys.left; anchors.rightMargin: Theme.space3
                    anchors.verticalCenter: parent.verticalCenter
                    text: shortcutRow.modelData[1]; textFormat: Text.PlainText; elide: Text.ElideRight
                    color: themeState.foreground; font.pixelSize: Theme.body
                }
                Rectangle {
                    id: keys
                    anchors.right: parent.right; anchors.rightMargin: Theme.space2; anchors.verticalCenter: parent.verticalCenter
                    width: keyText.implicitWidth + Theme.space3; height: Theme.iconLarge
                    radius: Theme.radiusArtSmall; color: themeState.hoverOverlay; border.color: themeState.borderSubtle; border.width: 1
                    Text { id: keyText; anchors.centerIn: parent; text: shortcutRow.modelData[0]; textFormat: Text.PlainText; color: themeState.foreground; font.pixelSize: Theme.small; font.weight: Font.DemiBold }
                }
            }
        }
    }
    Shortcut { sequence: "Alt+Left"; enabled: window.playbackShortcuts; onActivated: { appState.setExpanded(false); browseState.back() } }
    Shortcut { sequence: "Alt+Right"; enabled: window.playbackShortcuts; onActivated: { appState.setExpanded(false); browseState.forward() } }
    Shortcut { sequence: "/"; enabled: window.playbackShortcuts; onActivated: window.focusSearch() }
    Shortcut { sequence: "Ctrl+F"; enabled: !window.modalOpen; onActivated: window.focusSearch() }
    Shortcut { sequence: "Space"; enabled: window.playbackShortcuts; onActivated: playerState.togglePlayback() }
    Shortcut { sequence: "Shift+N"; enabled: window.playbackShortcuts; onActivated: playerState.next() }
    Shortcut { sequence: "Shift+P"; enabled: window.playbackShortcuts; onActivated: playerState.previous() }
    Shortcut { sequence: "Left"; enabled: window.playbackShortcuts; onActivated: playerState.seek(playerState.position - 5) }
    Shortcut { sequence: "Right"; enabled: window.playbackShortcuts; onActivated: playerState.seek(playerState.position + 5) }
    Shortcut { sequence: "Shift+Left"; enabled: window.playbackShortcuts; onActivated: playerState.seek(playerState.position - 10) }
    Shortcut { sequence: "Shift+Right"; enabled: window.playbackShortcuts; onActivated: playerState.seek(playerState.position + 10) }
    Shortcut { sequences: ["+", "="]; enabled: window.playbackShortcuts; onActivated: appState.setVolume(appState.volume + 5) }
    Shortcut { sequence: "-"; enabled: window.playbackShortcuts; onActivated: appState.setVolume(appState.volume - 5) }
    Shortcut { sequence: "M"; enabled: window.playbackShortcuts; onActivated: appState.toggleMute() }
    Shortcut { sequence: "S"; enabled: window.playbackShortcuts; onActivated: appState.requestAction("shuffle") }
    Shortcut { sequence: "R"; enabled: window.playbackShortcuts; onActivated: appState.requestAction("repeat") }
    Shortcut { sequence: "F"; enabled: window.playbackShortcuts && playerState.hasTrack; onActivated: appState.requestAction("expandPlayer") }
    Shortcut { sequence: "Escape"; enabled: window.playbackShortcuts && appState.expanded; onActivated: appState.setExpanded(false) }
    Shortcut { sequence: "?"; enabled: window.playbackShortcuts; onActivated: shortcutHelp.open() }
    }
}
