// @name Deep Space
// @order 10
// @backdrop 0.2
// @backdrop_every 3

// Drifting through an almost empty universe. The backdrop pass paints nebulae and dust at
// low resolution; the scene pass adds star layers at increasing parallax.

const vec2 HEADING = vec2(0.94, 0.34);

#ifdef BACKDROP_PASS

// rgb: nebula light. a: how much starlight gets through the dust.
vec4 backdrop(vec2 p) {
    float t = uTime;
    vec2 q = p * 0.78 + HEADING * t * 0.0016;
    float w = t * 0.0036;

    // Domain warping gives the clouds filaments instead of round blobs.
    vec2 warp = vec2(fbm(vec3(q * 0.80, w), 4), fbm(vec3(q * 0.80 + 17.3, w + 5.0), 4));
    vec2 r = q + warp * 0.50;

    // Large-scale luminosity: broad and soft, leaving most of the sky empty.
    float region = smoothstep(-0.42, 0.55, fbm(vec3(q * 0.72 + warp * 0.25 + 4.2, w * 0.6), 3));
    float haze = region * region;

    // Fine billows erode the broad shape, so edges break up instead of looking poured.
    float body = fbm(vec3(r * 1.15, w + 2.0), 4);
    float billow = abs(fbm(vec3(q * 3.4 + warp * 0.9 + 60.0, w * 1.6), 5));
    body += 0.30 - billow * 0.85;
    float cloud = smoothstep(-0.46, 0.78, body) * (0.14 + 0.86 * region);

    // Thin luminous threads where the warped field folds over itself.
    float fold = fbm(vec3(r * 2.2 + warp * 0.8, w * 1.2 + 9.0), 5);
    float thread = pow(max(0.0, 1.0 - abs(fold) * 1.5), 3.0);

    // Dark dust lanes in front of the light.
    float lane = smoothstep(0.02, 0.85, fbm(vec3(r * 2.0 - 31.0, w * 0.8), 5));
    float through = 1.0 - 0.80 * lane;

    float hue = smoothstep(-0.45, 0.55, fbm(vec3(q * 0.75 - 8.0, w), 2));
    vec3 tint = mix(uPalette[1], uPalette[2], smoothstep(0.10, 0.70, cloud));
    tint = mix(tint, uPalette[3], hue * 0.62 * smoothstep(0.12, 0.75, cloud));

    float presence = 0.30 + 1.75 * uIntensity;
    float glow = cloud * cloud;
    vec3 light = uPalette[0] * (0.40 + 0.60 * region);
    light += uPalette[1] * haze * (0.35 + 0.65 * cloud) * 0.085 * presence;
    light += tint * glow * 0.40 * presence * through;
    light += tint * thread * glow * 0.36 * presence * through;
    light += mix(uPalette[2], uPalette[3], 0.7) * pow(cloud, 5.0) * 0.22 * presence * through;

    // Hold back the rare bright cores: nothing should catch the eye peripherally.
    light /= 1.0 + luminance(light) * 16.0;
    return vec4(light, mix(1.0, 0.22, lane * smoothstep(0.1, 0.5, cloud)));
}

vec3 scene(vec2 p) { return vec3(0.0); }

#else

// Stellar colours: mostly neutral, some blue, few warm, all muted.
vec3 starTint(float k) {
    vec3 cool = mix(vec3(1.0), uPalette[4], 0.9);
    vec3 warm = vec3(1.0, 0.86, 0.72);
    return k < 0.82 ? mix(cool, vec3(0.92, 0.95, 1.0), k / 0.82) : mix(vec3(1.0), warm, (k - 0.82) / 0.18);
}

