import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"
import "../Theme.js" as Theme

ThemedDialog {
    id: root
    objectName: "linkPreviewDialog"
    width: Overlay.overlay ? Math.min(480, Overlay.overlay.width - 48) : 480
    title: "Shared Music"
    property alias scrollView: scroll
    property var service: typeof linkState !== "undefined" ? linkState : null
    contentItem: ScrollView {
        id: scroll
        clip: true
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        implicitHeight: Math.min(body.implicitHeight, Overlay.overlay ? Overlay.overlay.height - 160 : 420)
        ColumnLayout {
        id: body
        width: scroll.availableWidth
        spacing: Theme.space4
        Label { objectName: "linkPreviewTitle"; Layout.fillWidth: true; textFormat: Text.PlainText; text: root.service ? root.service.media.title || "Music Link" : "Music Link"; color: themeState.foreground; font.pixelSize: Theme.section; font.bold: true; wrapMode: Text.Wrap }
        Label { Layout.fillWidth: true; textFormat: Text.PlainText; text: root.service ? root.service.media.artist || (root.service.media.artists || []).map(a => a.name).join(" · ") : ""; color: themeState.secondary; wrapMode: Text.Wrap }
        Label { Layout.fillWidth: true; textFormat: Text.PlainText; text: root.service ? root.service.url : ""; color: themeState.secondary; wrapMode: Text.WrapAnywhere; font.pixelSize: Theme.small }
        Label { Layout.fillWidth: true; visible: !!root.service && root.service.previewOnly; text: "Choose Play or Add to queue to change playback."; color: themeState.secondary; wrapMode: Text.Wrap; font.pixelSize: Theme.small }
        Label { objectName: "linkPreviewMessage"; Layout.fillWidth: true; textFormat: Text.PlainText; text: root.service ? root.service.message : ""; color: themeState.foreground; wrapMode: Text.Wrap }
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.space2
            Item { Layout.fillWidth: true }
            AppButton { text: "Retry"; visible: !!root.service && !!root.service.url && !root.service.canPlay && root.service.media.kind !== "artist"; enabled: !!root.service && !root.service.busy; onClicked: root.service.retry() }
            AppButton { objectName: "linkOpenPage"; text: "Open Page"; visible: !!root.service && !!root.service.media.kind && root.service.media.kind !== "song"; enabled: !!root.service && !root.service.busy; onClicked: { root.service.perform("open"); root.close() } }
            AppButton { objectName: "linkQueue"; text: "Add to Queue"; enabled: !!root.service && root.service.canPlay && !root.service.busy; onClicked: root.service.perform("queue") }
            AppButton { objectName: "linkPlay"; text: "Play"; variant: "primary"; enabled: !!root.service && root.service.canPlay && !root.service.busy; onClicked: root.service.perform("play") }
        }
        }
    }
}
