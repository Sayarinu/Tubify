import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"
import "../Theme.js" as Theme

SettingsPage {
    id: root
    objectName: "listeningSettings"
    title: "Listening"
    property bool annual: false
    property bool previous: false
    property var report: ({})
    function refresh() {
        if (opened) report = listeningState.recap(annual, previous)
    }
    onOpenedChanged: {
        clear.checked = false
        refresh()
    }
    Connections { target: listeningState; function onChanged() { root.refresh() } }
    contentItem: ScrollView {
        id: scroll
        contentWidth: availableWidth
        clip: true
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ColumnLayout {
            width: scroll.availableWidth
            spacing: Theme.space3
            SettingsCheckBox {
                objectName: "privateListening"
                text: "Private listening"
                checked: listeningState.privateMode
                onToggled: listeningState.setPrivate(checked)
            }
            SettingsNote { text: "Pauses statistics, recent songs, YouTube history updates, Last.fm and Discord. Streaming still connects to YouTube." }
            SettingsCheckBox {
                objectName: "collectStatistics"
                text: "Count plays on this device"
                checked: listeningState.collecting
                onToggled: listeningState.setCollecting(checked)
            }
            SettingsNote { text: "Counts a play after five seconds or half of a shorter song. Keeps this year and last year until you sign out." }
            SettingsCheckBox {
                objectName: "smartDownloads"
                text: "Smart downloads"
                enabled: listeningState.smart || (listeningState.collecting && !listeningState.privateMode)
                checked: listeningState.smart
                onToggled: listeningState.setSmart(checked)
            }
            SettingsNote {
                text: "Uses local play counts to download recent favorites from YouTube once a day. Turning off downloads or play counts clears only the automatic copies."
            }
            SegmentedToggle {
                visible: listeningState.smart
                enabled: !listeningState.privateMode
                current: String(listeningState.budget)
                options: [{value: "64", label: "64 MiB"}, {value: "128", label: "128 MiB"}, {value: "256", label: "256 MiB"}]
                onChosen: value => listeningState.setBudget(Number(value))
            }
            SettingsHeading { text: "Smart playlists" }
            Flow {
                Layout.fillWidth: true
                spacing: Theme.space2
                Repeater {
                    model: [{key: "favorites", title: "On repeat"}, {key: "discoveries", title: "Discoveries"}, {key: "forgotten", title: "Rediscover"}]
                    AppButton {
                        required property var modelData
                        objectName: "playMix-" + modelData.key
                        iconName: "play"
                        text: modelData.title
                        onClicked: if (listeningState.playMix(modelData.key)) root.close()
                    }
                }
            }
            SettingsNote { text: "Play repeat favorites, songs first heard in the last 30 days or songs you haven’t heard for at least 30 days." }
            SettingsNote { text: listeningState.error || root.report.error || "" }
            SettingsHeading { text: "Listening recap  ·  " + (root.report.period || "") }
            RowLayout {
                SegmentedToggle {
                    current: root.annual ? "year" : "month"
                    options: [{value: "month", label: "Month"}, {value: "year", label: "Year"}]
                    onChosen: value => { root.annual = value === "year"; root.refresh() }
                }
                AppButton {
                    objectName: "recapPrevious"
                    text: root.previous ? "Current" : "Previous"
                    onClicked: { root.previous = !root.previous; root.refresh() }
                }
            }
            SettingsHeading {
                objectName: "recapTotal"
                text: root.report.plays ? root.report.plays + (root.report.plays === 1 ? " play" : " plays") + "  ·  " + root.report.tracks + (root.report.tracks === 1 ? " song" : " songs") : "No plays in this period"
            }
            Repeater {
                model: root.report.songs || []
                Text {
                    required property var modelData
                    required property int index
                    Layout.fillWidth: true
                    color: themeState.foreground
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    text: (index + 1) + ".   " + modelData.count + " × " + modelData.title + "  ·  " + modelData.artist
                }
            }
            SettingsNote {
                textFormat: Text.PlainText
                text: (root.report.artists || []).map(artist => artist.name + " (" + artist.count + ")").join("   ·   ")
            }
            AppButton {
                id: clear
                objectName: "clearListening"
                checkable: true
                text: checked ? "Confirm clear all statistics" : "Clear statistics"
                onClicked: if (!checked) listeningState.clearStats()
            }
        }
    }
}
