// @name Liquid Darkness
// @order 40
// @scale 0.42

// A slow black fluid under faint light. The surface is a warped height field; its slope,
// taken from three samples, is all that is needed for a believable metallic sheen.

float surface(vec2 q, float w) {
    vec2 warp = vec2(noise(vec3(q * 0.85, w)), noise(vec3(q * 0.85 + 31.0, w + 4.0)));
    warp += 0.5 * vec2(noise(vec3(q * 1.7 + warp * 1.6, w * 1.3)),
                       noise(vec3(q * 1.7 + warp * 1.6 + 13.0, w * 1.3 + 7.0)));
    return noise(vec3(q * 0.95 + warp * 0.95, w * 0.9 + 2.0))
         + 0.30 * noise(vec3(q * 2.1 + warp * 1.5, w * 1.2 + 9.0));
}

vec3 scene(vec2 p) {
    float w = uTime * 0.0135;
    vec2 q = p * 0.92 + vec2(0.0022, 0.0011) * uTime;

    const float e = 0.016;
    float h = surface(q, w);
    vec2 slope = vec2(surface(q + vec2(e, 0.0), w) - h, surface(q + vec2(0.0, e), w) - h) / e;
    vec3 normal = normalize(vec3(-slope * 0.62, 1.0));

    // Two dim, broad lights at grazing angles; their reflections slide along the folds.
    vec3 view = vec3(0.0, 0.0, 1.0);
    vec3 lightA = normalize(vec3(-0.55, 0.72, 0.62));
    vec3 lightB = normalize(vec3(0.80, -0.35, 0.50));
    float specA = pow(max(dot(normal, normalize(lightA + view)), 0.0), 26.0);
    float broadA = pow(max(dot(normal, normalize(lightA + view)), 0.0), 6.0);
    float specB = pow(max(dot(normal, normalize(lightB + view)), 0.0), 18.0);
    float fresnel = pow(1.0 - normal.z, 2.2);

    // Charcoal first, colour second.
    vec3 steel = mix(vec3(luminance(uPalette[2])), uPalette[2], 0.50);
    vec3 cool = mix(vec3(luminance(uPalette[3])), uPalette[3], 0.45);
    float presence = 0.30 + 1.75 * uIntensity;

    vec3 color = uPalette[0] * 0.45;
    color += steel * broadA * 0.075 * presence;
    color += steel * specA * 0.30 * presence;
    color += cool * specB * 0.11 * presence;
    color += uPalette[1] * fresnel * 0.20 * presence;

    // Hollows sink into black.
    color *= 0.22 + 0.78 * smoothstep(-0.75, 0.65, h);
    return color;
}
