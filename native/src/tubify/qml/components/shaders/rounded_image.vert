#version 440
// Passes item coordinates through so the fragment shader can round corners
// without depending on where the image sits in a texture atlas.
layout(location = 0) in vec4 qt_Vertex;
layout(location = 1) in vec2 qt_MultiTexCoord0;
layout(location = 0) out vec2 texCoord;
layout(location = 1) out vec2 itemPoint;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 clipOrigin;
    vec2 clipSize;
    float radius;
    float pixelRatio;
};
void main() {
    texCoord = qt_MultiTexCoord0;
    itemPoint = qt_Vertex.xy;
    gl_Position = qt_Matrix * qt_Vertex;
}
