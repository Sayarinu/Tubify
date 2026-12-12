import QtQuick
import QtQuick.Window
import "../Theme.js" as Theme

Rectangle {
    id: root
    property string source: ""
    property string mediaKey: ""
    property var media: ({})
    property bool largeArtwork: false
    // The small, usually already cached cover shows at once under a large one still loading.
    readonly property string previewSource: {
        if (!largeArtwork) return ""
        downloadsState.artworkRevision
        var local = mediaKey && downloadsState.initialized ? downloadsState.artworkFor(mediaKey) : ""
        return local || (media && media.thumbnail) || ""
    }
    property real requestSize: Math.max(width, height)
    readonly property int physicalSize: Math.ceil(requestSize * Screen.devicePixelRatio * appState.uiScaleFactor)
    // Google image hosts serve any square size from one URL stem. A cover smaller than this one
    // shows (often 120 or 226 px from the catalog) asks for the size bucket that fills it instead,
    // using the same buckets as artwork_sources.py so the disk cache shares the answers.
    readonly property string sharpSource: {
        if (physicalSize > 0 && root.source.indexOf("https://music.youtube.com/image/mixart?r=") === 0) return mixartAt(root.source, physicalSize)
        var match = /^(https:\/\/(?:lh\d+\.googleusercontent\.com|yt\d+\.(?:ggpht|googleusercontent)\.com)\/[^=?#\s]+)=([a-zA-Z0-9_-]*)$/.exec(root.source)
        if (!match || physicalSize <= 0) return root.source
        var w = /(?:^|-)w(\d+)/.exec(match[2]), h = /(?:^|-)h(\d+)/.exec(match[2]), s = /(?:^|-)s(\d+)/.exec(match[2])
        var current = w && h ? (w[1] === h[1] ? Number(w[1]) : -1) : s ? Number(s[1]) : 0
        if (current < 0 || current >= physicalSize) return root.source
        var size = [256, 544, 1080, 1440, 2048].find(value => value >= physicalSize) || 2048
        return match[1] + "=w" + size + "-h" + size + "-l90-rj"
    }
    // Mix covers (YouTube Music's mixart) are drawn at the size their r= message opens with: field 2 (width)
    // and field 3 (height). Every bucket is a 2-byte varint, so those six bytes are exactly the first
    // eight base64 characters, and only they change. artwork_sources.py does the same for the worker.
    function mixartAt(url, pixels) {
        var prefix = "https://music.youtube.com/image/mixart?r="
        var code = url.slice(prefix.length)
        var alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        if (!/^[A-Za-z0-9_-]{9,}$/.test(code)) return url
        var bits = 0, value = 0, bytes = []
        for (var i = 0; i < 8; i++) {
            value = (value << 6) | alphabet.indexOf(code[i]); bits += 6
            if (bits >= 8) { bits -= 8; bytes.push((value >> bits) & 0xFF) }
        }
        var twoByte = (low, high) => (low & 0x80) && !(high & 0x80)
        if (bytes[0] !== 0x10 || bytes[3] !== 0x18 || !twoByte(bytes[1], bytes[2]) || !twoByte(bytes[4], bytes[5])) return url
        var current = (bytes[1] & 0x7F) | (bytes[2] << 7)
        if (current >= pixels) return url
        var size = [256, 544, 1080, 1440, 2048].find(value => value >= pixels) || 2048
        var out = [0x10, (size & 0x7F) | 0x80, size >> 7, 0x18, (size & 0x7F) | 0x80, size >> 7], head = ""
        for (var j = 0; j < 6; j += 3) {
            var group = (out[j] << 16) | (out[j + 1] << 8) | out[j + 2]
            head += alphabet[(group >> 18) & 63] + alphabet[(group >> 12) & 63] + alphabet[(group >> 6) & 63] + alphabet[group & 63]
        }
        return prefix + head + code.slice(8)
    }
    // A video's whole frame, for any YouTube video thumbnail. The 4:3 names (default, hqdefault, sddefault)
    // put the picture between black bars, and the signed sizes YouTube Music hands out can carry a crop in
    // their sqp parameter. Every video has mqdefault (320x180) and most have hq720 (1280x720) whole.
    function fullFrame(url, pixels) {
        var match = /^https:\/\/i\d?\.ytimg\.com\/vi(?:_webp)?\/([A-Za-z0-9_-]{11})\/[A-Za-z0-9_]+\.(?:jpg|webp)(?:\?.*)?$/.exec(url || "")
        if (!match) return ""
        var whole = "https://i.ytimg.com/vi/" + match[1] + (pixels > 320 ? "/hq720.jpg" : "/mqdefault.jpg")
        return whole !== url ? whole : ""
    }
    readonly property string displaySource: !hasFailed(sharpSource) ? sharpSource : source
    onPhysicalSizeChanged: requestUpgrade(true)
    onMediaChanged: { failedSource = ""; failedSources = ({}); requestUpgrade(true) }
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
    // The cover of the playing song feeds themeState.artTint. Sampling grabs the image this
    // cover already decoded at a few pixels, so it never decodes the artwork again.
    property bool sampleTint: false
    onSampleTintChanged: sampleArtwork()
    function sampleArtwork() {
        if (!sampleTint) return
        if (artwork.status !== Image.Ready) {
            // A loading cover keeps the previous tint until the new image arrives.
            if (artwork.status !== Image.Loading) themeState.clearArtwork()
            return
        }
        var source = artwork.source.toString()
        artwork.grabToImage(function(result) {
            if (root.sampleTint && artwork.source.toString() === source) themeState.setArtwork(result.image)
        }, Qt.size(16, 16))
    }
    // The whole image shows. Round covers show their background beside artwork of another shape.
    property int fillMode: Image.PreserveAspectFit
    property string placeholder: "music"
    property color accent: themeState.selected
    property string failedSource: ""
    // Every address that failed for this song, so a cover never goes back to one: with only the last
    // failure remembered, two failing addresses were tried in turn without end.
    property var failedSources: ({})
    onFailedSourceChanged: {
        if (!failedSource || failedSources[failedSource]) return
        var failed = Object.assign({}, failedSources)
        failed[failedSource] = true
        failedSources = failed
    }
    function hasFailed(url) { return !!failedSources[url] }
    readonly property bool ready: artwork.status === Image.Ready || artwork.status === Image.Loading && artwork.hasImage
    // Width over height of the artwork shown, or of its preview while it loads. It is measured once an
    // image arrives, after the change that loaded it, because a parent that sizes the cover from it also
    // changes which source and decode size the image asks for.
    property real artworkAspect: 1
    function measureAspect() {
        if (artwork.status === Image.Loading && artwork.hasImage) return
        var image = artwork.status === Image.Ready ? artwork : preview.status === Image.Ready ? preview : null
        if (image && image.implicitHeight > 0) {
            // A decode rounds each side to a whole pixel, so a box sized from the shape can measure it a
            // little differently every time and never settle. Changes within that rounding are ignored.
            var measured = image.implicitWidth / image.implicitHeight
            if (Math.abs(measured / artworkAspect - 1) > 2 / Math.min(image.implicitWidth, image.implicitHeight)) artworkAspect = measured
        }
        else if (artwork.status === Image.Null || artwork.status === Image.Error) artworkAspect = 1
    }
    readonly property real pixelRatio: Screen.devicePixelRatio * appState.uiScaleFactor
    // GPU renderers round corners in one shader pass; the software renderer uses the Canvas below.
    readonly property bool shaderRounded: root.radius > 0 && GraphicsInfo.api !== GraphicsInfo.Software && roundedArtwork.status !== ShaderEffect.Error
    radius: Theme.radiusArt
    color: "transparent"
    // The artwork takes its own shape inside the cover's box, so a wide thumbnail draws as a wide
    // rounded rectangle instead of a square with the background beside it. The box keeps its size,
    // so text laid out beside or below a cover still lines up. Round covers keep their circle.
    property bool ownShape: true
    // Where shaped artwork sits in its box; cards keep it on their title and in line with its start.
    property int verticalAlignment: Qt.AlignVCenter
    property int horizontalAlignment: Qt.AlignHCenter
    readonly property bool shaped: ownShape && radius * 2 < Math.min(width, height)
    readonly property real shapeAspect: artworkAspect > 0 && isFinite(artworkAspect) ? artworkAspect : 1
    readonly property real artWidth: shaped ? Math.min(width, height * shapeAspect) : width
    readonly property real artHeight: shaped ? Math.min(height, width / shapeAspect) : height
    readonly property real artX: horizontalAlignment === Qt.AlignLeft ? 0 : horizontalAlignment === Qt.AlignRight ? width - artWidth : (width - artWidth) / 2
    readonly property real artY: verticalAlignment === Qt.AlignBottom ? height - artHeight : verticalAlignment === Qt.AlignTop ? 0 : (height - artHeight) / 2
    // Items declared inside a Cover, such as play buttons and hover shades, sit on the artwork itself.
    default property alias content: frame.data
    Rectangle {
        id: frame
        objectName: "coverFrame"
        x: root.artX; y: root.artY; width: root.artWidth; height: root.artHeight
        radius: root.radius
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
            source: root.fullFrame(root.previewSource, 0) || root.previewSource
            asynchronous: true
            fillMode: root.fillMode
            sourceSize: artwork.sourceSize
            onStatusChanged: {
                Qt.callLater(root.measureAspect)
                if (softwareMask.active) paintAfterLoad.restart()
            }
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
            readonly property string chosen: {
                if (!root.mediaKey) return root.displaySource
                if (!downloadsState.initialized) return ""
                downloadsState.artworkRevision
                var cached = downloadsState.artworkFor(root.mediaKey)
                var large = root.largeArtwork ? downloadsState.largeArtworkFor(root.mediaKey) : null
                if (large && large.url && !root.hasFailed(large.url)) return large.url
                if (cached && !root.hasFailed(cached)) return cached
                var preferred = root.largeArtwork ? downloadsState.artworkSource(root.media, root.physicalSize) : ""
                return preferred && !root.hasFailed(preferred) ? preferred : root.displaySource
            }
            // The video's whole frame when it has one; if that is missing, the chosen thumbnail as it is.
            readonly property string whole: root.fullFrame(chosen, root.physicalSize)
            source: whole && !root.hasFailed(whole) ? whole : chosen
            retainWhileLoading: true
            // Artwork fades in over the preview or accent placeholder rather than popping in. It leaves at
            // once, so a cover recycled for another item never shows the previous artwork fading out.
            opacity: root.ready ? 1 : 0
            Behavior on opacity { enabled: artwork.opacity < 1; NumberAnimation { duration: Theme.duration(Theme.motionMedium, appState.reducedMotion); easing.type: Easing.OutCubic } }
            onStatusChanged: {
                if (status === Image.Ready) hasImage = true
                if (status === Image.Error) root.failedSource = source.toString()
                Qt.callLater(root.measureAspect)
                root.sampleArtwork()
                if (softwareMask.active) paintAfterLoad.restart()
            }
            onPaintedWidthChanged: if (softwareMask.active) softwareMask.requestPaint()
            onPaintedHeightChanged: if (softwareMask.active) softwareMask.requestPaint()
            asynchronous: true
            fillMode: root.fillMode
            sourceSize.width: root.largeArtwork ? root.physicalSize : Math.ceil(root.width * Screen.devicePixelRatio * appState.uiScaleFactor)
            sourceSize.height: root.largeArtwork ? root.physicalSize : Math.ceil(root.height * Screen.devicePixelRatio * appState.uiScaleFactor)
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
    }
}
