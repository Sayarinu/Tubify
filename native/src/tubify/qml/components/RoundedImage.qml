import QtQuick

// Draws a hidden Image, cropped or fitted, clipped to a rounded rectangle in one
// pass, sampling the Image's own texture: no layer, mask image or texture copy.
ShaderEffect {
    id: effect
    required property Image image
    // The rounded rectangle, in the coordinates of the item this effect sits in.
    property real clipWidth: parent ? parent.width : 0
    property real clipHeight: parent ? parent.height : 0
    property real radius: 0
    property real pixelRatio: 1
    readonly property variant source: image
    readonly property point clipOrigin: Qt.point(-x, -y)
    readonly property size clipSize: Qt.size(clipWidth, clipHeight)
    // A cropped image paints beyond its item and the shader cuts it back to the clip rectangle; a fitted one paints inside it.
    x: (clipWidth - image.paintedWidth) / 2
    y: (clipHeight - image.paintedHeight) / 2
    width: image.paintedWidth
    height: image.paintedHeight
    // Small images share an atlas texture; reading it in place avoids a private copy.
    supportsAtlasTextures: true
    vertexShader: "shaders/rounded_image.vert.qsb"
    fragmentShader: "shaders/rounded_image.frag.qsb"
}
