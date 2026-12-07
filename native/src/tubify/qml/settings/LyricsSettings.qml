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
            SettingsCheckBox { objectName: "externalLyricsOption"; text: "Use External Lyric Providers"; checked: lyricState.options.external; onClicked: lyricState.setOption("external", checked) }
            Repeater {
                model: lyricState.providers
                delegate: RowLayout {
                    required property var modelData
                    required property int index
                    Layout.fillWidth: true
                    enabled: lyricState.options.external
                    SettingsCheckBox { Layout.fillWidth: true; text: modelData.name; checked: modelData.enabled; onClicked: lyricState.setProviderEnabled(modelData.id, checked) }
                    IconButton { objectName: "lyricProviderUp-" + modelData.id; size: "md"; iconName: "up"; enabled: index > 0; tip: "Move " + modelData.name + " Earlier"; onClicked: lyricState.moveProvider(modelData.id, -1) }
                    IconButton { objectName: "lyricProviderDown-" + modelData.id; size: "md"; iconName: "down"; enabled: index < lyricState.providers.length - 1; tip: "Move " + modelData.name + " Later"; onClicked: lyricState.moveProvider(modelData.id, 1) }
                }
            }
            SettingsCheckBox { text: "Allow Approximate Recording Matches"; enabled: lyricState.options.external; checked: lyricState.options.approximate; onClicked: lyricState.setOption("approximate", checked) }
            SettingsCheckBox { text: "Use Human YouTube Captions"; checked: lyricState.options.captions; onClicked: lyricState.setOption("captions", checked) }
            Rectangle { Layout.fillWidth: true; height: 1; color: themeState.borderSubtle }
            SettingsHeading { text: "Display" }
            SettingsCheckBox { objectName: "lyricTimestampsOption"; text: "Show Timestamps"; checked: lyricState.options.timestamps; onClicked: lyricState.setOption("timestamps", checked) }
            // A label over a full-width dropdown, as Updates lays out its channel.
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.space2
                Label { objectName: "lyricStyleLabel"; text: "Timing Style"; color: themeState.foreground }
                ThemedComboBox {
                    objectName: "lyricStyleOption"
                    Layout.fillWidth: true
                    model: ["Line", "Word", "Syllable"]
                    currentIndex: ["line", "word", "syllable"].indexOf(lyricState.options.style)
                    Accessible.name: "Timing style"
                    onActivated: lyricState.setOption("style", ["line", "word", "syllable"][currentIndex])
                }
            }
            SettingsCheckBox { text: "Open Lyrics When a Song Starts"; checked: lyricState.options.autoOpen; onClicked: lyricState.setOption("autoOpen", checked) }
            Rectangle { Layout.fillWidth: true; height: 1; color: themeState.borderSubtle }
            SettingsHeading { text: "Better Lyrics API Key" }
            ThemedTextField { id: apiKey; objectName: "lyricApiKey"; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: "Existing API key"; maximumLength: 2048; enabled: !lyricState.keyBusy; Accessible.name: "Better Lyrics API Key" }
            RowLayout {
                AppButton { text: "Save Key"; enabled: !!apiKey.text.trim() && !lyricState.keyBusy; onClicked: { lyricState.keyAction("save", apiKey.text); apiKey.clear() } }
                AppButton { text: "Remove Key"; enabled: lyricState.hasKey && !lyricState.keyBusy; onClicked: lyricState.keyAction("clear", "") }
            }
            SettingsNote { objectName: "lyricKeyStatus"; text: lyricState.keyBusy ? "Checking system keyring…" : lyricState.keyMessage }
        }
    }
}
