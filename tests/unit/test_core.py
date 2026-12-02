"""State machine, transitions, hotkey text and quality control."""

import pytest

from deep_focus.core import hotkey_text
from deep_focus.core.hotkey_text import HotkeyError, parse
from deep_focus.core.state import FocusState as S
from deep_focus.core.state import InvalidTransition, StateMachine
from deep_focus.core.transitions import Animated, ease_in_out, split_dim
from deep_focus.rendering.quality import LEVELS, QualityGovernor, next_deadline


class TestStateMachine:
    def test_full_cycle_reports_every_change(self):
        seen = []
        machine = StateMachine(lambda old, new: seen.append((old, new)))
        for state in (S.ENTERING, S.ACTIVE, S.EXITING, S.DISABLED):
            machine.to(state)
        assert [new for _, new in seen] == [S.ENTERING, S.ACTIVE, S.EXITING, S.DISABLED]

    def test_toggle_mid_transition_reverses(self):
        machine = StateMachine()
        machine.to(S.ENTERING)
        machine.to(S.EXITING)
        machine.to(S.ENTERING)
        assert machine.engaged

    @pytest.mark.parametrize("target", [S.ACTIVE, S.EXITING])
    def test_illegal_from_disabled(self, target):
        with pytest.raises(InvalidTransition):
            StateMachine().to(target)

    def test_repeating_a_state_is_ignored(self):
        seen = []
        machine = StateMachine(lambda *a: seen.append(a))
        machine.to(S.DISABLED)
        assert seen == []

    def test_error_is_reachable_from_anywhere_and_only_clears_to_disabled(self):
        for path in ([], [S.ENTERING], [S.ENTERING, S.ACTIVE], [S.ENTERING, S.EXITING]):
            machine = StateMachine()
            for state in path:
                machine.to(state)
            machine.to(S.ERROR)
            assert not machine.can(S.ENTERING) and not machine.engaged
            machine.to(S.DISABLED)

    def test_overlays_visible_covers_the_exit_transition(self):
        machine = StateMachine()
        machine.to(S.ENTERING)
        machine.to(S.EXITING)
        assert machine.overlays_visible and not machine.engaged


class TestEasing:
    def test_endpoints_and_clamping(self):
        assert [ease_in_out(t) for t in (-1, 0, 1, 2)] == pytest.approx([0, 0, 1, 1])
        assert ease_in_out(0.5) == pytest.approx(0.5)

    def test_monotonic(self):
        values = [ease_in_out(i / 100) for i in range(101)]
        assert values == sorted(values)


class TestAnimated:
    def test_reaches_target(self):
        a = Animated(0)
        a.animate_to(1, now=10, duration=0.8)
        assert a.value(10) == pytest.approx(0)
        assert 0 < a.value(10.4) < 1 and a.running(10.4)
        assert a.value(10.8) == 1 and not a.running(10.8)

    def test_reversal_starts_where_it_is(self):
        a = Animated(0)
        a.animate_to(1, 0, 1)
        middle = a.value(0.6)
        a.animate_to(0, 0.6, 1)
        assert a.value(0.6) == pytest.approx(middle)
        assert a.value(1.6) == 0

    def test_same_target_does_not_restart(self):
        a = Animated(0)
        a.animate_to(1, 0, 1)
        a.animate_to(1, 0.9, 1)
        assert a.value(1.0) == 1

    def test_zero_duration_jumps(self):
        a = Animated(0)
        a.animate_to(1, 5, 0)
        assert a.value(5) == 1 and not a.running(5)

    def test_set_cancels(self):
        a = Animated(0)
        a.animate_to(1, 0, 1)
        a.set(0.25)
        assert a.value(0.5) == 0.25


class TestSplitDim:
    @pytest.mark.parametrize("dim", [0.0, 0.3, 0.85, 0.99])
    @pytest.mark.parametrize("share", [0.0, 0.1, 0.5, 0.9, 1.0])
    def test_background_is_constant_for_any_share(self, dim, share):
        front, back = split_dim(dim, share)
        assert (1 - front) * (1 - back) == pytest.approx(1 - dim, abs=1e-6)

    def test_endpoints_use_one_layer(self):
        assert split_dim(0.85, 1.0) == (0.85, 0.0)
        assert split_dim(0.85, 0.0) == (0.0, 0.85)

    def test_fully_opaque_still_blends(self):
        front, back = split_dim(1.0, 0.5)
        assert 0 < front < 1 and 0 < back < 1
        assert (1 - front) * (1 - back) <= 1 / 255 + 1e-9

    def test_out_of_range_input(self):
        assert split_dim(5, 1) == (1.0, 0.0)
        assert split_dim(-1, 0.5) == (0.0, 0.0)


