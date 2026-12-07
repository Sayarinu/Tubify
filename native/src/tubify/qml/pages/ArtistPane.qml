import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme
import "../components"

Item {
    id: root
    // How far the floating player bar reaches up into the page; lists scroll their ends clear of it.
    property real bottomInset: 0
    clip: true
    // Do not incubate delegates for another route while the page is being replaced.
    property var artist: (catalogState.route === "artist") ? catalogState.data : ({})
    // Gutters follow the content-width breakpoint and centre the content past its maximum width.
    readonly property var margins: Theme.pageMargins(width, appState.panel !== "")
    property real gutter: margins.left
    readonly property real rightGutter: margins.right
    property bool descriptionExpanded: false
    // The first load shows skeleton shapes in place of the hero's placeholder text.
    readonly property bool loading: catalogState.route === "artist" && catalogState.busy && !artist.title
    // Subscription results show under the artist's buttons; the toast leaves these alone.
    readonly property var inlineMessages: actionsState.message ? [actionsState.message] : []
    Image { id: hero; objectName: "artistHero"; y: (sections.headerItem ? sections.headerItem.y : 0) - sections.contentY; width: root.width; height: 400; source: root.artist.hero || ""; visible: !!root.artist.hero; asynchronous: true; fillMode: Image.PreserveAspectCrop; opacity: 0.45 }
    Rectangle { y: hero.y; width: root.width; height: 400; visible: !!root.artist.hero; gradient: Gradient { GradientStop { position: 0; color: "#00000000" } GradientStop { position: 1; color: themeState.background } } }
    ListView {
        // Route views may be replaced immediately; avoid unfinished offscreen delegates.
        cacheBuffer: 0
        id: sections
        reuseItems: true
        WheelScroll { view: sections; onScrolled: { root.pinnedTop = false; catalogState.saveScroll(view.contentY) } }
        onMovementStarted: root.pinnedTop = false
        anchors.fill: parent; anchors.leftMargin: root.gutter; anchors.rightMargin: root.rightGutter
        clip: true; spacing: Theme.space6; bottomMargin: Theme.space7 + root.bottomInset
        model: root.artist.shelves || []; ScrollBar.vertical: ScrollBar { bottomPadding: padding + root.bottomInset }
        header: Item {
            width: sections.width; height: summary.y + summary.height + 48
            // The header grows as the artist's text arrives; a page opened at the top stays there, banner and all.
            onHeightChanged: if (root.pinnedTop) Qt.callLater(root.keepTop)
            Column {
                id: summary
                y: 224; width: parent.width
                LoadingSkeleton { width: parent.width; mode: "header"; active: root.loading }
                Text { width: parent.width; visible: !root.loading; text: root.artist.title || "Artist"; textFormat: Text.PlainText; wrapMode: Text.Wrap; color: themeState.foreground; font.pixelSize: Theme.hero; font.weight: Theme.weightHeavy }
                Text { visible: !root.loading; text: root.artist.monthlyListeners ? root.artist.monthlyListeners + " monthly audience" : ""; textFormat: Text.PlainText; color: themeState.secondary; font.pixelSize: Theme.body; height: 17 }
                Item { width: 1; height: 16 }
                Text { id: description; width: Math.min(parent.width, 700); text: root.artist.subtitle || ""; textFormat: Text.PlainText; wrapMode: Text.Wrap; maximumLineCount: root.descriptionExpanded ? 1000 : 2; elide: Text.ElideRight; color: themeState.foreground; font.pixelSize: Theme.body; lineHeight: 1.25 }
                Link { objectName: "artistDescriptionToggle"; text: root.descriptionExpanded ? "Show less" : "Show more"; restColor: themeState.foreground; font.weight: Font.DemiBold; height: 28; verticalAlignment: Text.AlignVCenter; visible: description.truncated || root.descriptionExpanded; Accessible.role: Accessible.Button; onActivated: root.descriptionExpanded = !root.descriptionExpanded }
                Item { width: 1; height: 20 }
                Row {
                    spacing: Theme.space3
                    visible: !root.loading
                    // The artist's one play action is YouTube Music's artist shuffle.
                    PlayButton { id: shuffle; objectName: "artistShuffle"; anchors.verticalCenter: parent.verticalCenter; size: "hero"; label: "a shuffle of " + (root.artist.title || "this artist"); enabled: !!root.artist.shuffleId; onClicked: browseState.startRadio(root.artist.shuffleId, true) }
                    AppButton { id: mix; objectName: "artistMix"; anchors.verticalCenter: parent.verticalCenter; text: "Mix"; variant: "secondary"; size: "lg"; enabled: !!root.artist.radioId; onClicked: browseState.startRadio(root.artist.radioId, false) }
                    AppButton {
                        id: subscription
                        objectName: "artistSubscribe"
                        anchors.verticalCenter: parent.verticalCenter
                        variant: "secondary"
                        text: (root.artist.subscribed ? "Subscribed" : "Subscribe") + (root.artist.subscribers ? " " + root.artist.subscribers : "")
                        size: "lg"
                        iconName: root.artist.subscribed ? "check" : "plus"
                        visible: !!root.artist.subscriptionId
                        enabled: !actionsState.busy && (accountState.connected || appState.fixtureMode)
                        onClicked: actionsState.set("artist_subscription", root.artist.subscriptionId, !root.artist.subscribed, catalogState.parameters.id)
                    }
                }
                Label { text: actionsState.message; visible: text.length > 0; color: themeState.secondary; wrapMode: Text.Wrap; width: parent.width }
            }
            // Reloading the artist already shown.
            RefreshBar { anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.bottomMargin: Theme.space5; height: 2; running: catalogState.refreshing }
        }
        delegate: Shelf {
            required property var modelData
            ListView.onReused: resetPosition()
            width: sections.width
            section: modelData
            minimumCardWidth: Theme.cardWidthFor(root.width)
            // Top songs is a short list of rows; Show all opens the artist's full songs playlist.
            rowLimit: modelData.layout === "rows" ? 5 : 0
            onActivated: item => browseState.open(item)
            onPlayRequested: item => browseState.play(item)
            onMoreRequested: browseState.openSection(modelData)
            onPlayAllRequested: browseState.playItems(modelData.items)
        }
        footer: Column {
            width: sections.width
            LoadingSkeleton { width: parent.width; view: sections; mode: "shelves"; shelfSpacing: sections.spacing; minimumCardWidth: Theme.cardWidthFor(root.width) }
            PagingSpinner { width: parent.width }
        }
        onContentYChanged: if (moving) catalogState.saveScroll(contentY)
    }
    RetryBanner { message: catalogState.error; busy: catalogState.busy; onRetry: catalogState.refresh() }
    property int revision: -1
    // True from opening an artist without a saved position until the user scrolls.
    property bool pinnedTop: true
    function keepTop() { if (root.pinnedTop) sections.positionViewAtBeginning() }
    function restoreScroll() {
        if (catalogState.busy || revision === catalogState.revision) return
        revision = catalogState.revision
        root.pinnedTop = !catalogState.hasScrollPosition
        Qt.callLater(function() { if (catalogState.hasScrollPosition) sections.contentY = catalogState.scrollPosition; else sections.positionViewAtBeginning() })
    }
    Component.onCompleted: restoreScroll()
    Connections { target: catalogState; function onChanged() { root.restoreScroll() } }
}
