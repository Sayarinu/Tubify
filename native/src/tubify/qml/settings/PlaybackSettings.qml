import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"
import "../Theme.js" as Theme

SettingsPage {
    id: root
    property alias scrollView: optionsScroll
    objectName: "playbackSettings"
    title: "Playback"
    readonly property var sound: playbackOptions.sound
    onOpenedChanged: if (opened) sound.showOutputs()
    contentItem: ScrollView {
        id: optionsScroll
        contentWidth: availableWidth
        implicitHeight: options.implicitHeight
        clip: true
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ColumnLayout {
        id: options
        width: optionsScroll.availableWidth
        spacing: Theme.space3
        SettingsCheckBox {
            objectName: "nonlinearVolumeOption"
            text: "Finer Volume at Low Levels"
            checked: playbackOptions.nonlinearVolume
            onToggled: playbackOptions.setNonlinearVolume(checked)
        }
        SettingsCheckBox {
            objectName: "speakerFillOption"
            text: "Fill Surround Speakers from Stereo"
            checked: playbackOptions.speakerFill
            enabled: !!playerState.audioOptions.available || checked
            onToggled: playbackOptions.setSpeakerFill(checked)
        }
        SettingsNote { objectName: "speakerFillStatus"; text: playerState.audioOptions.message || "" }
        AppButton {
            objectName: "retrySpeakerFill"
            visible: !!playerState.audioOptions.failed
            text: "Retry Speaker Fill"
            onClicked: playerState.retrySpeakerFill()
        }
        SettingsCheckBox {
            objectName: "skipDislikedOption"
            text: "Skip Disliked Songs"
            checked: playbackOptions.skipDisliked
            onToggled: playbackOptions.setSkipDisliked(checked)
        }
        SettingsHeading { text: "Sound" }
        ThemedComboBox {
            objectName: "crossfadeDuration"
            Layout.fillWidth: true
            Accessible.name: "Crossfade between songs"
            model: ["Off", "1 second", "2 seconds", "3 seconds", "4 seconds", "5 seconds", "6 seconds", "7 seconds", "8 seconds"]
            currentIndex: playbackOptions.crossfade
            displayText: "Crossfade · " + currentText
            onActivated: index => playbackOptions.setCrossfade(index)
        }
        ThemedComboBox {
            objectName: "soundOutput"
            Layout.fillWidth: true
            Accessible.name: "Audio output"
            model: root.sound.devices
            currentIndex: root.sound.device
            onActivated: index => root.sound.selectOutput(index)
        }
        SettingsCheckBox {
            objectName: "soundProfiles"
            text: "Remember Volume and Sound per Output"
            checked: root.sound.profiles
            onToggled: root.sound.setProfiles(checked)
        }
        SettingsCheckBox {
            objectName: "pauseOnDisconnect"
            text: "Pause When Headphones or Selected Output Disconnect"
            checked: root.sound.pauseOnDisconnect
            onToggled: root.sound.setPauseOnDisconnect(checked)
        }
        SettingsCheckBox {
            objectName: "normalizeVolume"
            text: "Normalize Volume"
            checked: root.sound.normalized
            onToggled: root.sound.normalize(checked)
        }
        RowLayout {
            Layout.fillWidth: true
            ThemedComboBox {
                objectName: "equalizerPreset"
                Layout.fillWidth: true
                Accessible.name: "Equalizer"
                model: root.sound.presets
                currentIndex: root.sound.preset
                displayText: "Equalizer · " + (currentIndex < 0 ? "Custom" : currentText)
                onActivated: index => root.sound.selectPreset(index)
            }
            AppButton { id: tune; text: checked ? "Hide Bands" : "Adjust"; checkable: true }
        }
        ColumnLayout {
            Layout.fillWidth: true
            visible: tune.checked
            Repeater {
                model: ["80 Hz", "250 Hz", "1 kHz", "4 kHz", "12 kHz"]
                RowLayout {
                    required property int index
                    required property string modelData
                    Layout.fillWidth: true
                    Text { text: parent.modelData; Layout.preferredWidth: 60; color: themeState.foreground }
                    AccentSlider {
                        id: gain
                        Layout.fillWidth: true
                        Accessible.name: parent.modelData
                        from: -9; to: 9; stepSize: 1; snapMode: Slider.SnapAlways
                        value: root.sound.gains[parent.index]
                        onPressedChanged: if (!pressed) root.sound.setGain(parent.index, Math.round(value))
                        onMoved: if (!pressed) root.sound.setGain(parent.index, Math.round(value))
                    }
                    Text { text: Math.round(gain.value) + " dB"; Layout.preferredWidth: 48; color: themeState.foreground }
                }
            }
        }
        SettingsNote { text: root.sound.status }
    }
    }
}
