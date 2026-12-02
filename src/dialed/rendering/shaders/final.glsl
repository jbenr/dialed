#version 330 core
// Final pass: upscale, expose, encode to sRGB, dither.

in vec2 vUv;
out vec4 fragColor;

uniform sampler2D uScene;
uniform vec2 uSceneSize;
uniform vec2 uOutputSize;
uniform float uGain;

// Catmull-Rom in five bilinear taps (the corner taps carry almost no weight): sharper
// than bilinear, so stars stay crisp.
vec3 catmullRom(vec2 uv) {
    vec2 pos = uv * uSceneSize;
    vec2 c = floor(pos - 0.5) + 0.5;
    vec2 f = pos - c;
    vec2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f));
    vec2 w1 = 1.0 + f * f * (-2.5 + 1.5 * f);
    vec2 w2 = f * (0.5 + f * (2.0 - 1.5 * f));
    vec2 w3 = f * f * (-0.5 + 0.5 * f);
    vec2 w12 = w1 + w2;
    vec2 p0 = (c - 1.0) / uSceneSize;
    vec2 p3 = (c + 2.0) / uSceneSize;
    vec2 p12 = (c + w2 / w12) / uSceneSize;
    float top = w12.x * w0.y, left = w0.x * w12.y, middle = w12.x * w12.y;
    float right = w3.x * w12.y, bottom = w12.x * w3.y;
    vec3 sum = texture(uScene, p12).rgb * middle;
    sum += texture(uScene, vec2(p12.x, p0.y)).rgb * top;
    sum += texture(uScene, vec2(p0.x, p12.y)).rgb * left;
    sum += texture(uScene, vec2(p3.x, p12.y)).rgb * right;
    sum += texture(uScene, vec2(p12.x, p3.y)).rgb * bottom;
    return max(sum / (middle + top + left + right + bottom), 0.0);
}

// Interleaved gradient noise: evenly spread, so it is invisible as a dither pattern.
float ign(vec2 p) {
    return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715))));
}

void main() {
    vec3 color = uSceneSize == uOutputSize ? texelFetch(uScene, ivec2(gl_FragCoord.xy), 0).rgb
                                           : catmullRom(vUv);
    color *= uGain;
    // Soft shoulder: only the brightest pixels are touched.
    color = color / (1.0 + max(max(color.r, color.g), color.b) * 0.25);
    color = mix(color * 12.92, 1.055 * pow(max(color, 0.0031308), vec3(1.0 / 2.4)) - 0.055,
                step(0.0031308, color));
    vec3 dither = vec3(ign(gl_FragCoord.xy), ign(gl_FragCoord.xy + 47.0),
                       ign(gl_FragCoord.xy + 113.0)) - 0.5;
    fragColor = vec4(floor(color * 255.0 + 0.5 + dither) / 255.0, 1.0);
}
