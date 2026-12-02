// @name Ethereal Waves
// @order 20
// @scale 0.8

// Translucent ribbons, like silk suspended in water. Each ribbon is a sheet that slowly
// twists: its width passes through zero, and light catches it when it turns to face us.

float seedPhase(float n) { return fract(sin(n * 12.9898 + uSeed * 0.731) * 4375.85) * TAU; }

vec3 ribbon(vec2 p, float n, float height, float tilt, float width, vec3 body, vec3 sheen) {
    float a = seedPhase(n), b = seedPhase(n + 17.0), c = seedPhase(n + 31.0);
    vec2 q = rotate(p, tilt);
    float t = uTime * 0.16;
    float x = q.x * (1.05 + 0.17 * n) + t * (0.20 + 0.05 * n);

    float center = height
        + 0.115 * sin(x * 0.83 + a + t * 0.31)
        + 0.070 * sin(x * 1.61 - b + t * 0.23)
        + 0.032 * sin(x * 3.07 + c - t * 0.37)
        + 0.090 * sin(x * 0.29 + b * 0.5 + t * 0.11);
    float turn = x * 0.74 + c + t * 0.19 + 0.9 * sin(x * 0.41 - t * 0.13 + a);
    float face = sin(turn);
    float spread = width * (0.16 + 0.84 * abs(face));

    float u = (q.y - center) / spread;
    float sheet = exp(-pow(abs(u), 3.2) * 1.2);
    if (sheet < 0.002) return vec3(0.0);

    // Folds running along the ribbon; they bunch together as it narrows.
    float fold = u * 4.4 + 1.7 * sin(x * 0.9 + u * 1.4 + a) + turn * 1.6;
    float pleat = 0.5 + 0.5 * sin(fold);
    float fine = 0.5 + 0.5 * sin(fold * 2.7 + x * 0.8 + 1.3 * sin(u * 2.1 - t * 0.4));
    float silk = 0.14 + 0.62 * pleat * pleat * pleat + 0.34 * fine * fine * fine;

    // One edge catches the light.
    float rim = exp(-pow((abs(u) - 0.86) * 6.5, 2.0)) * smoothstep(-0.2, 0.9, u * face);
    float facing = 0.30 + 0.70 * face * face;

    vec3 tint = mix(body, sheen, 0.25 + 0.45 * pleat * facing);
    return tint * sheet * silk * facing + sheen * rim * 0.95 * facing * sheet;
}

vec3 scene(vec2 p) {
    float presence = 0.30 + 1.75 * uIntensity;

    vec3 light = vec3(0.0);
    light += ribbon(p, 1.0,  0.36,  0.10, 0.150, uPalette[1], uPalette[2]) * 1.00;
    light += ribbon(p, 2.0, -0.30, -0.13, 0.185, uPalette[1], uPalette[2]) * 0.90;
    light += ribbon(p, 3.0,  0.02,  0.05, 0.115, uPalette[2], uPalette[3]) * 0.62;
    light += ribbon(p, 4.0, -0.72,  0.17, 0.140, uPalette[1], uPalette[3]) * 0.60;
    light += ribbon(p, 5.0,  0.86, -0.08, 0.130, uPalette[1], uPalette[2]) * 0.80;

    // Very faint interference of three broad wave fronts behind everything.
    float t = uTime * 0.05;
    float w = sin(dot(p, vec2(2.1, 1.3)) + t) + sin(dot(p, vec2(-1.4, 2.4)) - t * 0.8)
            + sin(dot(p, vec2(0.6, -3.0)) + t * 0.6);
    vec3 depth = uPalette[0] * 0.55 + uPalette[1] * 0.030 * smoothstep(0.2, 2.8, w) * presence;

    return depth + light * presence * 0.46;
}
