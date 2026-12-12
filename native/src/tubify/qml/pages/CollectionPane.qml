import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../Theme.js" as Theme
import "../components"
import "../player"

Item {
    id: root
    // How far the floating player bar reaches up into the page; lists scroll their ends clear of it.
    property real bottomInset: 0
    objectName: "collectionPane"
    property bool playlist: catalogState.route === "playlist"
    // Do not incubate delegates for another route while the page is being replaced.
    readonly property bool current: catalogState.route === "album" || catalogState.route === "playlist"
    property var album: current ? catalogState.data : ({})
    // A Local Music album, artist or folder: played from files, with no YouTube Music actions.
    readonly property bool local: !!album.local
    // Rows from many albums show their artwork and album, as in a playlist.
    readonly property bool mixed: playlist || local && album.localKind !== "album"
    // Gutters follow the content-width breakpoint and centre the content past its maximum width.
    property real margin: Theme.pageMargin(width)
    property bool compact: width < 1000
    property bool descriptionExpanded: false
    // The first load shows skeleton shapes in place of the hero's placeholder text.
    readonly property bool loading: current && catalogState.busy && !album.title
    // Action and download results show above the songs; the toast leaves these alone.
    readonly property string notice: actionsState.message || downloadsState.message || ""
    readonly property var inlineMessages: notice ? [notice] : []
    property string durationLabel: {
        var minutes = Math.floor((album.duration || 0) / 60)
        var hours = Math.floor(minutes / 60)
        return (hours ? hours + " hr " : "") + (minutes % 60) + " min"
    }
    property AutoPager pager: AutoPager { view: songs; active: root.current; cursor: root.album.cursor }
    ListView {
        // Route views may be replaced immediately; avoid unfinished offscreen delegates.
        cacheBuffer: 0
        id: songs
        reuseItems: true
        WheelScroll { view: songs; onScrolled: catalogState.saveScroll(view.contentY) }
        objectName: "collectionSongs"
        anchors.fill: parent; clip: true; bottomMargin: Theme.space5 + root.bottomInset
        model: root.current ? catalogState.itemsModel : null
        ScrollBar.vertical: ScrollBar { bottomPadding: padding + root.bottomInset }
        header: Column {
            width: songs.width
            Item {
                id: hero
                objectName: "collectionHero"
                width: parent.width
                height: Math.max(root.compact ? 200 : 300, summary.implicitHeight + 40)
                ArtworkBackdrop { anchors.fill: parent; source: root.album.thumbnail || ""; mediaKey: catalogState.route + ":" + (catalogState.parameters.id || "") }
                Cover {
                    id: cover
                    x: root.margin; anchors.verticalCenter: parent.verticalCenter
                    width: root.compact ? 144 : 216; height: width; radius: Theme.radiusArt
                    source: root.album.thumbnail || ""; mediaKey: catalogState.route + ":" + (catalogState.parameters.id || ""); accent: themeState.selected
                }
                Column {
                    id: summary
                    x: cover.x + cover.width + 28; width: parent.width - x - root.margin
                    anchors.verticalCenter: parent.verticalCenter; spacing: Theme.space3
                    LoadingSkeleton { width: parent.width; mode: "header"; active: root.loading }
                    Text { visible: !root.loading; text: root.local ? ({artist: "ARTIST", folder: "FOLDER"}[root.album.localKind] || "ALBUM") + " · LOCAL MUSIC" : root.playlist ? root.album.privacy === "PRIVATE" ? "PRIVATE PLAYLIST" : "PLAYLIST" : "ALBUM"; color: themeState.accent; font.pixelSize: Theme.small; font.bold: true; font.letterSpacing: 1 }
                    Text { width: parent.width; visible: !root.loading; text: root.album.title || (root.playlist ? "Playlist" : "Album"); textFormat: Text.PlainText; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight; color: themeState.foreground; font.pixelSize: Theme.hero; font.weight: Theme.weightHeavy }
                    Text { id: description; objectName: "collectionDescription"; width: parent.width; visible: !!root.album.subtitle; text: root.album.subtitle || ""; textFormat: Text.PlainText; wrapMode: Text.Wrap; maximumLineCount: root.descriptionExpanded ? 1000 : 2; elide: Text.ElideRight; color: themeState.secondary; font.pixelSize: Theme.body }
                    Link { objectName: "descriptionToggle"; visible: description.truncated || root.descriptionExpanded; text: root.descriptionExpanded ? "Show less" : "Show more"; restColor: themeState.foreground; font.weight: Font.DemiBold; height: 28; verticalAlignment: Text.AlignVCenter; Accessible.role: Accessible.Button; onActivated: root.descriptionExpanded = !root.descriptionExpanded }
                    Text { width: parent.width; visible: root.playlist && !root.loading; text: root.album.author || "YouTube Music"; textFormat: Text.PlainText; color: themeState.foreground; elide: Text.ElideRight; font.pixelSize: Theme.body; font.bold: true }
                    Link { id: artist; width: Math.min(implicitWidth, parent.width); visible: !root.loading && !root.playlist && (!root.local || root.album.localKind === "album"); text: root.album.artists && root.album.artists.length ? root.album.artists[0].name : "Artist"; restColor: themeState.foreground; font.bold: true; height: 28; verticalAlignment: Text.AlignVCenter; linked: root.local || !!(root.album.artists && root.album.artists.length && root.album.artists[0].id); onActivated: root.local ? localState.openArtistNamed(text) : browseState.open({kind: "artist", id: root.album.artists[0].id, title: text}) }
                    Text { width: parent.width; visible: !root.loading; text: (root.album.year ? root.album.year + " · " : "") + (root.album.trackCount || (root.album.items || []).length) + " songs" + (root.album.duration ? " · " + root.durationLabel : ""); color: themeState.secondary; font.pixelSize: Theme.body; wrapMode: Text.Wrap }
                }
                // Reloading the songs already shown, for example after an edit to this playlist.
                RefreshBar { anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; height: 2; running: catalogState.refreshing }
            }
            Row {
                x: root.margin; spacing: Theme.space3; height: 80
                PlayButton { id: play; objectName: "collectionPlay"; anchors.verticalCenter: parent.verticalCenter; size: "hero"; label: root.playlist ? "playlist" : "album"; enabled: (root.album.items || []).length > 0; onClicked: browseState.playView() }
                IconButton { anchors.verticalCenter: parent.verticalCenter; iconName: "shuffle"; tip: root.playlist ? "Shuffle Playlist" : "Shuffle Album"; enabled: (root.album.items || []).length > 0; onClicked: browseState.shuffleView() }
                DownloadButton { anchors.verticalCenter: parent.verticalCenter; visible: !root.local; media: ({kind: root.playlist ? "playlist" : "album", id: catalogState.parameters.id || "", title: root.album.title || "", thumbnail: root.album.thumbnail || ""}) }
                IconButton { anchors.verticalCenter: parent.verticalCenter; visible: !root.local && (!root.playlist || !root.album.editable); iconName: "library"; tip: root.album.saved ? "Remove from Library" : "Add to Library"; iconColor: root.album.saved ? themeState.accent : themeState.secondary; enabled: !actionsState.busy && (accountState.connected || appState.fixtureMode) && (root.playlist || !!root.album.audioPlaylistId); onClicked: actionsState.set(root.playlist ? "playlist_library" : "album_library", root.playlist ? catalogState.parameters.id : root.album.audioPlaylistId, !root.album.saved, catalogState.parameters.id) }
                IconButton { anchors.verticalCenter: parent.verticalCenter; visible: root.playlist && !!root.album.editable; iconName: "edit"; tip: "Rename Playlist"; enabled: !actionsState.busy && (accountState.connected || appState.fixtureMode); onClicked: libraryState.edit("playlist_rename", {id: catalogState.parameters.id, title: root.album.title}) }
                IconButton { anchors.verticalCenter: parent.verticalCenter; objectName: "collectionOptions"; visible: !root.local; iconName: "more"; tip: root.playlist ? "Playlist Options" : "Album Options"; onClicked: appState.showMenu({kind: root.playlist ? "playlist" : "album", id: catalogState.parameters.id, title: root.album.title, owned: root.playlist && !!root.album.editable}, {collection: true}) }
            }
            Text { x: root.margin; width: parent.width - root.margin - root.margin; text: root.notice; visible: !!text; textFormat: Text.PlainText; wrapMode: Text.Wrap; color: themeState.secondary; font.pixelSize: Theme.body; bottomPadding: Theme.space3 }
            Item {
                width: parent.width; height: 40
                Rectangle { anchors.bottom: parent.bottom; x: root.margin; width: parent.width - root.margin - root.margin; height: 1; color: themeState.border }
                SortHeader { objectName: "sortDefault"; x: root.margin + 8; anchors.verticalCenter: parent.verticalCenter; label: "#"; sortKey: "number" }
                // The title column also shows each song's artist, and the album when the album column is hidden.
                Row {
                    id: titleHeaders
                    x: root.margin + (root.mixed ? 96 : 44); anchors.verticalCenter: parent.verticalCenter
                    SortHeader { objectName: "sortTitle"; anchors.verticalCenter: parent.verticalCenter; label: "TITLE"; sortKey: "title" }
                    Text { anchors.verticalCenter: parent.verticalCenter; text: "·"; rightPadding: Theme.space2; color: themeState.textSecondary; font.pixelSize: Theme.small }
                    SortHeader { objectName: "sortArtist"; anchors.verticalCenter: parent.verticalCenter; label: "ARTIST"; sortKey: "artist" }
                    Text { anchors.verticalCenter: parent.verticalCenter; visible: root.mixed && root.compact; text: "·"; rightPadding: Theme.space2; color: themeState.textSecondary; font.pixelSize: Theme.small }
                }
                SortHeader { objectName: "sortAlbum"; x: root.compact ? titleHeaders.x + titleHeaders.width : root.margin + (parent.width - root.margin - root.margin) * 0.56; anchors.verticalCenter: parent.verticalCenter; visible: root.mixed; label: "ALBUM"; sortKey: "album" }
                SortHeader { objectName: "sortDuration"; anchors.right: parent.right; anchors.rightMargin: root.margin + Theme.iconButtonLarge + Theme.space1; anchors.verticalCenter: parent.verticalCenter; label: "TIME"; sortKey: "duration" }
            }
        }
        delegate: Item {
            required property int index
            required property var modelData
            width: songs.width; height: 64
            SongRow {
                x: root.margin; width: parent.width - root.margin - root.margin; height: parent.height
                showArtwork: root.mixed; showDuration: true; tableLayout: true; showAlbum: root.mixed && !root.compact
                menuContext: ({playlistId: root.playlist ? catalogState.parameters.id : "", index: parent.index})
                media: parent.modelData; number: (parent.modelData.position !== undefined ? parent.modelData.position : parent.index) + 1; onActivated: browseState.playAt(parent.index)
            }
        }
        onContentYChanged: if (moving) catalogState.saveScroll(contentY)
        footer: Column {
            width: songs.width
            // Table rows: number column first, playlist covers at 44px, album rows without artwork.
            LoadingSkeleton { width: parent.width; view: songs; gutter: root.margin; mode: "rows"; coverInset: 44; coverSize: root.playlist ? 40 : 0; textInset: root.playlist ? 100 : 48; showDuration: true }
            PagingSpinner { width: parent.width }
            Text { width: parent.width; padding: Theme.space5; text: "Add songs from a song’s menu."; visible: root.playlist && !catalogState.busy && !catalogState.error && !(root.album.items || []).length; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter; color: themeState.secondary; font.pixelSize: Theme.title }
        }
    }
    RetryBanner { message: catalogState.error; busy: catalogState.busy; onRetry: catalogState.refresh() }
    property int revision: -1
    function restoreScroll() {
        if (catalogState.busy || revision === catalogState.revision) return
        revision = catalogState.revision
        Qt.callLater(function() { if (catalogState.hasScrollPosition) songs.contentY = catalogState.scrollPosition; else songs.contentY = songs.originY - songs.topMargin })
    }
    Component.onCompleted: restoreScroll()
    ThemedDialog {
        id: duplicates
        objectName: "playlistDuplicates"
        title: "Duplicate Songs"
        parent: Overlay.overlay
        width: Math.min(460, parent.width - 36)
        onClosed: matches.model = []
        contentItem: ColumnLayout {
            spacing: Theme.space3
            Label {
                Layout.fillWidth: true
                color: themeState.secondary
                wrapMode: Text.Wrap
                text: (matches.count ? "Row numbers follow the original playlist order." : "No duplicate songs found.")
                      + (root.album.cursor != null ? " Only loaded songs were checked. Scroll to load more, then check again." : "")
            }
            ListView {
                id: matches
                objectName: "playlistDuplicateList"
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(contentHeight, 280, Math.max(80, duplicates.parent.height - 240))
                clip: true
                spacing: Theme.space3
                ScrollBar.vertical: ScrollBar {}
                delegate: Column {
                    required property var modelData
                    width: ListView.view.width - Theme.space4
                    Text {
                        width: parent.width
                        text: modelData.title + (modelData.artist ? " · " + modelData.artist : "")
                        color: themeState.foreground
                        font.pixelSize: Theme.body
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                    }
                    Text {
                        width: parent.width
                        text: "Rows " + modelData.positions.join(", ")
                        color: themeState.secondary
                        wrapMode: Text.Wrap
                    }
                }
            }
        }
    }
    Connections {
        target: catalogState
        function onChanged() { root.restoreScroll() }
        function onDuplicatesFound(rows) { matches.model = rows; duplicates.open() }
    }
}
