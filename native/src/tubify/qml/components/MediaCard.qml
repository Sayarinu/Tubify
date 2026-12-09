import QtQuick
import "../Theme.js" as Theme

// Artwork is the card: no frame, with the title and subtitle set underneath and the
// play, menu and download controls floating on the artwork.
FocusScope {
    id: root
    required property var media
    property var menuContext: ({})
    readonly property bool song: !media.kind || media.kind === "song"
    readonly property bool currentSong: song && playerState.hasTrack && (media.videoId || media.id) === (playerState.currentTrack.videoId || playerState.currentTrack.id)
    readonly property bool album: media.kind === "album"
    readonly property bool artist: media.kind === "artist"
    readonly property bool currentAlbum: !!(album && playerState.hasTrack && ((media.id && playerState.currentTrack.album && media.id === playerState.currentTrack.album.id) || (media.title && playerState.currentTrack.album && media.title === playerState.currentTrack.album.name)))
    readonly property bool playableCollection: album || media.kind === "playlist"
    readonly property bool playable: song || playableCollection
    readonly property bool nowPlaying: (currentSong || currentAlbum) && playerState.playing
    readonly property var primaryArtist: media.artists && media.artists.length ? media.artists[0] : ({})
    // Only albums and artists name their kind; songs and playlists read clearly from the artist or owner alone.
    readonly property string kindLabel: artist ? "Artist" : album ? (media.label || "Album") : media.kind === "folder" ? "Folder" : ""
    // Clicks never move focus onto a card, so focus here always comes from the keyboard: only it shows the ring and holds the controls up.
    readonly property bool keyboardFocus: activeFocus
    readonly property bool engaged: cardHover.hovered || keyboardFocus
    signal playRequested(var item)
    signal activated(var item)
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: media.title || "Music"
    Accessible.description: kindLabel
    Accessible.onPressAction: activateCard()
    Keys.onReturnPressed: activateCard()
    function activateArtwork() {
        if (root.playableCollection) {
            if (root.currentAlbum) playerState.togglePlayback()
            else root.playRequested(root.media)
        } else if (root.song) {
            if (root.currentSong) playerState.togglePlayback()
            else root.playRequested(root.media)
        } else root.activated(root.media)
    }
    function activateCard() {
        if (root.artist || root.playableCollection) root.activated(root.media)
        else if (root.song) root.activateArtwork()
    }
    Keys.onPressed: event => { if (event.key === Qt.Key_Menu || event.key === Qt.Key_F10 && event.modifiers & Qt.ShiftModifier) { appState.showMenu(root.media, root.menuContext); event.accepted = true } }
    implicitWidth: Theme.cardWidths.wide
    implicitHeight: Theme.cardHeightFor(width)
    HoverHandler { id: cardHover }
    // Prepare what Play starts once the pointer or keyboard focus rests here.
    Timer { interval: 200; running: root.engaged && root.playable && !root.currentSong && !root.currentAlbum; onTriggered: browseState.warm(root.media) }
    // The whole card, artwork and title included, opens an album, playlist or artist; only the play button plays it.
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: Qt.PointingHandCursor
        onClicked: mouse => { if (mouse.button === Qt.RightButton) appState.showMenu(root.media, root.menuContext); else root.activateCard() }
    }
    // Keyboard focus rings the artwork rather than a frame around the whole card.
    Rectangle {
        x: cover.x + cover.artX - Theme.space1; y: cover.y + cover.artY - Theme.space1
        width: cover.artWidth + 2 * Theme.space1; height: cover.artHeight + 2 * Theme.space1
        radius: cover.radius + Theme.space1
        color: "transparent"; border.width: 2; border.color: themeState.accent
        visible: root.keyboardFocus
    }
    Cover {
        id: cover
        width: root.width
        height: width
        radius: root.artist ? width / 2 : Theme.radiusArt
        // Wide artwork sits on the title, so titles along a shelf stay in one line, and narrow artwork
        // starts where the title does.
        verticalAlignment: Qt.AlignBottom
        horizontalAlignment: Qt.AlignLeft
        placeholder: root.artist ? "profile" : "music"
        source: root.media.thumbnail || ""
        mediaKey: root.album || root.media.kind === "playlist" ? root.media.kind + ":" + root.media.id : root.media.videoId || root.media.id || ""
        accent: root.media.accent || themeState.selected
        // Play sits in the corner on hover, and stays there as a pause button while this item plays.
        PlayButton {
            objectName: "cardPlay"
            anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: Theme.space2
            size: "card"
            label: root.media.title || ""
            playing: root.nowPlaying
            visible: root.playable
            // Reachable with Tab only: a click never moves focus onto the card.
            focusPolicy: Qt.TabFocus
            opacity: root.engaged || root.nowPlaying ? 1 : 0
            scale: root.engaged || root.nowPlaying ? 1 : 0.85
            Behavior on opacity { enabled: !appState.reducedMotion; NumberAnimation { duration: Theme.motionFast } }
            Behavior on scale { enabled: !appState.reducedMotion; NumberAnimation { duration: Theme.motionMedium; easing.type: Easing.OutBack } }
            onClicked: root.activateArtwork()
        }
        IconButton {
            anchors.right: parent.right; anchors.top: parent.top; anchors.margins: root.artist ? parent.width * 0.1 : Theme.space2
            size: "md"; onArtwork: true
            iconName: "more"; iconColor: "white"
            tip: "More options for " + (root.media.title || "music")
            visible: root.engaged
            onClicked: appState.showMenu(root.media, root.menuContext)
        }
        // Download status is a badge on the artwork: always shown once saved or saving, otherwise on hover.
        DownloadButton {
            id: downloadButton
            anchors.left: parent.left; anchors.top: parent.top; anchors.margins: Theme.space2
            size: "md"; onArtwork: true
            visible: !root.artist && !root.media.local && (root.engaged || downloadButton.activeFocus || ["complete", "ready", "downloading", "queued", "damaged"].indexOf(downloadButton.status) >= 0)
            iconColor: status === "complete" || status === "ready" ? themeState.accent : status === "damaged" ? themeState.error : "white"
            media: ({kind: root.song ? "song" : root.media.kind, id: root.media.videoId || root.media.id || "", videoId: root.media.videoId || "", title: root.media.title || "", thumbnail: root.media.thumbnail || ""})
        }
    }
    // The title is part of the card's one click target, not a link of its own.
    Text {
        id: title
        anchors.top: cover.bottom; anchors.topMargin: Theme.space2
        width: parent.width
        horizontalAlignment: root.artist ? Text.AlignHCenter : Text.AlignLeft
        text: root.media.title || ""
        textFormat: Text.PlainText
        elide: Text.ElideRight
        color: themeState.foreground
        font.pixelSize: Theme.body
        font.weight: Font.DemiBold
        maximumLineCount: 1
    }
    Row {
        id: subtitle
        anchors.top: title.bottom; anchors.topMargin: Theme.space1
        x: root.artist ? Math.max(0, (parent.width - implicitWidth) / 2) : 0
        Text {
            id: kind
            text: root.kindLabel + (root.kindLabel && artistName.visible ? " • " : "")
            visible: text.length > 0
            color: themeState.secondary; font.pixelSize: Theme.body
        }
        Link {
            id: artistName
            objectName: "cardArtist"
            text: root.artist ? "" : root.media.artist || root.primaryArtist.name || ""; elide: Text.ElideRight; font.pixelSize: Theme.body; visible: text.length > 0
            width: Math.min(implicitWidth, Math.max(0, root.width - (kind.visible ? kind.implicitWidth : 0)))
            linked: !!root.primaryArtist.id
            onActivated: browseState.open({kind: "artist", id: root.primaryArtist.id, title: root.primaryArtist.name})
        }
    }
}
