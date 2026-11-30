import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme
import "../components"

Item {
    id: root
    clip: true
    // Do not incubate delegates for another route while the page is being replaced.
    property var artist: (catalogState.route === "artist") ? catalogState.data : ({})
    property real gutter: Theme.gutter(width)
    // Next to an open panel, the panel's own gap replaces the right gutter.
    readonly property real rightGutter: appState.panel ? 0 : gutter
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
        clip: true; spacing: 36; bottomMargin: 48
        model: root.artist.shelves || []; ScrollBar.vertical: ScrollBar {}
        header: Item {
            width: sections.width; height: summary.y + summary.height + 48
            Column {
                id: summary
                y: 224; width: parent.width
                Text { width: parent.width; text: root.artist.title || "Artist"; textFormat: Text.PlainText; wrapMode: Text.Wrap; color: themeState.foreground; font.pixelSize: root.width > 900 ? 48 : 36; font.bold: true }
                Text { text: root.artist.monthlyListeners ? root.artist.monthlyListeners + " monthly audience" : ""; textFormat: Text.PlainText; color: themeState.secondary; font.pixelSize: Theme.textBody; height: 17 }
                Item { width: 1; height: 16 }
                Text { width: Math.min(parent.width, 700); text: root.artist.subtitle || ""; textFormat: Text.PlainText; wrapMode: Text.Wrap; maximumLineCount: root.descriptionExpanded ? 1000 : 2; elide: Text.ElideRight; color: themeState.foreground; font.pixelSize: Theme.textBody; lineHeight: 1.25 }
                Button { text: root.descriptionExpanded ? "LESS" : "MORE"; flat: true; palette.windowText: themeState.foreground; height: 24; leftPadding: 0; visible: !!root.artist.subtitle; onClicked: root.descriptionExpanded = !root.descriptionExpanded }
                Item { width: 1; height: 20 }
                Row {
                    spacing: Theme.spacingSmall
                    ThemeActionButton { id: shuffle; objectName: "artistShuffle"; text: "Shuffle"; primary: true; implicitHeight: 36; width: 136; enabled: !!root.artist.shuffleId; onClicked: browseState.startRadio(root.artist.shuffleId, true) }
                    ThemeActionButton { id: mix; objectName: "artistMix"; text: "Mix"; primary: true; implicitHeight: 36; width: 136; enabled: !!root.artist.radioId; onClicked: browseState.startRadio(root.artist.radioId, false) }
                    Button {
                        id: subscription
                        objectName: "artistSubscribe"
                        text: (root.artist.subscribed ? "Subscribed" : "Subscribe") + (root.artist.subscribers ? " " + root.artist.subscribers : "")
                        height: 36; leftPadding: 16; rightPadding: 16
                        visible: !!root.artist.subscriptionId
                        enabled: !actionsState.busy && (accountState.connected || appState.fixtureMode)
                        palette.buttonText: root.artist.subscribed ? themeState.foreground : themeState.accent
                        background: Rectangle { radius: 18; color: subscription.hovered ? themeState.surface : "transparent"; border.width: subscription.visualFocus ? 2 : 1; border.color: subscription.visualFocus ? themeState.foreground : root.artist.subscribed ? themeState.muted : themeState.accent }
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
            // Top songs is a short list of rows; Show all opens the artist's full songs playlist.
            rowLimit: modelData.layout === "rows" ? 5 : 0
            onActivated: item => browseState.open(item)
            onPlayRequested: item => browseState.play(item)
            onMoreRequested: browseState.openSection(modelData)
            onPlayAllRequested: browseState.playItems(modelData.items)
        }
        footer: LoadingSkeleton { width: sections.width; view: sections; mode: "shelves"; shelfSpacing: sections.spacing }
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
