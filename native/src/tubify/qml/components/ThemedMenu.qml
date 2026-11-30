import QtQuick
import QtQuick.Controls
import "../Theme.js" as Theme

// Context menu shell shared by every menu; fill it with ContextMenuItem and ThemedMenuSeparator.
Menu {
    implicitWidth: 232
    padding: Theme.space2
    spacing: 0
    background: Rectangle { radius: Theme.radiusSurface; color: themeState.surface; border.color: themeState.border; border.width: 1 }
}
