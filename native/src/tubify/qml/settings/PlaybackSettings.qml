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
    }
    }
}
