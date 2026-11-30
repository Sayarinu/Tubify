import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme
import "../components"

Item {
    id: root
    clip: true
    // Do not incubate delegates for another route while the page is being replaced.
    property var artist: (catalogState.route === "artist") ? catalogState.data : ({})
    // Gutters follow the content-width breakpoint and centre the content past its maximum width.
    readonly property var margins: Theme.pageMargins(width, appState.panel !== "")
    property real gutter: margins.left
    readonly property real rightGutter: margins.right
    property bool descriptionExpanded: false
    Image { id: hero; objectName: "artistHero"; y: (sections.headerItem ? sections.headerItem.y : 0) - sections.contentY; width: root.width; height: 400; source: root.artist.hero || ""; visible: !!root.artist.hero; asynchronous: true; fillMode: Image.PreserveAspectCrop; opacity: 0.45 }
    Rectangle { y: hero.y; width: root.width; height: 400; visible: !!root.artist.hero; gradient: Gradient { GradientStop { position: 0; color: "#00000000" } GradientStop { position: 1; color: themeState.background } } }
    ListView {
        // Route views may be replaced immediately; avoid unfinished offscreen delegates.
        cacheBuffer: 0
        id: sections
        reuseItems: true
        WheelScroll { view: sections; onScrolled: catalogState.saveScroll(view.contentY) }
        anchors.fill: parent; anchors.leftMargin: root.gutter; anchors.rightMargin: root.rightGutter
        clip: true; spacing: Theme.space6; bottomMargin: Theme.space7
        model: root.artist.shelves || []; ScrollBar.vertical: ScrollBar {}
        header: Item {
            width: sections.width; height: summary.y + summary.height + 48
            Column {
                id: summary
                y: 224; width: parent.width
                Text { width: parent.width; text: root.artist.title || "Artist"; textFormat: Text.PlainText; wrapMode: Text.Wrap; color: themeState.foreground; font.pixelSize: Theme.hero; font.bold: true }
                Text { text: root.artist.monthlyListeners ? root.artist.monthlyListeners + " monthly audience" : ""; textFormat: Text.PlainText; color: themeState.secondary; font.pixelSize: Theme.body; height: 17 }
                Item { width: 1; height: 16 }
                Text { width: Math.min(parent.width, 700); text: root.artist.subtitle || ""; textFormat: Text.PlainText; wrapMode: Text.Wrap; maximumLineCount: root.descriptionExpanded ? 1000 : 2; elide: Text.ElideRight; color: themeState.foreground; font.pixelSize: Theme.body; lineHeight: 1.25 }
                Link { objectName: "artistDescriptionToggle"; text: root.descriptionExpanded ? "Less" : "More"; restColor: themeState.foreground; font.weight: Font.DemiBold; height: 28; verticalAlignment: Text.AlignVCenter; visible: !!root.artist.subtitle; Accessible.role: Accessible.Button; onActivated: root.descriptionExpanded = !root.descriptionExpanded }
                Item { width: 1; height: 20 }
                Row {
                    spacing: Theme.space2
                    AppButton { id: shuffle; objectName: "artistShuffle"; text: "Shuffle"; variant: "primary"; size: "lg"; iconName: "shuffle"; enabled: !!root.artist.shuffleId; onClicked: browseState.startRadio(root.artist.shuffleId, true) }
                    AppButton { id: mix; objectName: "artistMix"; text: "Mix"; size: "lg"; enabled: !!root.artist.radioId; onClicked: browseState.startRadio(root.artist.radioId, false) }
                    AppButton {
                        id: subscription
                        objectName: "artistSubscribe"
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
        footer: LoadingSkeleton { width: sections.width; view: sections; mode: "shelves"; shelfSpacing: sections.spacing; minimumCardWidth: Theme.cardWidthFor(root.width) }
        onContentYChanged: if (moving) catalogState.saveScroll(contentY)
    }
    BusyIndicator { anchors.centerIn: parent; running: catalogState.busy; visible: running && (root.artist.shelves || []).length > 0 }
    RetryBanner { message: catalogState.error; busy: catalogState.busy; onRetry: catalogState.refresh() }
    property int revision: -1
    function restoreScroll() {
        if (catalogState.busy || revision === catalogState.revision) return
        revision = catalogState.revision
        Qt.callLater(function() { if (catalogState.hasScrollPosition) sections.contentY = catalogState.scrollPosition; else sections.contentY = sections.originY - sections.topMargin })
    }
    Component.onCompleted: restoreScroll()
    Connections { target: catalogState; function onChanged() { root.restoreScroll() } }
}
