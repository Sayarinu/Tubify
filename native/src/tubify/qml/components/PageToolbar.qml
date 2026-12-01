import QtQuick
import "../Theme.js" as Theme

// The toolbar under a library page's PageHeader, in one order on every page: filter chips on the
// left, then search, sort and the page's own actions on the right. Below roomyWidth the search
// and the actions take a second row beneath the chips and sort. The search filters this page
// only; the search at the top of the window still searches YouTube Music.
Item {
    id: root
    property var filters: []
    property string filter: ""
    property alias filtersName: chips.objectName
    property alias searchName: field.objectName
    property alias searchText: field.text
    property alias searchPlaceholder: field.placeholderText
    property string searchLabel: ""
    property var orders: []
    property string order: ""
    property alias sortName: sortOrder.objectName
    property string sortLabel: ""
    property alias actions: actionRow.data
    property real roomyWidth: 640
    readonly property bool roomy: width >= roomyWidth
    signal filterChosen(string filter)
    signal searchEdited(string text)
    signal sortChosen(string order)
    implicitHeight: roomy ? field.height : field.y + field.height

    ListView {
        id: chips
        // Route views may be replaced immediately; avoid unfinished offscreen delegates.
        cacheBuffer: 0
        width: Math.max(0, (root.roomy ? field.x : sortOrder.x) - Theme.space4 - chipArrows.reserve)
        height: 36
        y: (sortOrder.height - height) / 2
        orientation: ListView.Horizontal; spacing: Theme.space3; clip: true
        model: root.filters
        delegate: FilterChip {
            required property string modelData
            text: modelData
            selected: root.filter === modelData
            onClicked: root.filterChosen(modelData)
        }
    }
    EdgeArrows { id: chipArrows; target: chips; x: chips.width + Theme.space3; anchors.verticalCenter: chips.verticalCenter }
    ThemedTextField {
        id: field
        x: root.roomy ? sortOrder.x - Theme.space3 - width : 0
        y: root.roomy ? 0 : sortOrder.height + Theme.space3
        width: root.roomy ? Math.min(260, Math.max(160, root.width * 0.28)) : actionRow.x - (actionRow.width > 0 ? Theme.space3 : 0)
        Accessible.name: root.searchLabel
        onTextEdited: root.searchEdited(text)
        Keys.onEscapePressed: { text = ""; root.searchEdited("") }
    }
    ThemedComboBox {
        id: sortOrder
        x: root.roomy ? actionRow.x - (actionRow.width > 0 ? Theme.space3 : 0) - width : root.width - width
        width: 200
        model: root.orders
        currentIndex: root.orders.indexOf(root.order)
        Accessible.name: root.sortLabel
        onActivated: root.sortChosen(currentText)
    }
    Row {
        id: actionRow
        objectName: "pageToolbarActions"
        x: root.width - width
        y: field.y
        height: sortOrder.height
        spacing: Theme.space2
    }
}
