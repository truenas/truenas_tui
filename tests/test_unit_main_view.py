"""
Unit tests for truenas_tui/tui/main_view.py.

Tests patch signal.signal, curses functions, and colour pair calls so that no
real terminal is required.
"""

import curses
import signal
from unittest.mock import patch

import pytest

from main_view_helpers import make_plugin, make_session, make_view, run_with_patches
from truenas_tui.tui import HardExit


@pytest.fixture(autouse=True)
def patch_curses_acs(monkeypatch):
    """curses.ACS_* constants are only available after curses.initscr(); mock them."""
    monkeypatch.setattr(curses, "ACS_VLINE", 0, raising=False)


def test_draw_header_shows_hostname(stdscr):
    session = make_session(hostname="bobnas")
    view = make_view(stdscr, session, [])
    with (
        patch("curses.color_pair", return_value=0),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view._draw_header(24, 80)
    # addstr should have been called and include hostname
    calls = stdscr.addstr.call_args_list
    found = False
    for c in calls:
        if "bobnas" in str(c):
            found = True
            break
    assert found


def test_draw_header_shows_server(stdscr):
    session = make_session(server="10.0.0.1")
    view = make_view(stdscr, session, [])
    with (
        patch("curses.color_pair", return_value=0),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view._draw_header(24, 80)
    calls = stdscr.addstr.call_args_list
    found = False
    for c in calls:
        if "10.0.0.1" in str(c):
            found = True
            break
    assert found


def test_draw_header_local_mode(stdscr):
    session = make_session(server=None)
    view = make_view(stdscr, session, [])
    with (
        patch("curses.color_pair", return_value=0),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view._draw_header(24, 80)
    calls = stdscr.addstr.call_args_list
    found = False
    for c in calls:
        if "local" in str(c):
            found = True
            break
    assert found


def test_draw_header_root_warning(stdscr):
    session = make_session(username="root")
    view = make_view(stdscr, session, [])
    with (
        patch("curses.color_pair", return_value=0),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view._draw_header(24, 80)
    # root warning should appear
    all_calls_str = str(stdscr.addstr.call_args_list)
    assert "WARNING" in all_calls_str or "root" in all_calls_str


def test_draw_footer_shows_plugin_count(stdscr):
    session = make_session()
    plugins = []
    for i in range(8):
        plugins.append(make_plugin(f"Plugin {i}"))
    view = make_view(stdscr, session, plugins, menu_mode=True)
    with patch("truenas_tui.tui.main_view.pair", return_value=0):
        view._draw_footer(24, 80)
    calls = stdscr.addstr.call_args_list
    found = False
    for c in calls:
        if "1-8" in str(c):
            found = True
            break
    assert found


def test_draw_footer_info_mode_hints(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    view._info_mode = True
    with patch("truenas_tui.tui.main_view.pair", return_value=0):
        view._draw_footer(24, 80)
    calls_str = str(stdscr.addstr.call_args_list)
    assert "Refresh" in calls_str or "refresh" in calls_str.lower()


def test_draw_footer_desc_mode_hints(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    view._info_mode = False
    with patch("truenas_tui.tui.main_view.pair", return_value=0):
        view._draw_footer(24, 80)
    calls_str = str(stdscr.addstr.call_args_list)
    # Desc mode shows Esc hint
    assert "Esc" in calls_str or "Info" in calls_str


def test_q_exits(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    stdscr.getch.side_effect = [ord("q")]

    with (
        patch("curses.curs_set"),
        patch("curses.color_pair", return_value=0),
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()  # should return without raising


def test_Q_exits(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    stdscr.getch.side_effect = [ord("Q")]

    with (
        patch("curses.curs_set"),
        patch("curses.color_pair", return_value=0),
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()


def test_ctrl_d_raises_hard_exit(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    stdscr.getch.side_effect = [4]  # Ctrl+D

    with (
        patch("curses.curs_set"),
        patch("curses.color_pair", return_value=0),
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        with pytest.raises(HardExit):
            view.run()


def test_number_key_activates_plugin(stdscr):
    session = make_session()
    plugin = make_plugin()
    view = make_view(stdscr, session, [plugin], menu_mode=True)
    # '1' and Enter activate the first plugin, then 'q' quits
    stdscr.getch.side_effect = [ord("1"), ord("\n"), ord("q")]

    with (
        patch("curses.curs_set"),
        patch("curses.color_pair", return_value=0),
        patch("curses.doupdate"),
        patch("curses.flushinp"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()

    plugin.run.assert_called_once_with(stdscr, session)


def test_number_key_out_of_range(stdscr):
    session = make_session()
    plugin = make_plugin()
    view = make_view(stdscr, session, [plugin])
    # '9' when only 1 plugin → no activation, then 'q'
    stdscr.getch.side_effect = [ord("9"), ord("q")]

    with (
        patch("curses.curs_set"),
        patch("curses.color_pair", return_value=0),
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()

    plugin.run.assert_not_called()


def test_up_down_navigation(stdscr):
    session = make_session()
    p1 = make_plugin("Plugin 1")
    p2 = make_plugin("Plugin 2")
    view = make_view(stdscr, session, [p1, p2])
    assert view.selected == 0

    stdscr.getch.side_effect = [curses.KEY_DOWN, ord("q")]

    with (
        patch("curses.curs_set"),
        patch("curses.color_pair", return_value=0),
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()

    assert view.selected == 1


def test_up_at_top_stays(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    assert view.selected == 0

    stdscr.getch.side_effect = [curses.KEY_UP, ord("q")]

    with (
        patch("curses.curs_set"),
        patch("curses.color_pair", return_value=0),
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()

    assert view.selected == 0  # stayed


def test_esc_switches_to_info_mode(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    view._info_mode = False  # start in desc mode

    stdscr.getch.side_effect = [27, ord("q")]  # Esc → info mode, q → quit

    with (
        patch("curses.curs_set"),
        patch("curses.color_pair", return_value=0),
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()

    assert view._info_mode is True


def test_r_key_refreshes_system_info(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    view._info_mode = False
    view._info_next_refresh = float("inf")

    stdscr.getch.side_effect = [ord("r"), ord("q")]

    with (
        patch("curses.curs_set"),
        patch("curses.color_pair", return_value=0),
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()

    session.call.assert_called_with("system.info")


def test_enter_activates_selected(stdscr):
    session = make_session()
    plugin = make_plugin()
    view = make_view(stdscr, session, [plugin])

    stdscr.getch.side_effect = [ord("\n"), ord("q")]

    with (
        patch("curses.curs_set"),
        patch("curses.color_pair", return_value=0),
        patch("curses.doupdate"),
        patch("curses.flushinp"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()

    plugin.run.assert_called_once_with(stdscr, session)


def test_plugin_run_exception_shows_dialog(stdscr):
    session = make_session()
    plugin = make_plugin()
    plugin.run.side_effect = Exception("Something broke")
    view = make_view(stdscr, session, [plugin])

    stdscr.getch.side_effect = [ord("\n"), ord("q")]

    with (
        patch("curses.curs_set"),
        patch("curses.color_pair", return_value=0),
        patch("curses.doupdate"),
        patch("curses.flushinp"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
        patch("truenas_tui.tui.main_view.message_dialog") as mock_msg,
    ):
        view.run()

    mock_msg.assert_called_once()


def test_down_navigation_switches_to_desc_mode(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [make_plugin(), make_plugin()])
    view._info_mode = True

    stdscr.getch.side_effect = [curses.KEY_DOWN, ord("q")]

    with (
        patch("curses.curs_set"),
        patch("curses.color_pair", return_value=0),
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()

    assert view._info_mode is False


def _menu_view(stdscr, count):
    session = make_session()
    plugins = [make_plugin(f"Item {i}") for i in range(count)]
    return make_view(stdscr, session, plugins, menu_mode=True), session, plugins


def test_two_digit_number_activates_plugin(stdscr):
    view, session, plugins = _menu_view(stdscr, 12)
    stdscr.getch.side_effect = [ord("1"), ord("1"), ord("\n"), ord("q")]
    run_with_patches(view, stdscr)
    plugins[10].run.assert_called_once_with(stdscr, session)


@pytest.mark.parametrize("number", ["0", "3"])
def test_number_not_in_menu_is_ignored(stdscr, number):
    view, _, plugins = _menu_view(stdscr, 2)
    stdscr.getch.side_effect = [ord(number), ord("\n"), ord("q")]
    run_with_patches(view, stdscr)
    for plugin in plugins:
        plugin.run.assert_not_called()


def test_backspace_corrects_the_number(stdscr):
    view, session, plugins = _menu_view(stdscr, 3)
    stdscr.getch.side_effect = [ord("3"), 127, ord("2"), ord("\n"), ord("q")]
    run_with_patches(view, stdscr)
    plugins[1].run.assert_called_once_with(stdscr, session)
    plugins[2].run.assert_not_called()


def test_digit_alone_does_not_activate(stdscr):
    view, _, plugins = _menu_view(stdscr, 3)
    stdscr.getch.side_effect = [ord("2"), ord("q")]
    run_with_patches(view, stdscr)
    plugins[1].run.assert_not_called()


def _header_text(view, stdscr):
    stdscr.addstr.reset_mock()
    with patch("truenas_tui.tui.main_view.pair", return_value=0):
        view._draw_header(24, 100)
    return [c.args[2] for c in stdscr.addstr.call_args_list]


def test_header_shows_web_ui_urls(stdscr):
    view = make_view(stdscr, make_session(), [make_plugin()])
    urls = ["https://10.0.0.5", "http://10.0.0.5"]
    with patch("truenas_tui.tui.main_view.ui_urls", return_value=urls):
        view._refresh_urls()
    assert any(
        "https://10.0.0.5   http://10.0.0.5" in t for t in _header_text(view, stdscr)
    )


def test_header_says_when_there_is_no_web_ui_address(stdscr):
    view = make_view(stdscr, make_session(), [make_plugin()])
    assert any("No address" in t for t in _header_text(view, stdscr))


def test_sigusr1_reloads_web_ui_urls(stdscr):
    view = make_view(stdscr, make_session(), [make_plugin()])
    with patch("truenas_tui.tui.main_view.ui_urls", return_value=["https://10.0.0.9"]):
        view._handle_reload(signal.SIGUSR1, None)
        view._handle_events()
    assert view._urls == ["https://10.0.0.9"]
