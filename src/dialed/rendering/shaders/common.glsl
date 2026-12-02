#version 330 core
// Shared prelude, placed before every animation. See docs/shader-development.md.

in vec2 vUv;
out vec4 fragColor;

uniform float uTime;            // seconds, already scaled by the animation speed
uniform vec2  uResolution;      // pixels of the buffer being rendered
uniform vec2  uOrigin;          // scene coordinates of the monitor's bottom-left corner
uniform vec2  uExtent;          // monitor size in scene units (1 unit = 1080 pixels)
uniform float uPixel;           // size of one rendered pixel in scene units
uniform vec2  uMonitorPosition; // pixels from the virtual desktop's top-left corner
uniform vec2  uMonitorSize;     // pixels
uniform vec2  uVirtualSize;     // pixels
uniform float uSpeed;
uniform float uBrightness;      // applied after the scene; available for shaping
uniform float uIntensity;       // 0..1, how present the effect is
uniform float uSeed;
uniform vec3  uPalette[5];      // void, shadow, body, accent, highlight (linear light)
uniform sampler2D uBackdrop;    // result of backdrop(), when declared

const float TAU = 6.28318530718;

// --- hashing: integer based, so it never degrades far from the origin ------------

uvec3 pcg3d(uvec3 v) {
    v = v * 1664525u + 1013904223u;
    v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
    v ^= v >> 16u;
    v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
    return v;
}

vec3 hash3(ivec2 cell, int layer) {
    uvec3 v = uvec3(uvec2(cell), uint(layer) * 7919u + uint(uSeed));
    return vec3(pcg3d(v)) * (1.0 / 4294967295.0);
}

vec3 gradient(ivec3 cell) {
    uvec3 h = pcg3d(uvec3(cell) + uvec3(0u, 0u, uint(uSeed) * 101u));
    return vec3(h) * (2.0 / 4294967295.0) - 1.0;
}

// --- noise -------------------------------------------------------------------------

// Gradient noise, roughly -1..1.
float noise(vec3 x) {
    ivec3 i = ivec3(floor(x));
    vec3 f = fract(x);
    vec3 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    #define G(a, b, c) dot(gradient(i + ivec3(a, b, c)), f - vec3(a, b, c))
    return 1.8 * mix(
        mix(mix(G(0,0,0), G(1,0,0), u.x), mix(G(0,1,0), G(1,1,0), u.x), u.y),
        mix(mix(G(0,0,1), G(1,0,1), u.x), mix(G(0,1,1), G(1,1,1), u.x), u.y), u.z);
    #undef G
}

const mat3 OCTAVE_TURN = mat3( 0.00,  0.80,  0.60,
                              -0.80,  0.36, -0.48,
                              -0.60, -0.48,  0.64);

// Fractal noise, mostly within -1..1; octaves are rotated against each other to hide the lattice.
float fbm(vec3 x, int octaves) {
    float sum = 0.0, amplitude = 0.5;
    for (int i = 0; i < octaves; i++) {
        sum += amplitude * noise(x);
        x = OCTAVE_TURN * x * 2.03;
        amplitude *= 0.5;
    }
    return sum * 2.0;  // measured: 10th..90th percentile is about -0.55..0.4
}

vec2 rotate(vec2 v, float a) {
    float s = sin(a), c = cos(a);
    return vec2(c * v.x - s * v.y, s * v.x + c * v.y);
}

// --- backdrop ------------------------------------------------------------------------

// Smooth (B-spline) lookup of the low-resolution backdrop pass.
vec4 backdropAt(vec2 uv) {
    vec2 size = vec2(textureSize(uBackdrop, 0));
    vec2 x = uv * size - 0.5;
    vec2 f = fract(x);
    x -= f;
    vec2 f2 = f * f, f3 = f2 * f;
    vec2 w0 = (1.0 - f) * (1.0 - f) * (1.0 - f) / 6.0;
    vec2 w1 = (4.0 - 6.0 * f2 + 3.0 * f3) / 6.0;
    vec2 w3 = f3 / 6.0;
    vec2 w2 = 1.0 - w0 - w1 - w3;
    vec2 s0 = w0 + w1, s1 = w2 + w3;
    vec2 p0 = (x - 0.5 + w1 / s0) / size;
    vec2 p1 = (x + 1.5 + w3 / s1) / size;
    return mix(mix(texture(uBackdrop, p1), texture(uBackdrop, vec2(p0.x, p1.y)), s0.x),
               mix(texture(uBackdrop, vec2(p1.x, p0.y)), texture(uBackdrop, p0), s0.x), s0.y);
}

float luminance(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }
