import QtQuick
import "../Theme.js" as Theme
import "../ShelfLayout.js" as ShelfLayout

// Home's first block: two rows of compact tiles from Listen again, then songs played this session.
// Those session songs are taken when Home opens or its feed refreshes, so playing on never changes a tile.
// A tile plays its song, album or playlist (an artist opens instead); More or a right-click opens its menu.
Item {
    id: root
    objectName: "quickAccess"
    property var items: []
    property var recent: []
    property var shownRecent: []
    function takeRecent() { shownRecent = (recent || []).slice() }
    Component.onCompleted: takeRecent()
    onItemsChanged: takeRecent()
    readonly property int columns: ShelfLayout.quickColumns(width)
    readonly property real tileWidth: Theme.span(width, columns, Theme.space3)
    readonly property var entries: {
        var seen = {}, values = []
        var sources = (items || []).concat(shownRecent)
        for (var i = 0; i < sources.length && values.length < columns * 2; i++) {
            var media = sources[i]
            var key = (media.kind || "song") + ":" + (media.videoId || media.id || media.title || "")
            if (seen[key]) continue
            seen[key] = true
            values.push(media)
        }
        return values
    }
    readonly property int rows: Math.ceil(entries.length / columns)
    signal playRequested(var item)
    signal activated(var item)
    implicitHeight: rows > 0 ? rows * Theme.rowSong + (rows - 1) * Theme.space3 : 0
    Grid {
        columns: root.columns; columnSpacing: Theme.space3; rowSpacing: Theme.space3
        Repeater {
            model: root.entries
            delegate: Tile { required property var modelData; media: modelData; width: root.tileWidth; height: Theme.rowSong }
        }
    }

    component Tile: FocusScope {
        id: tile
        objectName: "quickTile-" + (media.videoId || media.id || "")
        required property var media
        readonly property bool song: (media.kind || "song") === "song"
        readonly property bool playable: song || media.kind === "album" || media.kind === "playlist"
        readonly property bool currentSong: song && playerState.hasTrack && (media.videoId || media.id) === (playerState.currentTrack.videoId || playerState.currentTrack.id)
        readonly property bool engaged: hover.hovered || activeFocus
        // Every tile names its kind, so a mix (a playlist), an artist, a song and an album tell apart at a glance.
        readonly property string kindLabel: ({song: "Song", video: "Video", album: "Album", playlist: "Playlist", artist: "Artist"})[media.kind || "song"] || ""
        readonly property string byline: media.kind === "artist" ? "" : media.artist || (media.artists && media.artists.length ? media.artists[0].name : "") || media.owner || ""
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: (playable ? "Play " : "Open ") + (media.title || "Music")
        Accessible.description: kindLabel
        Accessible.onPressAction: activate()
        Keys.onReturnPressed: activate()
        Keys.onSpacePressed: activate()
        Keys.onPressed: event => { if (event.key === Qt.Key_Menu || event.key === Qt.Key_F10 && event.modifiers & Qt.ShiftModifier) { appState.showMenu(tile.media, {}); event.accepted = true } }
        function activate() {
            if (tile.currentSong) playerState.togglePlayback()
            else if (tile.playable) root.playRequested(tile.media)
            else root.activated(tile.media)
        }
        HoverHandler { id: hover }
        // Prepare what Play starts shortly before a likely click: a song as song rows do, an album or playlist as cards do.
        readonly property bool warmWanted: engaged && (song ? !!media.videoId : playable && !!media.id)
        onWarmWantedChanged: warmWanted ? warmTimer.restart() : warmTimer.stop()
        Timer {
            id: warmTimer
            interval: 200
            onTriggered: {
                if (!tile.warmWanted || tile.currentSong) return
                if (!tile.song) browseState.warm(tile.media)
                else if (typeof playerState.warm === "function") playerState.warm(tile.media)
            }
        }
        Rectangle { anchors.fill: parent; radius: Theme.radiusControl; color: themeState.surface }
        RowHighlight { anchors.fill: parent; hovered: hover.hovered; focused: tile.activeFocus }
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            cursorShape: Qt.PointingHandCursor
            onClicked: mouse => { if (mouse.button === Qt.RightButton) appState.showMenu(tile.media, {}); else tile.activate() }
        }
        Cover {
            id: art
            x: Theme.space1; anchors.verticalCenter: parent.verticalCenter
            width: parent.height - 2 * Theme.space1; height: width
            radius: tile.media.kind === "artist" ? width / 2 : Theme.radiusArtSmall
            placeholder: tile.media.kind === "artist" ? "profile" : "music"
            source: tile.media.thumbnail || ""
            mediaKey: tile.song ? tile.media.videoId || tile.media.id || "" : (tile.media.kind || "") + ":" + (tile.media.id || "")
            accent: tile.media.accent || themeState.selected
        }
        Column {
            anchors.left: art.right; anchors.leftMargin: Theme.space3
            anchors.right: more.left; anchors.rightMargin: Theme.space2
            anchors.verticalCenter: parent.verticalCenter
            Text {
                width: parent.width; text: tile.media.title || ""; textFormat: Text.PlainText; elide: Text.ElideRight
                color: tile.currentSong ? themeState.accent : themeState.foreground
                font.pixelSize: Theme.bodyStrong; font.weight: Font.DemiBold
            }
            Text {
                width: parent.width; textFormat: Text.PlainText; elide: Text.ElideRight
                text: [tile.kindLabel, tile.byline].filter(part => part.length > 0).join(" • ")
                visible: text.length > 0
                color: themeState.textSecondary; font.pixelSize: Theme.small
            }
        }
        IconButton {
            id: more
            objectName: "quickTileMore"
            anchors.right: parent.right; anchors.rightMargin: Theme.space2; anchors.verticalCenter: parent.verticalCenter
            size: "sm"; iconName: "more"
            tip: "More options for " + (tile.media.title || "music")
            opacity: tile.engaged || activeFocus ? 1 : 0
            onClicked: appState.showMenu(tile.media, {})
        }
    }
}
