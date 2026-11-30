import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../Theme.js" as Theme
import "../components"

Item {
    id: root
    objectName: "browsePane"
    // Gutters follow the content-width breakpoint and centre the content past its maximum width.
    readonly property var margins: Theme.pageMargins(width, appState.panel !== "")
    property real gutter: margins.left
    readonly property real rightGutter: margins.right
    // Do not incubate delegates for another route while the page is being replaced.
    readonly property bool current: ["album", "playlist", "artist", "search", "downloads", "history"].indexOf(catalogState.route) < 0 && catalogState.route.indexOf("library_") !== 0
    property var result: current ? catalogState.data : ({})
    property bool landing: catalogState.route === "home" || catalogState.route === "explore"
    property bool songs: (root.result.items || []).length > 0 && (root.result.items || []).every(item => (item.kind || "song") === "song")
    // While a page loads, the view its route will fill stays visible so its header shows above the skeleton.
    readonly property bool loading: catalogState.busy && !(root.result.items || []).length && !(root.result.shelves || []).length
    readonly property string loadingLayout: ["home", "explore", "charts"].indexOf(catalogState.route) >= 0 ? "shelves" : catalogState.route === "radio" ? "rows" : "grid"
    function moodItems() {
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
        AutoPager { view: sections; active: root.current; cursor: root.result.cursor },
        AutoPager { view: songList; active: root.current; cursor: root.result.cursor },
        AutoPager { view: collectionGrid; active: root.current; cursor: root.result.cursor }
    ]
    ListView {
        // Route views may be replaced immediately; avoid unfinished offscreen delegates.
        cacheBuffer: 0
        id: sections
        reuseItems: true
        WheelScroll { view: sections; onScrolled: catalogState.saveScroll(view.contentY) }
        objectName: "browseSections"
        anchors.fill: parent; anchors.leftMargin: root.gutter; anchors.rightMargin: root.rightGutter
        topMargin: catalogState.route === "home" || catalogState.route === "explore" ? Theme.space7 : Theme.space6
        clip: true; spacing: Theme.space6; boundsBehavior: Flickable.StopAtBounds
        visible: (root.result.shelves || []).length > 0 || root.loading && root.loadingLayout === "shelves"
        model: root.current ? catalogState.shelvesModel : null
        onContentYChanged: if (moving) catalogState.saveScroll(contentY)
        ScrollBar.vertical: ScrollBar {
            objectName: "browseSectionsScrollbar"
            parent: root
            anchors.left: sections.right
            anchors.top: sections.top
            anchors.bottom: sections.bottom
        }
        header: Item {
            width: sections.width
            height: catalogState.route === "home" ? 82 : catalogState.route === "explore" ? 106 : 112
            EdgeArrows { objectName: "moodArrows"; target: moods; visible: moods.visible; height: 36 }
            ListView {
                // Route views may be replaced immediately; avoid unfinished offscreen delegates.
                cacheBuffer: 0
                id: moods
                objectName: "homeMoods"
                width: parent.width; height: 36; orientation: ListView.Horizontal; spacing: Theme.space3; clip: true
                boundsBehavior: Flickable.StopAtBounds
                visible: catalogState.route === "home"
                model: ["Energize", "Feel good", "Workout", "Relax", "Party", "Commute", "Romance", "Focus", "Sad"]
                delegate: AppButton {
                    required property string modelData
                    y: (ListView.view.height - height) / 2
                    text: modelData
                    onClicked: browseState.homeMood(text)
                }
            }
            RowLayout {
                id: categories
                width: parent.width; spacing: Theme.space5; visible: catalogState.route === "explore"
                Repeater {
                    model: [{title: "New Releases", action: "releases", icon: "music"}, {title: "Charts", action: "charts", icon: "shuffle"}, {title: "Moods & Genres", action: "moods", icon: "explore"}]
                    delegate: Button {
                        id: category
                        required property var modelData
                        Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.preferredHeight: 60
                        background: Rectangle { radius: Theme.radiusSurface; color: category.hovered ? themeState.hover : themeState.surface; border.color: category.visualFocus ? themeState.accent : "transparent" }
                        contentItem: Row { spacing: Theme.space3; leftPadding: Theme.space4; topPadding: Theme.space4; Symbol { name: category.modelData.icon; width: 24; height: 24; color: themeState.secondary } Text { text: category.modelData.title; color: themeState.foreground; font.pixelSize: Theme.title; font.bold: true } }
                        onClicked: browseState.shortcut(modelData.action)
                    }
                }
            }
            PageHeader { width: parent.width; visible: !root.landing; title: root.result.title || ""; refreshing: catalogState.refreshing }
            // Home and Explore have no page title yet; their bar runs under the chip or category row.
            RefreshBar { objectName: "landingRefreshBar"; y: (catalogState.route === "home" ? moods.height : categories.height) + Theme.space2; width: parent.width; height: 2; running: root.landing && catalogState.refreshing }
        }
        delegate: Shelf {
            required property var modelData
            ListView.onReused: resetPosition()
            width: sections.width
            section: modelData
            minimumCardWidth: Theme.cardWidthFor(root.width)
            profile: accountState.profile
            onActivated: item => browseState.open(item)
            onPlayRequested: item => browseState.play(item)
            onPlayAllRequested: browseState.playItems(mixed ? songItems : modelData.items)
        }
        footer: Column {
            width: sections.width
            LoadingSkeleton { width: parent.width; view: sections; mode: "shelves"; shelfSpacing: sections.spacing; minimumCardWidth: Theme.cardWidthFor(root.width) }
            PagingSpinner { width: parent.width }
            Item { width: parent.width; height: Math.max(64, root.noticeSpace) }
        }
    }

    ListView {

        // Route views may be replaced immediately; avoid unfinished offscreen delegates.

        cacheBuffer: 0
        id: songList
        reuseItems: true
        WheelScroll { view: songList; onScrolled: catalogState.saveScroll(view.contentY) }
        anchors.fill: parent; anchors.leftMargin: root.gutter; anchors.rightMargin: root.rightGutter
        topMargin: Theme.space6; bottomMargin: Theme.space7; clip: true; visible: root.songs || root.loading && root.loadingLayout === "rows"
        model: root.current ? catalogState.itemsModel : null; boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {
            parent: root
            anchors.left: songList.right
            anchors.top: songList.top
            anchors.bottom: songList.bottom
        }
        header: Column {
            width: songList.width; spacing: Theme.space5; bottomPadding: Theme.space6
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
        topMargin: Theme.space6; bottomMargin: Theme.space7; clip: true
        visible: !root.songs && (root.result.items || []).length > 0 || root.loading && root.loadingLayout === "grid"
        // As many columns as fit, with the cards stretched to fill the row exactly.
        property int columns: Theme.columns(width, Theme.cardWidthFor(root.width), Theme.cardGap)
        readonly property real cardWidth: Theme.span(width, columns, Theme.cardGap)
        cellWidth: width / columns; cellHeight: Theme.cardHeightFor(cardWidth) + Theme.cardRowGap; model: root.current ? catalogState.itemsModel : null
        ScrollBar.vertical: ScrollBar {
            parent: root
            anchors.left: collectionGrid.right
            anchors.top: collectionGrid.top
            anchors.bottom: collectionGrid.bottom
        }
        header: Column { width: collectionGrid.width; bottomPadding: Theme.space6; PageHeader { width: parent.width; title: root.result.title || "Music"; refreshing: catalogState.refreshing } }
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
        anchors.fill: parent; anchors.margins: root.gutter; anchors.rightMargin: root.rightGutter
        visible: catalogState.route === "moods" && root.moodItems().length > 0
        Flow {
            width: parent.width; spacing: Theme.space4
            Repeater { model: root.moodItems(); delegate: AppButton { size: "lg"; required property var modelData; text: modelData.title || "Mood"; width: 180; onClicked: browseState.mood(modelData) } }
        }
    }
    Column {
        anchors.centerIn: parent; width: Math.min(parent.width - 80, 480); spacing: Theme.space4
        visible: !catalogState.busy && !(root.result.items || []).length && !(root.result.shelves || []).length && !root.moodItems().length
        Text { width: parent.width; text: catalogState.error ? "Couldn’t Load This Page" : accountState.connected ? "No Music Here Yet" : "Your Music, Ready When You Are"; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter; font.pixelSize: Theme.page; font.bold: true; color: themeState.foreground }
        Text { width: parent.width; text: catalogState.error || (accountState.connected ? "Select Home or Explore again to check for music." : "Connect YouTube Music to browse your music and recommendations."); textFormat: Text.PlainText; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter; font.pixelSize: Theme.title; color: themeState.secondary }
        AppButton { anchors.horizontalCenter: parent.horizontalCenter; variant: accountState.connected ? "secondary" : "primary"; text: accountState.connected ? "Retry" : "Connect YouTube Music"; onClicked: accountState.connected ? catalogState.refresh() : appState.openAccount() }
    }
    // Lists end with room for the message label, so the footer spinner and last rows stay clear of it.
    readonly property real noticeSpace: notice.visible ? notice.height : 0
    Label { id: notice; objectName: "browseNotice"; anchors.bottom: parent.bottom; anchors.horizontalCenter: parent.horizontalCenter; width: Math.min(600, root.width - 48); padding: Theme.space3; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: browseState.message || catalogState.error || (root.result.stale ? "Showing saved music." : ""); visible: text.length > 0; color: themeState.secondary; background: Rectangle { color: themeState.surface; radius: Theme.radiusControl } }
}
