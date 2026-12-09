import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme
import "../components"

// The now-playing panel's content: artwork, song and a preview of the first artist.
Column {
    id: root
    objectName: "queueNowPlayingDetails"
    readonly property var track: playerState.currentTrack
    readonly property var artists: track.artists && track.artists.length ? track.artists : []
    spacing: Theme.space3
    // Wide artwork shortens its slot to its own shape, up to 16:9. The slot eases to the new height
    // while the cover takes it at once, so the cover never decodes again at each step.
    Item {
        width: parent.width
        height: Math.round(width / Math.min(Math.max(nowPlayingArtwork.artworkAspect, 1), 16 / 9))
        clip: true
        Behavior on height { enabled: !appState.reducedMotion; NumberAnimation { duration: Theme.motionMedium; easing.type: Easing.OutCubic } }
        Cover {
            id: nowPlayingArtwork
            objectName: "queueNowPlayingArtwork"
            width: parent.width; height: Math.round(width / Math.min(Math.max(artworkAspect, 1), 16 / 9)); radius: Theme.radiusArt
            largeArtwork: true
            media: root.track
            source: root.track.largeThumbnail || root.track.thumbnail || ""
            mediaKey: root.track.videoId || root.track.id || ""
            Accessible.role: Accessible.Graphic
            Accessible.name: "Artwork for " + (root.track.title || "current song")
            // The player bar's More button is the visible entry; right-click is a shortcut to the same menu.
            MouseArea { anchors.fill: parent; acceptedButtons: Qt.RightButton; onClicked: appState.showMenu(root.track, {nowPlaying: true}) }
        }
    }
    Column {
        width: parent.width
        spacing: Theme.space1
        Text {
            objectName: "queueNowPlayingTitle"
            width: parent.width; text: root.track.title || ""
            textFormat: Text.PlainText; elide: Text.ElideRight
            color: themeState.foreground; font.pixelSize: Theme.title; font.weight: Theme.weightStrong
        }
        Text {
            width: parent.width
            text: root.artists.map(artist => artist.name).join(" • ") || root.track.artist || ""
            textFormat: Text.PlainText; elide: Text.ElideRight
            color: themeState.textSecondary; font.pixelSize: Theme.body
        }
    }
    Text {
        objectName: "nowPlayingLocalFormat"
        readonly property bool localSong: String(root.track.videoId || "").indexOf("local:") === 0
        visible: localSong
        width: parent.width
        // For example "Local file · FLAC · 44.1 kHz".
        text: ["Local file", root.track.codec || "", root.track.sampleRate ? (root.track.sampleRate / 1000).toFixed(1).replace(/\.0$/, "") + " kHz" : ""].filter(Boolean).join(" · ")
        textFormat: Text.PlainText; elide: Text.ElideRight
        color: themeState.textSecondary; font.pixelSize: Theme.small
    }
    Rectangle {
        id: artistCard
        objectName: "queueArtistPreview"
        readonly property bool hasPreview: typeof artistPreview !== "undefined" && artistPreview.name.length > 0
        readonly property bool hasImage: hasPreview && artistPreview.image.length > 0
        readonly property bool loading: hasPreview && artistPreview.loading
        function openArtist() {
            var artist = root.artists.length ? root.artists[0] : ({name: artistPreview.name})
            browseState.openArtist({id: artist.id || artist.browseId || artist.channelId, browseId: artist.browseId, channelId: artist.channelId, name: artist.name})
        }
        visible: hasPreview
        width: parent.width
        height: visible ? artistColumn.implicitHeight + 2 * Theme.space4 : 0
        radius: Theme.radiusSurface
        color: "transparent"
        border.color: themeState.borderSubtle
        activeFocusOnTab: visible
        Accessible.role: Accessible.Button
        Accessible.name: hasPreview ? "Open artist " + artistPreview.name : ""
        Accessible.onPressAction: openArtist()
        Keys.onReturnPressed: openArtist()
        Keys.onSpacePressed: openArtist()
        RowHighlight {
            anchors.fill: parent
            radius: parent.radius
            hovered: artistHover.hovered
            focused: artistCard.activeFocus
        }
        HoverHandler { id: artistHover }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: artistCard.openArtist() }
        Column {
            id: artistColumn
            x: Theme.space4; y: Theme.space4
            width: parent.width - 2 * x
            spacing: Theme.space1
            Cover {
                objectName: "queueArtistImage"
                visible: artistCard.hasImage
                width: parent.width; height: visible ? width * 9 / 16 : 0
                radius: Theme.radiusArt
                placeholder: "profile"
                source: artistCard.hasImage ? artistPreview.image : ""
            }
            Rectangle {
                id: imageSkeleton
                objectName: "queueArtistImageSkeleton"
                visible: artistCard.loading && !artistCard.hasImage
                width: parent.width; height: visible ? width * 9 / 16 : 0
                radius: Theme.radiusArt
                color: themeState.selectedOverlay
            }
            Item { width: 1; height: artistCard.hasImage || artistCard.loading ? Theme.space2 : 0 }
            Text { text: "About the artist"; color: themeState.textSecondary; font.pixelSize: Theme.small; font.weight: Theme.weightStrong }
            Text {
                objectName: "queueArtistName"
                width: parent.width; text: artistCard.hasPreview ? artistPreview.name : ""
                textFormat: Text.PlainText; elide: Text.ElideRight
                color: themeState.foreground; font.pixelSize: Theme.title; font.weight: Theme.weightStrong
            }
            Text {
                width: parent.width; visible: text.length > 0
                text: artistCard.hasPreview && artistPreview.audience ? artistPreview.audience + " monthly audience" : ""
                textFormat: Text.PlainText; elide: Text.ElideRight
                color: themeState.textSecondary; font.pixelSize: Theme.small
            }
            Text {
                width: parent.width; visible: text.length > 0
                text: artistCard.hasPreview ? artistPreview.description : ""
                textFormat: Text.PlainText; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight
                color: themeState.textSecondary; font.pixelSize: Theme.small
            }
            Column {
                id: lineSkeleton
                objectName: "queueArtistSkeleton"
                visible: artistCard.loading
                width: parent.width
                topPadding: Theme.space1
                spacing: Theme.space2
                Accessible.role: Accessible.Indicator
                Accessible.name: "Loading artist"
                Repeater {
                    model: [0.4, 0.9, 0.7]
                    Rectangle {
                        required property real modelData
                        width: parent.width * modelData
                        height: Theme.small
                        radius: height / 2
                        color: themeState.selectedOverlay
                    }
                }
            }
        }
        SequentialAnimation {
            running: artistCard.loading && !appState.reducedMotion
            loops: Animation.Infinite
            alwaysRunToEnd: false
            onStopped: { imageSkeleton.opacity = 1; lineSkeleton.opacity = 1 }
            NumberAnimation { targets: [imageSkeleton, lineSkeleton]; property: "opacity"; from: 1; to: 0.5; duration: 750; easing.type: Easing.InOutSine }
            NumberAnimation { targets: [imageSkeleton, lineSkeleton]; property: "opacity"; from: 0.5; to: 1; duration: 750; easing.type: Easing.InOutSine }
        }
    }
}