// One star at most per cell, kept clear of the cell border so no neighbours are needed.
vec3 stars(vec2 p, float cell, float density, float size, float gain, float depth, int layer) {
    vec2 g = (p + HEADING * uTime * 0.0030 * depth + float(layer) * 13.7) / cell;
    ivec2 id = ivec2(floor(g));
    vec3 a = hash3(id, layer);
    if (a.z > density) return vec3(0.0);
    vec3 b = hash3(id, layer + 64);
    vec2 d = (fract(g) - (0.22 + 0.56 * a.xy)) * cell;
    float d2 = dot(d, d);

    // Never smaller than the pixel grid can represent; excess size is paid in brightness.
    float sigma = max(size * (0.75 + 0.5 * b.x), uPixel * 0.72);
    if (d2 > sigma * sigma * 14.0) return vec3(0.0);
    float conserve = (size * size) / (sigma * sigma);

    // Magnitudes: many faint stars, very few bright ones.
    float magnitude = 0.05 + 0.95 * pow(b.y, 4.5);
    float breathe = 1.0 + (0.10 + 0.22 * uIntensity) * sin(uTime * (0.25 + 0.9 * b.z) + a.x * TAU);
    return starTint(b.z) * (exp(-0.5 * d2 / (sigma * sigma)) * magnitude * gain * conserve * breathe);
}

// A handful of nearer stars with a soft halo.
vec3 beacons(vec2 p) {
    const float cell = 0.46;
    vec2 g = (p + HEADING * uTime * 0.0030 * 2.1 + 91.0) / cell;
    ivec2 id = ivec2(floor(g));
    vec3 a = hash3(id, 40);
    if (a.z > 0.17) return vec3(0.0);
    vec3 b = hash3(id, 41);
    float d = length((fract(g) - (0.3 + 0.4 * a.xy)) * cell);
    float core = exp(-0.5 * d * d / pow(max(0.00105, uPixel * 0.8), 2.0));
    float halo = exp(-d / 0.0040) * 0.045 + exp(-d / 0.0150) * 0.0045;
    halo *= smoothstep(0.136, 0.04, d);  // reaches zero before the cell border
    float breathe = 1.0 + (0.06 + 0.12 * uIntensity) * sin(uTime * (0.2 + 0.5 * b.z) + b.x * TAU);
    return starTint(b.y) * (core + halo) * (0.22 + 0.42 * b.x) * breathe;
}

// Rare motes of dust passing close by, out of focus.
float dust(vec2 p) {
    const float cell = 0.62;
    vec2 g = (p + HEADING * uTime * 0.0030 * 5.0 + vec2(sin(uTime * 0.05), cos(uTime * 0.043)) * 0.012) / cell;
    ivec2 id = ivec2(floor(g));
    vec3 a = hash3(id, 50);
    if (a.z > 0.16) return 0.0;
    vec3 b = hash3(id, 51);
    float d = length((fract(g) - (0.3 + 0.4 * a.xy)) * cell);
    float radius = 0.004 + 0.012 * b.x;
    float appear = max(0.0, sin(uTime * (0.03 + 0.05 * b.y) + b.z * TAU));
    return smoothstep(radius, radius * 0.25, d) * appear * 0.0022;
}

vec3 scene(vec2 p) {
    vec4 sky = backdropAt(vUv);
    vec3 color = sky.rgb;

    // Faint stars gather in the luminous regions, like the plane of a galaxy.
    float lit = luminance(sky.rgb);
    float gather = 0.32 + 2.6 * smoothstep(0.0004, 0.0110, lit);

    vec3 light = vec3(0.0);
    light += stars(p, 0.0085, 0.105 * gather, 0.00060, 0.080, 0.35, 0);
    light += stars(p, 0.0130, 0.095 * gather, 0.00066, 0.135, 0.55, 1);
    light += stars(p, 0.0250, 0.085 + 0.045 * gather, 0.00074, 0.260, 0.85, 2);
    light += stars(p, 0.0520, 0.130, 0.00086, 0.500, 1.25, 3);
    light += stars(p, 0.1200, 0.150, 0.00100, 0.900, 1.70, 4);
    color += light * sky.a;
    color += beacons(p) * mix(1.0, sky.a, 0.5);
    color += uPalette[4] * dust(p) * (0.4 + uIntensity);
    return color;
}

#endif