class TestHotkeys:
    @pytest.mark.parametrize(
        ("text", "modifiers", "key", "canonical"),
        [
            ("Ctrl+Alt+F", 0x3, 0x46, "Ctrl+Alt+F"),
            ("alt + ctrl + f", 0x3, 0x46, "Ctrl+Alt+F"),
            ("Ctrl+Alt+Escape", 0x3, 0x1B, "Ctrl+Alt+Escape"),
            ("ctrl+alt+esc", 0x3, 0x1B, "Ctrl+Alt+Escape"),
            ("Win+Shift+F12", 0xC, 0x7B, "Shift+Win+F12"),
            ("Ctrl+Num+", 0x2, 0x6B, "Ctrl+Num+"),
            ("Ctrl+Num5", 0x2, 0x65, "Ctrl+Num5"),
            ("F13", 0, 0x7C, "F13"),
            ("Ctrl+`", 0x2, 0xC0, "Ctrl+`"),
        ],
    )
    def test_valid(self, text, modifiers, key, canonical):
        hotkey = parse(text)
        assert (hotkey.modifiers, hotkey.key) == (modifiers, key)
        assert str(hotkey) == canonical
        assert parse(str(hotkey)) == hotkey

    @pytest.mark.parametrize(
        "text", ["", "   ", "Ctrl+Alt", "F", "Shift+A", "Ctrl+A+B", "Ctrl+Wat", "+", "Ctrl+"]
    )
    def test_rejected(self, text):
        with pytest.raises(HotkeyError):
            parse(text)

    def test_every_key_name_round_trips(self):
        for code in (*range(0x41, 0x5B), *range(0x70, 0x88), 0x25, 0xBB, 0x6B):
            name = hotkey_text.key_name(code)
            assert parse(f"Ctrl+{name}").key == code

    def test_unknown_virtual_key(self):
        assert hotkey_text.key_name(0x11) is None  # Ctrl by itself


class TestPacing:
    def test_on_time(self):
        assert next_deadline(10.0, 10.002, 0.1) == pytest.approx(10.1)

    def test_stall_skips_frames_and_keeps_the_grid(self):
        assert next_deadline(10.0, 12.03, 0.1) == pytest.approx(12.1)

    def test_never_in_the_past(self):
        for now in (10.0, 10.099, 10.1, 10.5, 99.0):
            assert next_deadline(10.0, now, 0.1) > now - 1e-6

    def test_no_burst_after_a_stall(self):
        now, deadline, frames = 5.0, 0.0, 0  # five seconds behind
        while now < 6.0:
            frames += 1
            deadline = next_deadline(deadline, now + 0.001, 1 / 30)
            now = deadline
        assert frames <= 31


class TestQuality:
    def run(self, governor, seconds, gpu, late=False, fps=30):
        for _ in range(int(seconds * fps)):
            governor.update(gpu, 1 / fps, late)

    def test_light_load_keeps_full_quality(self):
        governor = QualityGovernor()
        self.run(governor, 60, gpu=0.0005)
        assert governor.factor == 1.0

    def test_sustained_load_steps_down_to_the_floor(self):
        governor = QualityGovernor()
        self.run(governor, 2.5, gpu=0.02)
        assert governor.level == 1
        self.run(governor, 60, gpu=0.02)
        assert governor.factor == LEVELS[-1]

    def test_a_brief_spike_is_ignored(self):
        governor = QualityGovernor()
        self.run(governor, 1.0, gpu=0.03)
        self.run(governor, 5.0, gpu=0.0005)
        assert governor.level == 0

    def test_late_frames_count_as_load(self):
        governor = QualityGovernor()
        self.run(governor, 6, gpu=0.0001, late=True)
        assert governor.level >= 1

    def test_recovers_slowly(self):
        governor = QualityGovernor(level=2)
        self.run(governor, 10, gpu=0.0005)
        assert governor.level == 2
        self.run(governor, 8, gpu=0.0005)
        assert governor.level == 1

    def test_moderate_load_holds_steady(self):
        governor = QualityGovernor(level=2)
        self.run(governor, 120, gpu=0.2 / 30)
        assert governor.level == 2
