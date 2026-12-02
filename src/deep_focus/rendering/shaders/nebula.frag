// @name Nebula
// @order 30
// @scale 0.45
// @backdrop 0.26
// @backdrop_every 2

// Dark volumetric clouds. Real volume marching would be far too expensive to run all day;
// two density sheets at different depths, each lit by sampling towards a light, read the
// same at these speeds.

#ifdef BACKDROP_PASS

float density(vec2 q, float w, float detail) {
    vec2 warp = vec2(fbm(vec3(q * 0.9, w), 2), fbm(vec3(q * 0.9 + 23.1, w + 3.0), 2));
    float base = fbm(vec3(q * 1.1 + warp * 0.30, w * 1.1), 4);
    float billow = abs(fbm(vec3(q * 2.7 + warp * 0.45 + 40.0, w * 1.7), 4));
    return smoothstep(-0.70, 1.00, base + (0.26 - billow) * detail);
}

vec3 sheet(vec2 q, float w, vec2 toLight, vec3 shade, vec3 lit, float detail, out float cover) {
    float d = density(q, w, detail);
    float towards = density(q + toLight * 0.10, w, detail);
    // Brighter where the cloud thins out towards the light: the classic silver lining.
    float light = clamp(0.46 + (d - towards) * 1.9, 0.0, 1.4);
    cover = smoothstep(0.10, 0.85, d);
    return mix(shade, lit, light * light * 0.75) * d * d;
}

vec4 backdrop(vec2 p) {
    float t = uTime;
    float w = t * 0.0048;
    vec2 drift = vec2(0.0021, -0.0009) * t;
    vec2 toLight = normalize(vec2(0.65, 0.75));
    float presence = 0.30 + 1.75 * uIntensity;
    float gray = luminance(uPalette[2]);

    float farCover, nearCover;
    vec3 far = sheet(p * 0.58 + drift, w, toLight, uPalette[1] * 0.5, uPalette[2], 0.7, farCover);
    vec3 near = sheet(p * 0.82 + drift * 2.0 + 57.0, w * 1.3 + 8.0, toLight,
                      mix(uPalette[1], vec3(gray), 0.5) * 0.45,
                      mix(uPalette[2], uPalette[3], 0.55), 0.8, nearCover);

    float hue = smoothstep(-0.5, 0.5, fbm(vec3(p * 0.45 - 12.0, w), 2));
    far = mix(far, far * uPalette[3] / max(luminance(uPalette[3]), 1e-3) * gray * 1.4, hue * 0.55);

    // The near sheet hides the far one before adding its own light.
    vec3 color = uPalette[0] * 0.5;
    color += far * 0.44 * presence * (1.0 - 0.70 * nearCover);
    color += near * 0.26 * presence;

    // Large pockets of darkness keep the composition open.
    float open = smoothstep(-0.75, 0.55, fbm(vec3(p * 0.40 + 90.0, w * 0.7), 3));
    color *= 0.12 + 0.88 * open;
    return vec4(color / (1.0 + luminance(color) * 14.0), 1.0);
}

vec3 scene(vec2 p) { return vec3(0.0); }

#else

// Clouds this soft need no more than a smooth enlargement.
vec3 scene(vec2 p) { return backdropAt(vUv).rgb; }

#endif
