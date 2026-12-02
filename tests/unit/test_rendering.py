"""Registry, palettes and the scene coordinate system (no GPU needed)."""

import pytest
from test_geometry import DESK, LEFT, MAIN, TALL

from deep_focus.config.models import PURE_BLACK
from deep_focus.geometry import virtual_bounds
from deep_focus.rendering import palettes
from deep_focus.rendering.registry import BLACK, SHADER_DIR, Registry, parse
from deep_focus.rendering.uniforms import UNIT, Look, view_for

SOURCE = "// @name Test One\n// @order 5\nvec3 scene(vec2 p) { return vec3(0.0); }\n"


class TestRegistry:
    def test_builtin_animations_in_order(self):
        ids = [a.id for a in Registry.discover([SHADER_DIR]).animations]
        assert ids == ["deep_space", "waves", "nebula", "liquid", "particles", PURE_BLACK]

    def test_dropping_in_a_file_is_enough(self, tmp_path):
        (tmp_path / "my_shader.frag").write_text(SOURCE)
        registry = Registry.discover([SHADER_DIR, tmp_path])
        assert registry.get("my_shader").name == "Test One"
        assert registry.animations[0].id == "my_shader"  # order 5

    def test_unusable_files_are_skipped(self, tmp_path):
        (tmp_path / "broken.frag").write_text("no scene here")
        (tmp_path / "Bad Name.frag").write_text(SOURCE)
        (tmp_path / "scale.frag").write_text("// @scale 9\n" + SOURCE)
        (tmp_path / "order.frag").write_text("// @order soon\nvec3 scene(vec2 p) {}")
        assert [a.id for a in Registry.discover([tmp_path]).animations] == [PURE_BLACK]

    def test_missing_folder(self, tmp_path):
        assert Registry.discover([tmp_path / "absent"]).animations == (BLACK,)

    def test_unknown_id_falls_back(self):
        registry = Registry.discover([SHADER_DIR])
        assert registry.get("gone").id == "deep_space"
        assert registry.get(None).id == "deep_space"
        assert Registry([]).get("deep_space") is BLACK

    def test_cycling_visits_everything_once(self):
        registry = Registry.discover([SHADER_DIR])
        seen, current = [], "deep_space"
        for _ in registry.animations:
            seen.append(current)
            current = registry.after(current)
        assert current == "deep_space" and len(set(seen)) == len(registry.animations)

    def test_pure_black_is_never_rendered(self):
        assert BLACK.is_black and BLACK.source is None


class TestParsing:
    def test_metadata(self):
        a = parse(
            "x", "// @name A B\n// @scale 0.5\n// @backdrop 0.25\n"
            "vec4 backdrop(vec2 p) {}\nvec3 scene(vec2 p) {}"
        )  # fmt: skip
        assert (a.name, a.scale, a.backdrop, a.order) == ("A B", 0.5, 0.25, 500)
        assert a.backdrop_every == 1

    def test_name_defaults_to_file_name(self):
        assert parse("quiet_rain", "vec3 scene(vec2 p) {}").name == "Quiet Rain"

    @pytest.mark.parametrize(
        "source",
        ["", "// @backdrop 0.5\nvec3 scene(vec2 p) {}", "// @scale 0\nvec3 scene(vec2 p) {}"],
    )
    def test_rejected(self, source):
        with pytest.raises(ValueError):
            parse("x", source)


class TestPalettes:
    @pytest.mark.parametrize("palette", palettes.PALETTES.values(), ids=lambda p: p.id)
    def test_linear_components(self, palette):
        values = palette.linear
        assert len(values) == 15 and all(0 <= v <= 1 for v in values)
        brightness = [sum(values[i : i + 3]) for i in range(0, 15, 3)]
        assert brightness == sorted(brightness), "void to highlight"
        assert brightness[0] < 0.02, "the void must be nearly black"

    def test_unknown_palette(self):
        assert palettes.get("gone").id == "midnight"


class TestViews:
    def test_continuous_edges_meet(self):
        desktop = virtual_bounds(DESK)
        left, main, tall = (view_for(m.bounds, desktop, m.id, True) for m in (LEFT, MAIN, TALL))
        assert left.origin[0] + left.extent[0] == pytest.approx(main.origin[0])
        assert main.origin[0] + main.extent[0] == pytest.approx(tall.origin[0])
        # y points up: LEFT's top edge is 212 px below MAIN's.
        main_top = main.origin[1] + main.extent[1]
        left_top = left.origin[1] + left.extent[1]
        assert (main_top - left_top) * UNIT == pytest.approx(212)
        assert left.seed == main.seed == tall.seed

    def test_continuous_is_centred_on_the_virtual_desktop(self):
        desktop = virtual_bounds(DESK)
        view = view_for(desktop, desktop, "all", True)
        assert view.origin == pytest.approx((-view.extent[0] / 2, -view.extent[1] / 2))

    def test_independent_is_centred_and_seeded_per_monitor(self):
        desktop = virtual_bounds(DESK)
        a, b = (view_for(m.bounds, desktop, m.id, False) for m in (LEFT, TALL))
        assert a.origin == pytest.approx((-a.extent[0] / 2, -a.extent[1] / 2))
        assert a.seed != b.seed
        assert a.seed == view_for(LEFT.bounds, desktop, LEFT.id, False).seed, "deterministic"

    def test_scene_scale_is_the_same_everywhere(self):
        desktop = virtual_bounds(DESK)
        for m in DESK:
            view = view_for(m.bounds, desktop, m.id, True)
            assert view.extent[0] / m.bounds.width == pytest.approx(1 / UNIT)
            assert view.extent[1] / m.bounds.height == pytest.approx(1 / UNIT)


class TestLook:
    def test_converges_and_then_reports_done(self):
        look = Look(0.35, 0.25, 0.4, (0.0,) * 15)
        target = Look(1.0, 0.8, 0.1, (0.5,) * 15)
        frames = 0
        while look.approach(target, 0.25):
            frames += 1
            assert frames < 200
        assert look == target

    def test_already_there(self):
        assert not Look().approach(Look(), 0.2)
