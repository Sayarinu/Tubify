import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"
import "../Theme.js" as Theme

SettingsPage {
    id: root
    property alias scrollView: optionsScroll
    objectName: "lyricsSettingsDialog"
    title: "Lyrics"
    onOpenedChanged: if (opened) lyricState.keyAction("status", "")
    onClosed: apiKey.clear()
    contentItem: ScrollView {
        id: optionsScroll
        objectName: "lyricsSettingsScroll"
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        implicitHeight: Overlay.overlay ? Math.min(620, Overlay.overlay.height - 180) : 620
        clip: true
        ColumnLayout {
            width: optionsScroll.availableWidth
            spacing: Theme.space3
            SettingsNote { text: "YouTube Music's own timed lyrics are used when available. Otherwise Tubify checks the providers below and uses the best timed result, with YouTube Music's plain lyrics as a fallback." }
            SettingsCheckBox { objectName: "externalLyricsOption"; text: "Use External Lyric Providers"; checked: lyricState.options.external; onClicked: lyricState.setOption("external", checked) }
            SettingsNote { objectName: "lyricProviderNotice"; text: "While on, song title, artist, album, duration and video ID are sent to the selected providers. Your YouTube session stays private. Order settles ties between equally good results." }
            Repeater {
                model: lyricState.providers
                delegate: RowLayout {
                    required property var modelData
                    required property int index
                    Layout.fillWidth: true
                    enabled: lyricState.options.external
                    SettingsCheckBox { Layout.fillWidth: true; text: modelData.name; checked: modelData.enabled; onClicked: lyricState.setProviderEnabled(modelData.id, checked) }
                    AppButton { text: "Up"; enabled: index > 0; Accessible.name: "Move " + modelData.name + " earlier"; onClicked: lyricState.moveProvider(modelData.id, -1) }
                    AppButton { text: "Down"; enabled: index < 2; Accessible.name: "Move " + modelData.name + " later"; onClicked: lyricState.moveProvider(modelData.id, 1) }
                }
            }
            SettingsCheckBox { text: "Allow Approximate Recording Matches"; enabled: lyricState.options.external; checked: lyricState.options.approximate; onClicked: lyricState.setOption("approximate", checked) }
            SettingsNote { text: "Approximate matches are used only when no provider can confirm the recording, and their timing may be off. Better Lyrics often cannot confirm a recording, so turning this off skips most of its results." }
            SettingsCheckBox { text: "Use Human YouTube Captions"; checked: lyricState.options.captions; onClicked: lyricState.setOption("captions", checked) }
            SettingsNote { text: "Only published human captions are used. Songs without them stay on the other lyric sources." }
            Rectangle { Layout.fillWidth: true; height: 1; color: themeState.borderSubtle }
            SettingsHeading { text: "Display" }
            SettingsCheckBox { objectName: "lyricTimestampsOption"; text: "Show Timestamps"; checked: lyricState.options.timestamps; onClicked: lyricState.setOption("timestamps", checked) }
            RowLayout {
                Label { text: "Timing Style"; color: themeState.foreground }
                ThemedComboBox {
                    objectName: "lyricStyleOption"
                    Layout.fillWidth: true
                    model: ["Line", "Word", "Syllable"]
                    currentIndex: ["line", "word", "syllable"].indexOf(lyricState.options.style)
                    onActivated: lyricState.setOption("style", ["line", "word", "syllable"][currentIndex])
                }
            }
            SettingsNote { text: "Word and syllable highlighting use supplied timestamps only. Other lyrics keep line highlighting." }
            SettingsCheckBox { text: "Open Lyrics When a Song Starts"; checked: lyricState.options.autoOpen; onClicked: lyricState.setOption("autoOpen", checked) }
            Rectangle { Layout.fillWidth: true; height: 1; color: themeState.borderSubtle }
            SettingsHeading { text: "Better Lyrics API Key" }
            SettingsNote { text: "Cached songs need no key. Uncached songs require an existing key; the provider currently does not issue new keys." }
            ThemedTextField { id: apiKey; objectName: "lyricApiKey"; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: "Existing API key"; maximumLength: 2048; enabled: !lyricState.keyBusy; Accessible.name: "Better Lyrics API Key" }
            RowLayout {
                AppButton { text: "Save Key"; enabled: !!apiKey.text.trim() && !lyricState.keyBusy; onClicked: { lyricState.keyAction("save", apiKey.text); apiKey.clear() } }
                AppButton { text: "Remove Key"; enabled: lyricState.hasKey && !lyricState.keyBusy; onClicked: lyricState.keyAction("clear", "") }
            }
            SettingsNote { text: lyricState.keyBusy ? "Checking system keyring…" : lyricState.keyMessage }
        }
    }
}
