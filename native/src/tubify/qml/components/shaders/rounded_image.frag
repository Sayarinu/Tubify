#version 440
// Draws a texture clipped to a rounded rectangle with a one-pixel antialiased edge.
layout(location = 0) in vec2 texCoord;
layout(location = 1) in vec2 itemPoint;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 clipOrigin;
    vec2 clipSize;
    float radius;
    float pixelRatio;
};
layout(binding = 1) uniform sampler2D source;
void main() {
    vec2 halfSize = clipSize * 0.5;
    float r = min(radius, min(halfSize.x, halfSize.y));
    vec2 q = abs(itemPoint - clipOrigin - halfSize) - halfSize + r;
    float distance = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
    float coverage = clamp(0.5 - distance * pixelRatio, 0.0, 1.0);
    fragColor = texture(source, texCoord) * (coverage * qt_Opacity);
}
