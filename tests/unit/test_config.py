import json
import os

import pytest

from deep_focus.config.models import CONFIG_VERSION, Config, MonitorOverride
from deep_focus.config.storage import ConfigStore
from deep_focus.core.planner import Environment, InputPolicy, Tracking


@pytest.fixture
def store(tmp_path):
    return ConfigStore(tmp_path / "nested" / "config.json")


class TestDefaults:
    def test_documented_defaults(self):
        c = Config()
        assert c.focus.environment is Environment.DEEP
        assert c.focus.tracking is Tracking.DYNAMIC
        assert c.focus.background_opacity == 0.85
        assert c.focus.transition_ms == 800
        assert c.focus.ambient_input_policy is InputPolicy.PROTECTED
        assert (c.animation.name, c.animation.palette) == ("deep_space", "midnight")
        assert (c.animation.speed, c.animation.brightness) == (0.35, 0.25)
        assert c.animation.intensity == 0.40 and c.animation.continuous
        assert (c.performance.target_fps, c.performance.resolution_scale) == (30, 0.75)
        assert c.hotkeys.toggle == "Ctrl+Alt+F"
        assert c.hotkeys.emergency_exit == "Ctrl+Alt+Escape"
        assert not c.general.launch_at_startup

    def test_instances_do_not_share_state(self):
        Config().monitors.excluded.append("x")
        assert Config().monitors.excluded == []


class TestValidation:
    def test_round_trip(self):
        c = Config()
        c.focus.environment = Environment.SOFT
        c.monitors.excluded = ["a"]
        c.monitors.overrides = {
            "b": MonitorOverride("nebula", 0.5),
            "c": MonitorOverride(None, 0.1),
        }
        loaded, problems = Config.from_dict(json.loads(json.dumps(c.to_dict())))
        assert loaded == c and problems == []

    @pytest.mark.parametrize("root", [None, [], "text", 5])
    def test_wrong_root(self, root):
        config, problems = Config.from_dict(root)
        assert config == Config() and problems

    def test_one_bad_value_does_not_affect_the_rest(self):
        config, problems = Config.from_dict(
            {"focus": {"environment": "nonsense", "transition_ms": 400}, "future": {"x": 1}}
        )
        assert config.focus.environment is Environment.DEEP
        assert config.focus.transition_ms == 400
        assert len(problems) == 1 and "environment" in problems[0]

    @pytest.mark.parametrize(("value", "expected"), [(-3, 0.0), (7, 1.0), (0.5, 0.5), (1, 1.0)])
    def test_numbers_are_clamped(self, value, expected):
        config, _ = Config.from_dict({"focus": {"background_opacity": value}})
        assert config.focus.background_opacity == expected

    @pytest.mark.parametrize("value", ["0.5", None, True, float("nan"), float("inf"), []])
    def test_non_numbers_fall_back(self, value):
        config, problems = Config.from_dict({"focus": {"background_opacity": value}})
        assert config.focus.background_opacity == 0.85 and problems

    def test_fps_must_be_offered(self):
        assert (
            Config.from_dict({"performance": {"target_fps": 60}})[0].performance.target_fps == 60
        )
        config, problems = Config.from_dict({"performance": {"target_fps": 144}})
        assert config.performance.target_fps == 30 and problems

    def test_booleans_are_strict(self):
        config, problems = Config.from_dict({"general": {"launch_at_startup": 1}})
        assert config.general.launch_at_startup is False and problems

    def test_integers_stay_integers(self):
        config, _ = Config.from_dict({"focus": {"transition_ms": 412.7}})
        assert config.focus.transition_ms == 412

    def test_section_of_wrong_type(self):
        config, problems = Config.from_dict({"focus": 3, "animation": {"name": "waves"}})
        assert config.focus == Config().focus and config.animation.name == "waves" and problems

    def test_monitor_entries(self):
        config, problems = Config.from_dict(
            {
                "monitors": {
                    "excluded": ["a", "a", "b"],
                    "overrides": {
                        "x": {"animation": "nebula", "brightness": 9},
                        "y": {"brightness": True},
                        "z": "bad",
                    },
                }
            }
        )
        assert config.monitors.excluded == ["a", "b"]
        assert config.monitors.overrides == {"x": MonitorOverride("nebula", 1.0)}
        assert len(problems) == 1

    def test_bad_excluded_list(self):
        config, problems = Config.from_dict({"monitors": {"excluded": [1, 2]}})
        assert config.monitors.excluded == [] and problems


class TestStorage:
    def test_missing_file(self, store):
        assert store.load() == Config()

    def test_save_and_load(self, store):
        c = Config()
        c.animation.name = "waves"
        store.save(c)
        assert store.load() == c
        assert json.loads(store.path.read_text())["config_version"] == CONFIG_VERSION

    def test_no_temporary_files_remain(self, store):
        store.save(Config())
        store.save(Config())
        assert [p.name for p in store.path.parent.iterdir()] == ["config.json"]

    @pytest.mark.parametrize("content", ["", "{", "not json", "\x00\x01"])
    def test_corrupt_file_is_set_aside(self, store, content):
        store.path.parent.mkdir(parents=True)
        store.path.write_text(content)
        assert store.load() == Config()
        assert store.path.with_suffix(".invalid.json").read_text() == content

    def test_failed_write_keeps_the_old_file(self, store, monkeypatch):
        good = Config()
        good.animation.name = "nebula"
        store.save(good)

        def fail(*_):
            raise OSError("disk full")

        monkeypatch.setattr(os, "replace", fail)
        with pytest.raises(OSError, match="disk full"):
            store.save(Config())
        monkeypatch.undo()
        assert store.load() == good
        assert [p.name for p in store.path.parent.iterdir()] == ["config.json"]
