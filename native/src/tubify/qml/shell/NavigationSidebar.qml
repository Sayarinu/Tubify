import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme
import "../components"

// Navigation rail: the main pages, New Playlist and the account's playlists, with a resize handle.
// The window places it beside the content or, when space is short, inside the navigation drawer.
Rectangle {
    id: sidebar
    objectName: "navigationRail"
    // Show labels beside the icons; off, the rail shows icons with tooltips.
    property bool wide: true
    // Emitted after a page or playlist is chosen, so the drawer can close.
    signal navigated()
    focus: true
    property bool collapsed: false
    // How far the floating player bar reaches up into the sidebar; the playlists scroll clear of it.
    property real bottomInset: 0
    visible: !collapsed
    // A step dimmer than the page, so the content leads.
    color: themeState.surfaceSunken
    Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: themeState.borderSubtle }
    Item {
        id: sidebarResizeHandle
        objectName: "sidebarResizeHandle"
        z: 10
        // The icon rail has a fixed width.
        visible: sidebar.wide
        x: sidebar.width - width
        width: 12
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        HoverHandler { id: sidebarResizeHover; cursorShape: Qt.SizeHorCursor }
        Rectangle {
            objectName: "sidebarResizeLine"
            // Drawn over the sidebar's 1 px border (its right edge), not the middle of the grab area.
            anchors.right: parent.right
            width: 2
            height: parent.height
            color: themeState.accent
            opacity: sidebarResizeHover.hovered || sidebarResizeMouse.pressed ? 0.9 : 0
        }
        MouseArea {
            id: sidebarResizeMouse
            anchors.fill: parent
            cursorShape: Qt.SizeHorCursor
            preventStealing: true
            property real startWidth: 240
            property real startX: 0
            onPressed: function(mouse) {
                startWidth = sidebar.width
                startX = sidebarResizeMouse.mapToItem(null, mouse.x, mouse.y).x
            }
            onPositionChanged: function(mouse) {
                if (pressed) {
                    var sceneX = sidebarResizeMouse.mapToItem(null, mouse.x, mouse.y).x
                    appState.setSidebarWidth(startWidth + (sceneX - startX) / appState.uiScaleFactor)
                }
            }
            onReleased: appState.saveSidebarWidths()
        }
    }
    Column {
        id: navigation
        x: 8; y: 8; width: sidebar.width - 16
        Repeater {
            model: [{label:"Home",icon:"home"}, {label:"Library",icon:"library"}, {label:"Downloads",icon:"download"}, {label:"Local Music",icon:"hardDrive"}]
            delegate: Button {
                id: nav
                required property var modelData
                objectName: "navigationButton-" + modelData.label
                readonly property bool selected: appState.page === text
                hoverEnabled: true
                width: navigation.width
                height: Theme.rowCompact
                padding: 0
                leftInset: 0; rightInset: 0; topInset: 0; bottomInset: 0
                text: modelData.label
                onClicked: { browseState.selectTab(text); sidebar.navigated() }
                // Hover, selection and the focus ring share these bounds, like the playlist rows below.
                background: RowHighlight {
                    objectName: "navigationBackground-" + nav.text
                    anchors.fill: parent
                    hovered: nav.hovered
                    selected: nav.selected
                    focused: nav.visualFocus
                    Rectangle { objectName: "navigationMarker-" + nav.text; x: 4; anchors.verticalCenter: parent.verticalCenter; width: 3; height: 24; radius: width / 2; color: themeState.accent; visible: nav.selected }
                }
                readonly property int failed: modelData.label === "Downloads" ? downloadsState.retryableCount : 0
                // The count sits after the name when both fit, and as a dot on the icon otherwise.
                readonly property bool badgeBeside: sidebar.wide && width >= Theme.space4 + Theme.iconLarge + Theme.space5 + navLabel.implicitWidth + navBadge.width + 28
                Accessible.name: failed > 0 ? text + ", " + failed + " failed" : text
                contentItem: Row {
                    leftPadding: Theme.space4; spacing: Theme.space5
                    Symbol {
                        anchors.verticalCenter: parent.verticalCenter; name: nav.modelData.icon; color: nav.selected ? themeState.accent : themeState.textSecondary
                        // A narrow sidebar has no room beside the name, so a dot on the icon stands in for the count.
                        Rectangle { objectName: "navigationFailedDot-" + nav.text; visible: !nav.badgeBeside && nav.failed > 0; width: 9; height: 9; radius: width / 2; x: parent.width - 5; y: -2; color: themeState.accent; border.width: 1.5; border.color: themeState.surfaceSunken }
                    }
                    Text { id: navLabel; anchors.verticalCenter: parent.verticalCenter; visible: sidebar.wide; text: nav.text; color: nav.selected || nav.hovered ? themeState.foreground : themeState.textSecondary; font.pixelSize: Theme.body; font.weight: nav.selected ? Theme.weightStrong : Theme.weightRegular }
                }
                // How many downloads failed, at the end of the Downloads entry.
                CountBadge { id: navBadge; objectName: "navigationBadge-" + nav.text; anchors.right: parent.right; anchors.rightMargin: Theme.space3; anchors.verticalCenter: parent.verticalCenter; visible: nav.badgeBeside && count > 0; count: nav.failed }
                ToolTip.text: Accessible.name
                ToolTip.visible: !sidebar.wide && hovered
            }
        }
    }
    Rectangle { objectName: "navigationDivider"; x: 8; y: navigation.y + navigation.height + 12; width: sidebar.width - 16; height: 1; color: themeState.borderSubtle }
    AppButton {
        id: newPlaylist
        objectName: "newPlaylistButton"
        x: 8; y: navigation.y + navigation.height + 24
        width: sidebar.width - 16
        variant: "tertiary"
        size: "lg"
        iconName: "plus"
        // A narrow sidebar shows only the icon, with the name as its tooltip.
        text: sidebar.wide ? "New Playlist" : ""
        Accessible.name: "New Playlist"
        ToolTip.text: "New Playlist"
        ToolTip.visible: hovered && !sidebar.wide
        onClicked: appState.requestAction("newPlaylist")
    }
    ListView {
        id: sidebarPlaylists
        objectName: "sidebarPlaylists"
        WheelScroll { view: sidebarPlaylists }
        anchors.top: newPlaylist.bottom
        anchors.topMargin: Theme.space3
        anchors.bottom: parent.bottom
        bottomMargin: sidebar.bottomInset
        // Inset like the navigation items so hover highlights never cover the sidebar border.
        x: 8; width: parent.width - 16
        clip: true
        model: appState.playlists
        delegate: ItemDelegate {
            required property var modelData
            width: ListView.view.width
            height: 56
            padding: 0
            Accessible.name: modelData.title
            ToolTip.text: modelData.title
            ToolTip.visible: hovered && !sidebar.wide
            contentItem: Item {
                Cover {
                    x: 8; anchors.verticalCenter: parent.verticalCenter; width: 40; height: 40; radius: Theme.radiusArtSmall; source: modelData.thumbnail || ""; mediaKey: "playlist:" + modelData.id; accent: themeState.selected
                    // The artwork plays the playlist; the rest of the row opens it.
                    Rectangle {
                        anchors.fill: parent; radius: parent.radius
                        color: Qt.rgba(0, 0, 0, 0.45)
                        visible: artworkPlay.containsMouse
                        Symbol { anchors.centerIn: parent; width: 18; height: 18; name: "play"; color: "white" }
                    }
                    MouseArea {
                        id: artworkPlay
                        objectName: "sidebarPlaylistPlay"
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: browseState.play({kind: modelData.kind === "album" ? "album" : "playlist", id: modelData.id, title: modelData.title})
                    }
                }
                Column {
                    x: 60; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 72; spacing: Theme.space1
                    visible: sidebar.wide
                    Text { width: parent.width; text: modelData.title; textFormat: Text.PlainText; color: themeState.foreground; font.pixelSize: Theme.body; elide: Text.ElideRight }
                    Text { width: parent.width; text: modelData.owner || ""; textFormat: Text.PlainText; color: themeState.textSecondary; font.pixelSize: Theme.small; elide: Text.ElideRight }
                }
            }
            background: RowHighlight { hovered: parent.hovered; focused: parent.visualFocus }
            onClicked: { appState.requestAction("playlist:" + modelData.id); sidebar.navigated() }
        }
    }
}
