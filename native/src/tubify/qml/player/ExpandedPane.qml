import QtQuick
import QtQuick.Controls
import Tubify.Video
import "../components"
import "../Theme.js" as Theme

Item {
    id: root
    objectName: "expandedPlayer"
    // Space taken by the side panel floating on the right. The background still runs underneath it.
    property real rightInset: 0
    // Where that space is right now while the panel slides. Only the stage's position follows it:
    // sizing from it would reload the artwork on every frame.
    property real slidingInset: rightInset
    // How far the tint runs past the pane's bottom, so it fills the space around and behind the player bar.
    property real bottomInset: 0
    readonly property real stageWidth: width - rightInset
    readonly property var track: playerState.currentTrack
    readonly property var artists: track.artists && track.artists.length ? track.artists : track.artist ? [{name: track.artist}] : []
    readonly property var album: typeof track.album === "object" && track.album ? track.album : ({})
    readonly property string albumName: typeof track.album === "string" ? track.album : album.name || track.albumName || track.albumTitle || ""
    readonly property string albumId: album.id || album.browseId || ""
    readonly property real coverSize: Math.max(80, Math.min(stageWidth - 48, height - metadata.height - 64 - (modeSwitch.visible ? modeSwitch.height + Theme.space5 : 0), 720))
    // Music videos play here once they have a picture; leaving the expanded player returns to audio only.
    readonly property bool videoShown: playerState.showingVideo
    readonly property real videoWidth: Math.max(160, Math.min(stageWidth - 48, (height - metadata.height - 116) * 16 / 9, 1280))
    Component.onCompleted: playerState.setVideoSurface(visible)
    Component.onDestruction: playerState.setVideoSurface(false)
    onVisibleChanged: playerState.setVideoSurface(visible)
    // The stage takes focus, not its title: a focused link draws as hovered. Tab reaches the title next.
    function focusStage() { root.forceActiveFocus() }

    Rectangle {
        objectName: "immersiveBackground"
        anchors.fill: parent
        anchors.bottomMargin: -root.bottomInset
        color: themeState.artTint
        Behavior on color { enabled: !appState.reducedMotion; ColorAnimation { duration: Theme.motionSlow } }
    }
    Column {
        x: (root.width - root.slidingInset - width) / 2
        anchors.verticalCenter: parent.verticalCenter
        width: Math.min(root.stageWidth - 48, 760)
        spacing: Theme.space5
        SegmentedToggle {
            id: modeSwitch
            objectName: "videoModeSwitch"
            anchors.horizontalCenter: parent.horizontalCenter
            visible: playerState.videoAvailable
            Accessible.name: "Play song or video"
            options: [{value: "song", label: "Song", description: "Play the song"}, {value: "video", label: "Video", description: "Play the music video"}]
            current: playerState.videoPreferred ? "video" : "song"
            onChosen: value => playerState.setVideoPreferred(value === "video")
        }
        Item {
            objectName: "videoStage"
            anchors.horizontalCenter: parent.horizontalCenter
            visible: root.videoShown
            width: root.videoWidth; height: width * 9 / 16
            Rectangle { anchors.fill: parent; radius: Theme.radiusArt; color: "black" }
            VideoSurface {
                objectName: "videoSurface"
                anchors.fill: parent
                frames: root.videoShown ? playerState.videoFrames : null
                Accessible.role: Accessible.Graphic
                Accessible.name: "Video for " + (root.track.title || "current song")
            }
        }
        Cover {
            objectName: "immersiveArtwork"
            // Video thumbnails are wide, often with black bars above and below; they fill the
            // video stage's 16:9 frame instead of being cropped to a square.
            readonly property bool wide: artworkAspect > 1.2
            anchors.horizontalCenter: parent.horizontalCenter
            visible: !root.videoShown
            width: wide ? root.videoWidth : root.coverSize; height: wide ? width * 9 / 16 : width; radius: Theme.radiusArt
            // A wide thumbnail fills the 16:9 frame; cropping only trims a 4:3 thumbnail's black bars.
            fillMode: wide ? Image.PreserveAspectCrop : Image.PreserveAspectFit
            largeArtwork: true
            media: root.track
            source: root.track.largeThumbnail || root.track.thumbnail || ""
            mediaKey: root.track.videoId || root.track.id || ""
            Accessible.role: Accessible.Graphic
            Accessible.name: "Artwork for " + (root.track.title || "current song")
            // A right-click opens the playing song's menu, as it does on the player bar.
            MouseArea {
                objectName: "immersiveArtworkMenuArea"
                anchors.fill: parent
                enabled: playerState.hasTrack
                acceptedButtons: Qt.RightButton
                onClicked: appState.showMenu(playerState.currentTrack, {nowPlaying: true})
            }
            Rectangle {
                objectName: "videoLoading"
                anchors.centerIn: parent
                width: Theme.playButtonHero; height: width; radius: width / 2
                color: themeState.surfaceRaised
                visible: playerState.videoLoading
                Accessible.role: Accessible.Indicator
                Accessible.name: "Loading video"
                BusyIndicator {
                    anchors.centerIn: parent
                    width: Theme.iconButtonLarge; height: width
                    running: parent.visible
                    // The Basic style draws the dots in palette.dark, which vanishes on dark themes.
                    palette.dark: themeState.foreground
                }
            }
        }
        Column {
            id: metadata
            width: parent.width
            spacing: Theme.space1
            Link {
                id: title
                objectName: "immersiveTrackTitle"
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.min(implicitWidth, parent.width)
                horizontalAlignment: Text.AlignHCenter
                text: root.track.title || "Nothing Playing"
                restColor: themeState.foreground
                font.pixelSize: root.stageWidth < 600 ? Theme.section : Theme.page; font.bold: true
                wrapMode: Text.Wrap
                maximumLineCount: 2
                Accessible.role: Accessible.Button
                Accessible.name: (root.track.title || "Current song") + " options"
                linked: playerState.hasTrack
                onActivated: appState.showMenu(root.track, {nowPlaying: true})
            }
            Item {
                id: artistLine
                width: parent.width
                height: 36
                clip: true
                Row {
                    id: artistRow
                    x: Math.max(0, (artistLine.width - width) / 2)
                    height: parent.height
                    Repeater {
                        model: root.artists
                        Row {
                            required property var modelData
                            required property int index
                            height: artistRow.height
                            Link {
                                objectName: "immersiveArtist-" + index
                                height: parent.height
                                verticalAlignment: Text.AlignVCenter
                                text: modelData.name || ""
                                restColor: themeState.foreground
                                font.pixelSize: Theme.title
                                onActivated: browseState.openArtist(modelData)
                            }
                            Text { visible: index < root.artists.length - 1; height: parent.height; text: "•"; color: themeState.textTertiaryOnTint; font.pixelSize: Theme.title; verticalAlignment: Text.AlignVCenter }
                        }
                    }
                }
            }
            Link {
                objectName: "immersiveAlbum"
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.min(implicitWidth, parent.width)
                height: 36
                verticalAlignment: Text.AlignVCenter
                visible: !!root.albumName
                linked: !!root.albumId
                restColor: themeState.foreground
                text: root.albumName
                onActivated: browseState.open({kind: "album", id: root.albumId, title: root.albumName})
            }
        }
    }
}
