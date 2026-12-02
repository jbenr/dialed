// @name Particle Field
// @order 50
// @backdrop 0.12

// Fine particles carried by a slow flow. Instead of simulating them, space itself is
// advected: particles sit in a jittered grid that the flow bends, so they gather and
// disperse along smooth paths and the cost never depends on how many there are.

#ifdef BACKDROP_PASS

// rg: flow displacement of the near layers. b: local density. a: glow.
vec4 backdrop(vec2 p) {
    float w = uTime * 0.0105;
    // A curl field: displacement that swirls without collapsing to points.
    const float e = 0.05;
    vec2 q = p * 0.85 + vec2(0.0016, 0.0006) * uTime;
    float n = fbm(vec3(q, w), 3);
    float nx = fbm(vec3(q + vec2(e, 0.0), w), 3);
    float ny = fbm(vec3(q + vec2(0.0, e), w), 3);
    vec2 curl = vec2(ny - n, n - nx) / e;
    float crowd = smoothstep(-0.55, 0.65, fbm(vec3(q * 1.25 + curl * 0.10 + 40.0, w * 1.3), 4));
    float glow = crowd * crowd * smoothstep(-0.3, 0.8, fbm(vec3(q * 0.7 - 9.0, w), 3));
    return vec4(curl * 0.5 + 8.0, crowd, glow);  // offset keeps the stored flow positive
}

vec3 scene(vec2 p) { return vec3(0.0); }

#else

vec3 layer(vec2 p, vec2 flow, float crowd, float cell, float bend, float size, float gain, int id) {
    vec2 drift = vec2(0.0052, 0.0017) * uTime * (0.4 + 0.25 * float(id));
    vec2 warped = p + flow * bend + drift + float(id) * 7.31;

    // How the flow stretches space here, so particles stay round and even in size.
    mat2 J = mat2(dFdx(warped), dFdy(warped)) / uPixel;
    float det = J[0][0] * J[1][1] - J[1][0] * J[0][1];
    mat2 inverseJ = mat2(J[1][1], -J[0][1], -J[1][0], J[0][0]) / max(det, 0.2);

    vec2 g = warped / cell;
    ivec2 c = ivec2(floor(g));
    vec3 a = hash3(c, id + 100);
    if (a.z > 0.040 + 0.42 * crowd * crowd) return vec3(0.0);
    vec3 b = hash3(c, id + 160);

    // Each particle also wanders a little inside its own cell.
    vec2 wander = 0.10 * vec2(sin(uTime * (0.07 + 0.06 * b.x) + b.y * TAU),
                              cos(uTime * (0.06 + 0.07 * b.z) + b.x * TAU));
    vec2 d = inverseJ * ((fract(g) - (0.34 + 0.32 * a.xy + wander)) * cell);
    float sigma = max(size * (0.7 + 0.6 * b.x), uPixel * 0.75);
    float d2 = dot(d, d) / (sigma * sigma);
    if (d2 > 14.0) return vec3(0.0);

    float conserve = min(1.0, (size * size) / (sigma * sigma));
    float pulse = 0.72 + 0.28 * sin(uTime * (0.10 + 0.16 * b.z) + b.y * TAU);
    // Where the flow folds too tightly, particles fade instead of smearing.
    float tidy = smoothstep(0.30, 0.65, det);
    float strength = (0.18 + 0.82 * b.y * b.y) * gain * conserve * pulse * tidy;
    vec3 tint = mix(uPalette[3], uPalette[4], 0.12 + 0.50 * b.z);
    return tint * exp(-0.5 * d2) * strength;
}

vec3 scene(vec2 p) {
    vec4 field = backdropAt(vUv);
    vec2 flow = field.xy - 8.0;
    float crowd = field.z;
    float presence = 0.35 + 1.6 * uIntensity;

    vec3 color = uPalette[0] * 0.45;
    color += mix(uPalette[1], uPalette[2], crowd) * field.w * 0.055 * presence;

    vec3 light = vec3(0.0);
    light += layer(p, flow, crowd, 0.0165, 0.034, 0.00100, 0.17, 0);
    light += layer(p, flow, crowd, 0.0300, 0.044, 0.00145, 0.24, 1);
    light += layer(p, flow, crowd, 0.0620, 0.054, 0.00230, 0.26, 2);
    return color + light * presence;
}

#endif
