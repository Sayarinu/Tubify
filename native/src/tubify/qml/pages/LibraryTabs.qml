import QtQuick
import "../components"
import "../Theme.js" as Theme

// Library / Downloads / Local Music switch at the top of those pages, drawn with the shared Tabs.
Item {
    id: root
    // "Library", "Downloads" or "Local Music".
    required property string current
    height: 53
    Tabs {
        height: 52
        objectPrefix: "libraryTab-"
        fontSize: Theme.title
        tabs: ["Library", "Downloads", "Local Music"]
        current: root.current
        // How many downloads failed, beside the Downloads tab's name.
        counts: ({"Downloads": downloadsState.retryableCount})
        onSelected: tab => { if (tab !== root.current) tab === "Library" ? libraryState.select("Playlists") : appState.navigate(tab) }
    }
    Rectangle { y: 52; height: 1; width: parent.width; color: themeState.border }
}
