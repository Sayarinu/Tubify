import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

// The bottom-centre toast for the result of an action.
// Messages queue instead of replacing each other, and each source keeps only its latest one waiting.
// The same message is never shown twice in a row. A toast can carry one action, such as Retry or Undo.
// A message the page already shows inline (inlineMessages) is not toasted.
// Results fade after a few seconds; progress messages (ending in "…") stay until their source moves on.
Rectangle {
    id: root
    objectName: "toast"
    // Texts the current page or an open dialog already shows; they are never toasted.
    property var inlineMessages: []
    property int duration: 5000
    property int actionDuration: 8000
    // {source, text, actionText, action} on screen, or null.
    property var current: null
    property var pending: []
    readonly property string text: current ? current.text : ""
    readonly property string actionText: current && current.actionText ? current.actionText : ""

    // Called whenever a source's message changes; an empty text means the source has nothing to say.
    function post(source, text, actionText, action) {
        pending = pending.filter(entry => entry.source !== source)
        if (!text) {
            if (current && current.source === source && progress(current.text)) dismiss()
            return
        }
        var last = pending.length ? pending[pending.length - 1] : current
        if (last && last.text === text) return
        if (current && current.source === source && progress(current.text)) current = null
        pending = pending.concat([{ source: source, text: text, actionText: actionText || "", action: action || null }])
        // Pages update their inline messages in the same pass; decide once they have.
        Qt.callLater(root.next)
    }
    function progress(text) { return text.slice(-1) === "…" }
    function shownInline(text) { return (inlineMessages || []).indexOf(text) >= 0 }
    function next() {
        if (current) return
        var queue = pending.slice()
        while (queue.length) {
            var entry = queue.shift()
            if (shownInline(entry.text)) continue
            pending = queue
            current = entry
            timer.restart()
            return
        }
        pending = []
    }
    function dismiss() {
        timer.stop()
        current = null
        Qt.callLater(root.next)
    }
    function trigger() {
        var action = current ? current.action : null
        dismiss()
        if (action) action()
    }
    onInlineMessagesChanged: if (current && shownInline(current.text)) dismiss()

    Timer {
        id: timer
        interval: root.actionText ? root.actionDuration : root.duration
        running: false
        onTriggered: if (root.current && !root.progress(root.current.text)) root.dismiss()
    }
    // Hovering holds the toast so it can be read and its action reached.
    HoverHandler { id: hover; onHoveredChanged: if (hovered) timer.stop(); else if (root.current) timer.restart() }

    width: Math.min(600, parent ? parent.width - Theme.space7 * 2 : 600)
    height: Math.max(message.implicitHeight, action.visible ? action.height : 0) + Theme.space3 * 2
    radius: Theme.radiusSurface
    color: themeState.hover
    visible: !!current
    Accessible.role: Accessible.AlertMessage
    Accessible.name: text

    Text {
        id: message
        objectName: "toastMessage"
        anchors.left: parent.left; anchors.leftMargin: Theme.space3
        anchors.right: action.visible ? action.left : parent.right; anchors.rightMargin: Theme.space3
        anchors.verticalCenter: parent.verticalCenter
        text: root.text
        textFormat: Text.PlainText; wrapMode: Text.Wrap
        color: themeState.foreground; font.pixelSize: Theme.body
    }
    AppButton {
        id: action
        objectName: "toastAction"
        anchors.right: parent.right; anchors.rightMargin: Theme.space2
        anchors.verticalCenter: parent.verticalCenter
        visible: root.actionText.length > 0
        variant: "tertiary"; size: "sm"
        text: root.actionText
        onClicked: root.trigger()
    }
}
