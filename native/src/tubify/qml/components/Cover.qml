import QtQuick
import QtQuick.Window
import "../Theme.js" as Theme

Rectangle {
    id: root
    property string source: ""
    property string mediaKey: ""
    property var media: ({})
    property bool largeArtwork: false
    // Songs likely to be shown next; their large artwork is fetched at this cover's size.
    property var prefetchMedia: []
    // The small, usually already cached cover shows at once under a large one still loading.
    readonly property string previewSource: {
        if (!largeArtwork) return ""
        downloadsState.artworkRevision
        var local = mediaKey && downloadsState.initialized ? downloadsState.artworkFor(mediaKey) : ""
        return local || (media && media.thumbnail) || ""
    }
    readonly property int physicalSize: Math.ceil(Math.max(width, height) * Screen.devicePixelRatio * appState.uiScaleFactor)
    onPhysicalSizeChanged: requestUpgrade(true)
    onMediaChanged: { failedSource = ""; requestUpgrade(true) }
    onMediaKeyChanged: {
        if (artwork) artwork.hasImage = false
        if (softwareMask) softwareMask.resetForMedia()
    }
    onVisibleChanged: if (visible) requestUpgrade(true)
    onLargeArtworkChanged: requestUpgrade(true)
    Component.onCompleted: requestUpgrade(true)
    function requestUpgrade(retry) {
        if (!largeArtwork) return
        upgrade.allowRetry = upgrade.allowRetry || retry
        upgrade.restart()
    }
    Timer {
        id: upgrade
        interval: 60
        property bool allowRetry: false
        onTriggered: {
            var retry = allowRetry
            allowRetry = false
            if (root.largeArtwork && root.visible) downloadsState.ensureArtwork(root.media, root.physicalSize, retry)
        }
    }
    Connections {
        target: downloadsState
        // Only artwork news can change what this cover shows; download progress does not.
        function onArtworkChanged() { root.requestUpgrade(false) }
    }
    property string placeholder: "music"
    property color accent: themeState.selected
    property string failedSource: ""
    readonly property bool ready: artwork.status === Image.Ready || artwork.status === Image.Loading && artwork.hasImage
    readonly property real pixelRatio: Screen.devicePixelRatio * appState.uiScaleFactor
    // GPU renderers round corners in one shader pass; the software renderer uses the Canvas below.
    readonly property bool shaderRounded: root.radius > 0 && GraphicsInfo.api !== GraphicsInfo.Software && roundedArtwork.status !== ShaderEffect.Error
    radius: Theme.radiusSmall
    clip: true
    gradient: Gradient {
        GradientStop { position: 0; color: root.accent }
        GradientStop { position: 1; color: Qt.darker(root.accent, 2.4) }
    }
    Image {
        id: preview
        objectName: "coverPreview"
        anchors.fill: parent
        readonly property bool showing: root.largeArtwork && status === Image.Ready && artwork.opacity < 1
        visible: showing && !softwareMask.active && !root.shaderRounded
        source: root.previewSource
        asynchronous: true
        fillMode: Image.PreserveAspectCrop
        sourceSize: artwork.sourceSize
        onStatusChanged: if (softwareMask.active) paintAfterLoad.restart()
    }
    RoundedImage {
        objectName: "coverPreviewRounded"
        image: preview
        visible: root.shaderRounded && preview.showing
        radius: root.radius
        pixelRatio: root.pixelRatio
    }
    Image {
        id: artwork
        objectName: "coverArtwork"
        property bool hasImage: false
        anchors.fill: parent
        visible: !softwareMask.active && !root.shaderRounded
        source: {
            if (!root.mediaKey) return root.source
            if (!downloadsState.initialized) return ""
            downloadsState.artworkRevision
            var cached = downloadsState.artworkFor(root.mediaKey)
            var large = root.largeArtwork ? downloadsState.largeArtworkFor(root.mediaKey) : null
            if (large && large.url && large.url !== root.failedSource) return large.url
            if (cached) return cached
            var preferred = root.largeArtwork ? downloadsState.artworkSource(root.media, root.physicalSize) : ""
            return preferred && preferred !== root.failedSource ? preferred : root.source
        }
        retainWhileLoading: true
        // Artwork fades in over the preview or accent placeholder rather than popping in. It leaves at
        // once, so a cover recycled for another item never shows the previous artwork fading out.
        opacity: root.ready ? 1 : 0
        Behavior on opacity { enabled: artwork.opacity < 1; NumberAnimation { duration: Theme.duration(Theme.motionMedium, appState.reducedMotion); easing.type: Easing.OutCubic } }
        onStatusChanged: {
            if (status === Image.Ready) hasImage = true
            if (status === Image.Error) root.failedSource = source.toString()
            if (softwareMask.active) paintAfterLoad.restart()
        }
        onPaintedWidthChanged: if (softwareMask.active) softwareMask.requestPaint()
        onPaintedHeightChanged: if (softwareMask.active) softwareMask.requestPaint()
        asynchronous: true
        fillMode: Image.PreserveAspectCrop
        sourceSize.width: Math.ceil(root.width * Screen.devicePixelRatio * appState.uiScaleFactor)
        sourceSize.height: Math.ceil(root.height * Screen.devicePixelRatio * appState.uiScaleFactor)
    }
    RoundedImage {
        id: roundedArtwork
        objectName: "coverArtworkRounded"
        image: artwork
        visible: root.shaderRounded && root.ready
        opacity: artwork.opacity
        radius: root.radius
        pixelRatio: root.pixelRatio
    }
    // Canvas needs the image to finish its first render frame before copying it.
    Timer { id: paintAfterLoad; interval: 16; onTriggered: softwareMask.requestPaint() }
    Canvas {
        id: softwareMask
        objectName: "coverCanvas"
        property string canvasSource: ""
        property bool clearForMedia: true
        function resetForMedia() {
            if (canvasSource) unloadImage(canvasSource)
            canvasSource = ""
            clearForMedia = true
            requestPaint()
        }
        onImageLoaded: if (visible) requestPaint()
        anchors.fill: parent
        readonly property bool active: root.radius > 0 && GraphicsInfo.api === GraphicsInfo.Software
        readonly property bool previewing: root.largeArtwork && preview.status === Image.Ready
        visible: active && (root.ready || previewing)
        antialiasing: true
        renderTarget: Canvas.Image
        readonly property real pixelRatio: Screen.devicePixelRatio * appState.uiScaleFactor
        canvasSize: Qt.size(Math.ceil(width * pixelRatio), Math.ceil(height * pixelRatio))
        onPixelRatioChanged: if (active) requestPaint()
        onVisibleChanged: if (visible) requestPaint()
        onAvailableChanged: if (available && visible) requestPaint()
        onWidthChanged: if (active) requestPaint()
        onHeightChanged: if (active) requestPaint()
        Connections { target: root; function onRadiusChanged() { if (softwareMask.active) softwareMask.requestPaint() } }
        onPaint: {
            if (!visible) return
            var ctx = getContext("2d")
            if (clearForMedia) {
                ctx.reset()
                ctx.clearRect(0, 0, canvasSize.width, canvasSize.height)
                clearForMedia = false
            }
            if (artwork.status !== Image.Ready) {
                if (!previewing) return
                ctx.reset()
                ctx.scale(pixelRatio, pixelRatio)
                ctx.beginPath()
                ctx.roundedRect(0, 0, width, height, root.radius, root.radius)
                ctx.clip()
                ctx.drawImage(preview, (width - preview.paintedWidth) / 2, (height - preview.paintedHeight) / 2, preview.paintedWidth, preview.paintedHeight)
                return
            }
            var image = artwork
            if (root.largeArtwork) {
                // A large Image item's cached render can be blank after Loader recreation.
                var imageSource = artwork.source.toString()
                if (canvasSource !== imageSource) {
                    if (canvasSource) unloadImage(canvasSource)
                    canvasSource = imageSource
                    loadImage(imageSource)
                }
                if (!isImageLoaded(imageSource)) return
                image = imageSource
            }
            ctx.reset()
            ctx.scale(pixelRatio, pixelRatio)
            ctx.beginPath()
            ctx.roundedRect(0, 0, width, height, root.radius, root.radius)
            ctx.clip()
            ctx.drawImage(image, (width - artwork.paintedWidth) / 2, (height - artwork.paintedHeight) / 2, artwork.paintedWidth, artwork.paintedHeight)
        }
    }
    Symbol {
        name: root.placeholder
        anchors.centerIn: parent
        width: Math.min(root.width * 0.4, 54)
        height: width
        color: "#66ffffff"
        visible: artwork.status !== Image.Ready && preview.status !== Image.Ready
    }
    Repeater {
        model: root.largeArtwork && root.visible && downloadsState.initialized ? root.prefetchMedia : []
        delegate: Image {
            required property var modelData
            visible: false
            asynchronous: true
            source: {
                var key = modelData.videoId || modelData.id || ""
                downloadsState.artworkRevision
                return key && !downloadsState.artworkFor(key) ? downloadsState.artworkSource(modelData, root.physicalSize) : ""
            }
            sourceSize: artwork.sourceSize
        }
    }
}
