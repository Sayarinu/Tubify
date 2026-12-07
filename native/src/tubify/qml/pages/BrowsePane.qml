import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme
import "../ShelfLayout.js" as ShelfLayout
import "../components"

Item {
    id: root
    // How far the floating player bar reaches up into the page; lists scroll their ends clear of it.
    property real bottomInset: 0
    objectName: "browsePane"
    // Gutters follow the content-width breakpoint and centre the content past its maximum width.
    readonly property var margins: Theme.pageMargins(width, appState.panel !== "")
    property real gutter: margins.left
    readonly property real rightGutter: margins.right
    // Do not incubate delegates for another route while the page is being replaced.
    readonly property bool current: ["album", "playlist", "artist", "search", "downloads", "history"].indexOf(catalogState.route) < 0 && catalogState.route.indexOf("library_") !== 0
    property var result: current ? catalogState.data : ({})
    property bool landing: catalogState.route === "home"
    // Breakpoints use the page width, so shelves get their minimum card width from it.
    readonly property real cardWidth: Theme.cardWidthFor(width)
    // Home's chips: All, then the provider's moods and genres once Explore has sent them.
    readonly property var homeChips: [{title: "All"}].concat(((root.result.explore || {}).moods || []).length ? root.result.explore.moods
        : ["Energize", "Feel good", "Workout", "Relax", "Party", "Commute", "Romance", "Focus", "Sad"].map(title => ({title: title})))
    property bool songs: (root.result.items || []).length > 0 && (root.result.items || []).every(item => (item.kind || "song") === "song")
    // While a page loads, the view its route will fill stays visible so its header shows above the skeleton.
    readonly property bool loading: catalogState.busy && !(root.result.items || []).length && !sections.count
    readonly property string loadingLayout: ["home", "charts"].indexOf(catalogState.route) >= 0 ? "shelves" : catalogState.route === "radio" ? "rows" : "grid"
    readonly property var moodItems: {
        var values = []
        var groups = root.result.groups || {}
        for (var group in groups) {
            for (var i = 0; i < groups[group].length; i++) values.push(groups[group][i])
        }
        return values
    }
    property int revision: -1
    function restoreScroll() {
        if (catalogState.busy || revision === catalogState.revision) return
        revision = catalogState.revision
        Qt.callLater(function() {
            var view = sections.visible ? sections : songList.visible ? songList : collectionGrid
            if (catalogState.hasScrollPosition) view.contentY = catalogState.scrollPosition
            else view.contentY = view.originY - view.topMargin
        })
    }
    Component.onCompleted: restoreScroll()
    NumberAnimation { id: toTop; property: "contentY"; duration: Theme.duration(Theme.motionSlow, appState.reducedMotion); easing.type: Easing.OutCubic }
    Connections {
        target: catalogState
        function onChanged() { root.restoreScroll() }
        function onScrollToTopRequested() {
            var view = sections.visible ? sections : songList.visible ? songList : collectionGrid
            toTop.stop()
            toTop.target = view
            toTop.to = view.originY - view.topMargin
            toTop.start()
        }
    }
    property list<QtObject> pagers: [
        AutoPager { view: sections; active: root.current && !catalogState.filter.title; cursor: root.result.cursor },
        AutoPager { view: songList; active: root.current; cursor: root.result.cursor },
        AutoPager { view: collectionGrid; active: root.current; cursor: root.result.cursor }
    ]
    // Shelves sit in one column at exact heights (ShelfLayout), so the page's length is known up front
    // and a jump anywhere, such as a restored position or a scrollbar drag, lands on real shelves.
    // Only shelves within half a screen of the viewport build their cards; the rest are empty placeholders.
    Flickable {
        id: sections
        objectName: "browseSections"
        readonly property int count: shelfRepeater.count
        readonly property Item headerItem: feedHeader
        WheelScroll { view: sections; onScrolled: catalogState.saveScroll(view.contentY) }
        anchors.fill: parent; anchors.leftMargin: root.gutter; anchors.rightMargin: root.rightGutter
        topMargin: Theme.pageTop; bottomMargin: root.bottomInset
        clip: true; boundsBehavior: Flickable.StopAtBounds; flickableDirection: Flickable.VerticalFlick
        contentWidth: width; contentHeight: feed.height
        visible: count > 0 || root.loading && root.loadingLayout === "shelves"
        onContentYChanged: if (moving) catalogState.saveScroll(contentY)
        ScrollBar.vertical: ScrollBar {
            bottomPadding: padding + root.bottomInset
            objectName: "browseSectionsScrollbar"
            parent: root
            anchors.left: sections.right
            anchors.top: sections.top
            anchors.bottom: sections.bottom
        }
        Column {
            id: feed
            width: sections.width
            Column {
                id: feedHeader
                width: parent.width
                // Home has no title: its chips start the page, and its refresh bar runs in the gap below them.
                spacing: root.landing ? 0 : Theme.pageHeaderGap
                bottomPadding: Theme.space5
                PageHeader {
                    objectName: root.landing ? "homeHeader" : "browseHeader"
                    width: parent.width; height: root.landing ? 0 : Theme.pageHeaderHeight
                    title: root.landing ? "" : root.result.title || ""
                    refreshing: !root.landing && catalogState.refreshing
                }
                Item {
                    width: parent.width; height: 36
                    visible: root.landing
                    ListView {
                        // Route views may be replaced immediately; avoid unfinished offscreen delegates.
                        cacheBuffer: 0
                        id: moods
                        objectName: "homeMoods"
                        anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
                        width: parent.width - moodArrows.reserve
                        orientation: ListView.Horizontal; spacing: Theme.space3; clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        model: root.landing ? root.homeChips : []
                        // A chip filters the feed in place; All shows the whole feed again.
                        delegate: FilterChip {
                            required property var modelData
                            required property int index
                            objectName: "homeMood-" + modelData.title
                            y: (ListView.view.height - height) / 2
                            text: modelData.title
                            selected: index === 0 ? !catalogState.filter.title : catalogState.filter.title === modelData.title
                            onClicked: index === 0 ? browseState.filterHome({}) : modelData.params ? browseState.filterHome(modelData) : browseState.homeMood(modelData.title)
                        }
                    }
                    EdgeArrows { id: moodArrows; objectName: "moodArrows"; target: moods; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter }
                    RefreshBar {
                        objectName: "homeRefreshBar"
                        anchors.left: parent.left; anchors.right: parent.right
                        anchors.top: parent.bottom; anchors.topMargin: (Theme.space5 - height) / 2
                        height: 2
                        running: root.landing && catalogState.refreshing
                    }
                }
            }
            Column {
                id: shelves
                width: parent.width
                spacing: Theme.space6
                Repeater {
                    id: shelfRepeater
                    model: root.current ? catalogState.shelvesModel : null
                    delegate: Item {
                        id: slot
                        required property var modelData
                        required property int index
                        // Listen again becomes the quick-access tiles at the top of the unfiltered Home.
                        readonly property string kind: modelData.layout === "moods" ? "moods"
                            : root.landing && !catalogState.filter.title && (modelData.title || "").toLowerCase() === "listen again" ? "quick" : "shelf"
                        readonly property real place: feed.y + shelves.y + y
                        // A new delegate sits at y 0 until the column places it; only the first one belongs there.
                        readonly property bool placed: index === 0 || y > 0
                        readonly property bool near: placed && place + height > sections.contentY - sections.height / 2 && place < sections.contentY + sections.height * 1.5
                        width: shelves.width
                        height: kind === "shelf" ? ShelfLayout.measure(modelData, width, root.cardWidth, 0).height : content.item ? content.item.implicitHeight : 0
                        Loader {
                            id: content
                            width: parent.width
                            active: slot.kind !== "shelf" || slot.near
                            sourceComponent: slot.kind === "moods" ? moodSection : slot.kind === "quick" ? quickSection : shelfSection
                        }
                        Component {
                            id: shelfSection
                            Shelf {
                                section: slot.modelData
                                minimumCardWidth: root.cardWidth
                                profile: accountState.profile
                                onActivated: item => browseState.open(item)
                                onPlayRequested: item => browseState.play(item)
                                onPlayAllRequested: browseState.playItems(mixed ? songItems : slot.modelData.items)
                                onMoreRequested: browseState.openSection(slot.modelData)
                            }
                        }
                        Component {
                            id: quickSection
                            QuickAccessGrid {
                                items: slot.modelData.items || []
                                recent: playerState.recentTracks
                                onPlayRequested: item => browseState.play(item)
                                onActivated: item => browseState.open(item)
                            }
                        }
                        Component {
                            id: moodSection
                            // Moods & genres closes the feed: each one filters Home, See all opens the full page.
                            Column {
                                objectName: "homeMoodSection"
                                spacing: Theme.space4
                                Item {
                                    width: parent.width; height: 40
                                    Text { anchors.left: parent.left; anchors.right: moodsSeeAll.left; anchors.rightMargin: Theme.space5; anchors.verticalCenter: parent.verticalCenter; text: slot.modelData.title || ""; textFormat: Text.PlainText; elide: Text.ElideRight; color: themeState.foreground; font.bold: true; font.pixelSize: Theme.section; font.capitalization: Font.Capitalize }
                                    AppButton { id: moodsSeeAll; objectName: "shelfPrimaryAction"; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; text: "See all"; onClicked: browseState.openSection(slot.modelData) }
                                }
                                Flow {
                                    width: parent.width; spacing: Theme.space3
                                    Repeater {
                                        model: slot.modelData.items || []
                                        delegate: FilterChip { required property var modelData; text: modelData.title || ""; onClicked: browseState.filterHome(modelData) }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            Column {
                width: parent.width
                topPadding: shelfRepeater.count > 0 ? Theme.space6 : 0
                LoadingSkeleton { width: parent.width; view: sections; mode: root.landing ? "feed" : "shelves"; shelfSpacing: shelves.spacing; minimumCardWidth: root.cardWidth }
                PagingSpinner { width: parent.width }
                Item { width: parent.width; height: Math.max(64, root.noticeSpace) }
            }
        }
    }

    ListView {

        // Route views may be replaced immediately; avoid unfinished offscreen delegates.

        cacheBuffer: 0
        id: songList
        reuseItems: true
        WheelScroll { view: songList; onScrolled: catalogState.saveScroll(view.contentY) }
        anchors.fill: parent; anchors.leftMargin: root.gutter; anchors.rightMargin: root.rightGutter
        topMargin: Theme.pageTop; bottomMargin: Theme.space7 + root.bottomInset; clip: true; visible: root.songs || root.loading && root.loadingLayout === "rows"
        model: root.current ? catalogState.itemsModel : null; boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {
            bottomPadding: padding + root.bottomInset
            parent: root
            anchors.left: songList.right
            anchors.top: songList.top
            anchors.bottom: songList.bottom
        }
        header: Column {
            width: songList.width; spacing: Theme.space5; bottomPadding: Theme.space5
            Row {
                width: parent.width; spacing: Theme.space5
                Cover { width: 128; height: 128; source: root.result.thumbnail || ""; visible: source.length > 0 }
                Column {
                    width: parent.width - (root.result.thumbnail ? 152 : 0); spacing: Theme.space4
                    PageHeader { width: parent.width; title: root.result.title || "Music"; refreshing: catalogState.refreshing }
                    AppButton { text: "Play All"; variant: "primary"; onClicked: browseState.playView() }
                }
            }
        }
        delegate: SongRow { required property int index; required property var modelData; width: songList.width; media: modelData; number: index + 1; onActivated: browseState.playAt(index) }
        onContentYChanged: if (moving) catalogState.saveScroll(contentY)
        footer: Column {
            width: songList.width
            LoadingSkeleton { width: parent.width; view: songList; mode: "rows"; textInset: 104 }
            PagingSpinner { width: parent.width }
            Item { width: parent.width; height: root.noticeSpace }
        }
    }

    GridView {

        // Route views may be replaced immediately; avoid unfinished offscreen delegates.

        cacheBuffer: 0
        id: collectionGrid
        reuseItems: true
        WheelScroll { view: collectionGrid; onScrolled: catalogState.saveScroll(view.contentY) }
        anchors.fill: parent; anchors.leftMargin: root.gutter; anchors.rightMargin: root.rightGutter
        topMargin: Theme.pageTop; bottomMargin: Theme.space7 + root.bottomInset; clip: true
        visible: !root.songs && (root.result.items || []).length > 0 || root.loading && root.loadingLayout === "grid"
        // As many columns as fit, with the cards stretched to fill the row exactly.
        property int columns: Theme.columns(width, Theme.cardWidthFor(root.width), Theme.cardGap)
        readonly property real cardWidth: Theme.span(width, columns, Theme.cardGap)
        cellWidth: width / columns; cellHeight: Theme.cardHeightFor(cardWidth) + Theme.cardRowGap; model: root.current ? catalogState.itemsModel : null
        ScrollBar.vertical: ScrollBar {
            bottomPadding: padding + root.bottomInset
            parent: root
            anchors.left: collectionGrid.right
            anchors.top: collectionGrid.top
            anchors.bottom: collectionGrid.bottom
        }
        header: Column { width: collectionGrid.width; bottomPadding: Theme.space5; PageHeader { width: parent.width; height: Theme.pageHeaderHeight; title: root.result.title || "Music"; refreshing: catalogState.refreshing } }
        delegate: MediaCard {
            required property var modelData
            required property int index
            width: collectionGrid.cardWidth; height: Theme.cardHeightFor(width); media: modelData
            transform: Translate { x: Theme.cellShift(index, collectionGrid.columns, Theme.cardGap) }
            onActivated: item => browseState.open(item); onPlayRequested: item => browseState.play(item)
        }
        onContentYChanged: if (moving) catalogState.saveScroll(contentY)
        footer: Column {
            width: collectionGrid.width
            LoadingSkeleton { width: parent.width; view: collectionGrid; mode: "grid"; minimumCardWidth: Theme.cardWidthFor(root.width) }
            PagingSpinner { width: parent.width }
            Item { width: parent.width; height: root.noticeSpace }
        }
    }

    ScrollView {
        anchors.fill: parent; anchors.margins: root.gutter; anchors.rightMargin: root.rightGutter; anchors.bottomMargin: root.gutter + root.bottomInset
        visible: catalogState.route === "moods" && root.moodItems.length > 0
        Flow {
            width: parent.width; spacing: Theme.space4
            Repeater { model: root.moodItems; delegate: AppButton { size: "lg"; required property var modelData; text: modelData.title || "Mood"; width: 180; onClicked: browseState.mood(modelData) } }
        }
    }
    Column {
        anchors.centerIn: parent; anchors.verticalCenterOffset: -root.bottomInset / 2; width: Math.min(parent.width - 80, 480); spacing: Theme.space4
        visible: !catalogState.busy && !(root.result.items || []).length && !sections.count && !root.moodItems.length
        // A mood filter that failed retries; one with nothing in it offers the whole feed again.
        readonly property string filterError: catalogState.filter.error || ""
        readonly property bool filtered: !!catalogState.filter.title
        Text { width: parent.width; text: catalogState.error || parent.filterError ? "Couldn’t Load This Page" : accountState.connected || parent.filtered ? "No Music Here Yet" : "Your Music, Ready When You Are"; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter; font.pixelSize: Theme.page; font.bold: true; font.capitalization: Font.Capitalize; color: themeState.foreground }
        Text { width: parent.width; text: catalogState.error || parent.filterError || (parent.filtered ? "Pick All to see your whole Home again." : accountState.connected ? "Select Home again to check for music." : "Connect YouTube Music to browse your music and recommendations."); textFormat: Text.PlainText; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter; font.pixelSize: Theme.title; color: themeState.secondary }
        AppButton {
            anchors.horizontalCenter: parent.horizontalCenter
            variant: accountState.connected || parent.filtered ? "secondary" : "primary"
            text: parent.filterError ? "Retry" : parent.filtered ? "All" : accountState.connected ? "Retry" : "Connect YouTube Music"
            onClicked: parent.filterError ? browseState.filterHome(catalogState.filter) : parent.filtered ? browseState.filterHome({}) : accountState.connected ? catalogState.refresh() : appState.openAccount()
        }
    }
    // Lists end with room for the message label, so the footer spinner and last rows stay clear of it.
    readonly property real noticeSpace: notice.visible ? notice.height : 0
    Label { id: notice; objectName: "browseNotice"; anchors.bottom: parent.bottom; anchors.horizontalCenter: parent.horizontalCenter; width: Math.min(600, root.width - 48); padding: Theme.space3; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: browseState.message || catalogState.error || (root.result.stale ? "Showing saved music." : ""); visible: text.length > 0; color: themeState.secondary; background: Rectangle { color: themeState.surface; radius: Theme.radiusControl } }
}
