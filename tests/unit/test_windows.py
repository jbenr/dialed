"""Window classification and grouping, with native calls mocked."""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("needs Windows", allow_module_level=True)

from deep_focus.geometry import Rect
from deep_focus.platform.windows import api, windows
from deep_focus.platform.windows.windows import OWN_PID, WindowInfo, is_related

CAPTIONED = api.WS_CAPTION


def info(hwnd, root=None, pid=100, tid=1, cls="App", style=CAPTIONED, ex=0):
    return WindowInfo(hwnd, root or hwnd, pid, tid, cls, Rect(0, 0, 100, 100), style, ex)


APP = info(1)


class TestTransient:
    def test_ordinary_window(self):
        assert not APP.transient

    def test_menu(self):
        assert info(2, cls="#32768", style=api.WS_POPUP).transient

    def test_tool_window(self):
        assert info(2, ex=api.WS_EX_TOOLWINDOW).transient

    def test_borderless_popup(self):
        assert info(2, style=api.WS_POPUP).transient

    def test_app_window_flag_wins(self):
        assert not info(2, style=api.WS_POPUP, ex=api.WS_EX_APPWINDOW).transient


class TestGrouping:
    def test_owned_dialog(self):
        assert is_related(APP, info(2, root=1))

    def test_owned_dialog_from_another_process(self):
        """File pickers and credential prompts may run out of process."""
        assert is_related(APP, info(2, root=1, pid=999))

    def test_second_window_of_the_same_process(self):
        assert not is_related(APP, info(2))

    def test_unowned_menu_of_the_same_process(self):
        assert is_related(APP, info(2, cls="#32768", style=api.WS_POPUP))

    def test_popup_owned_by_the_other_window_of_the_process(self):
        assert not is_related(APP, info(3, root=2, style=api.WS_POPUP))

    def test_popup_of_an_unrelated_process(self):
        assert not is_related(APP, info(2, pid=7, style=api.WS_POPUP))

    def test_popup_of_a_hosted_process(self):
        """UWP content runs in a different process than its frame."""
        assert is_related(APP, info(2, pid=7, style=api.WS_POPUP), {100, 7})

    @pytest.mark.parametrize("cls", ["Shell_TrayWnd", "Progman", "WorkerW"])
    def test_shell_surfaces_never_belong_to_explorer(self, cls):
        explorer = info(1, cls="CabinetWClass", tid=5)
        assert not is_related(explorer, info(2, cls=cls, tid=5, style=api.WS_POPUP))

    def test_explorer_popups_need_the_same_thread(self):
        explorer = info(1, cls="CabinetWClass", tid=5)
        menu = {"cls": "#32768", "style": api.WS_POPUP}
        assert is_related(explorer, info(2, tid=5, **menu))
        assert not is_related(explorer, info(3, tid=6, **menu))

    def test_glow_strips_are_not_lit(self):
        strip = Rect(0, 0, 900, 9)
        glow = WindowInfo(2, 1, 100, 1, "Glow", strip, api.WS_POPUP, api.WS_EX_LAYERED)
        assert glow.decoration and not is_related(APP, glow)

    def test_click_through_layers_are_not_lit(self):
        layer = info(2, root=1, ex=api.WS_EX_LAYERED | api.WS_EX_TRANSPARENT)
        assert not is_related(APP, layer)

    def test_layered_dialogs_are_lit(self):
        assert is_related(APP, info(2, root=1, ex=api.WS_EX_LAYERED))

    def test_a_layered_application_is_still_its_own_target(self):
        app = info(1, ex=api.WS_EX_LAYERED | api.WS_EX_TRANSPARENT)
        assert is_related(app, app)


class TestCovering:
    def test_ordinary_application_covers(self):
        assert windows.is_opaque_application(info(2))

    @pytest.mark.parametrize(
        "other",
        [
            info(2, ex=api.WS_EX_LAYERED),
            info(2, cls="Shell_TrayWnd"),
            info(2, style=api.WS_POPUP),
            info(2, pid=OWN_PID),
        ],
    )
    def test_overlays_shell_popups_and_own_windows_do_not(self, other):
        assert not windows.is_opaque_application(other)


@pytest.fixture
def desktop(monkeypatch):
    """A fake desktop: {hwnd: dict(owner, visible, iconic, rect)}."""
    table: dict[int, dict] = {}
    monkeypatch.setattr(api, "GetAncestor", lambda h, _f: h if h in table else 0)
    monkeypatch.setattr(api, "GetWindow", lambda h, _c: table[h].get("owner"))
    monkeypatch.setattr(api, "IsWindowVisible", lambda h: table[h].get("visible", True))
    monkeypatch.setattr(api, "IsIconic", lambda h: table[h].get("iconic", False))
    monkeypatch.setattr(
        windows, "window_bounds", lambda h: table[h].get("rect", Rect(0, 0, 10, 10))
    )
    return table


class TestResolve:
    def test_plain_window(self, desktop):
        desktop[1] = {}
        assert windows.resolve_app_window(1) == 1

    def test_dialog_chain(self, desktop):
        desktop.update({1: {}, 2: {"owner": 1}, 3: {"owner": 2}})
        assert windows.resolve_app_window(3) == 1

    @pytest.mark.parametrize(
        "owner", [{"visible": False}, {"rect": Rect(0, 0, 0, 0)}, {"iconic": True}]
    )
    def test_hidden_owner_is_not_the_application(self, desktop, owner):
        desktop.update({1: owner, 2: {"owner": 1}})
        assert windows.resolve_app_window(2) == 2

    def test_cyclic_owners_terminate(self, desktop):
        desktop.update({1: {"owner": 2}, 2: {"owner": 1}})
        assert windows.resolve_app_window(1) in (1, 2)


class TestFocusable:
    @pytest.fixture(autouse=True)
    def shown(self, monkeypatch):
        self.infos = {}
        monkeypatch.setattr(windows, "is_alive", lambda h: h in self.infos)
        monkeypatch.setattr(windows, "is_shown", lambda h: True)
        monkeypatch.setattr(windows, "describe", lambda h: self.infos[h])
        monkeypatch.setattr(api, "GetAncestor", lambda h, _f: h)

    def add(self, item):
        self.infos[item.hwnd] = item
        return item.hwnd

    def test_application(self):
        assert windows.focusable_window(self.add(APP)) is APP

    @pytest.mark.parametrize("hwnd", [None, 0, 12345])
    def test_nothing(self, hwnd):
        assert windows.focusable_window(hwnd) is None

    def test_own_window(self):
        assert windows.focusable_window(self.add(info(2, pid=OWN_PID))) is None

    @pytest.mark.parametrize("cls", ["Progman", "Shell_TrayWnd", "XamlExplorerHostIslandWindow"])
    def test_shell(self, cls):
        assert windows.focusable_window(self.add(info(2, cls=cls))) is None

    def test_dialog_counts_through_its_owner(self):
        self.add(APP)
        dialog = info(2, root=1, style=api.WS_POPUP)
        assert windows.focusable_window(self.add(dialog)) is dialog

    def test_borderless_application(self):
        game = info(2, style=api.WS_POPUP)
        assert windows.focusable_window(self.add(game)) is game

    def test_never_activating_popup(self):
        popup = info(2, style=api.WS_POPUP, ex=api.WS_EX_NOACTIVATE)
        assert windows.focusable_window(self.add(popup)) is None
