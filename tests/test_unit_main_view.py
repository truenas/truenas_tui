"""
Unit tests for truenas_tui/tui/main_view.py.

Tests patch signal.signal, curses functions, and color pair calls so that no
real terminal is required.
"""

import curses
import signal
from unittest.mock import patch

import pytest
from truenas_api_client.exc import ClientException

from main_view_helpers import make_plugin, make_session, make_view, run_with_patches
from truenas_tui.tui import CTRL_D, HardExit
from truenas_tui.tui.main_view import wrap_description


def test_draw_header_shows_hostname(stdscr):
    session = make_session(hostname="bobnas")
    view = make_view(stdscr, session, [])
    with (
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.draw_header(24, 80)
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
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.draw_header(24, 80)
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
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.draw_header(24, 80)
    calls = stdscr.addstr.call_args_list
    found = False
    for c in calls:
        if "local" in str(c):
            found = True
            break
    assert found


def test_draw_header_names_the_user_and_the_role(stdscr):
    session = make_session(username="root", role_label="FULL_ADMIN")
    view = make_view(stdscr, session, [])
    with (
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.draw_header(24, 80)
    header = [c.args[2] for c in stdscr.addstr.call_args_list if c.args[0] == 0][0]
    assert "User: root [FULL_ADMIN]" in header


def test_draw_footer_shows_plugin_count(stdscr):
    session = make_session()
    plugins = []
    for i in range(8):
        plugins.append(make_plugin(f"Plugin {i}"))
    view = make_view(stdscr, session, plugins, menu_mode=True)
    with patch("truenas_tui.tui.main_view.pair", return_value=0):
        view.draw_footer(24, 80)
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
        view.draw_footer(24, 80)
    calls_str = str(stdscr.addstr.call_args_list)
    assert "Navigate/Select" in calls_str
    assert "Esc" not in calls_str


def test_draw_footer_desc_mode_hints(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    view._info_mode = False
    with patch("truenas_tui.tui.main_view.pair", return_value=0):
        view.draw_footer(24, 80)
    calls_str = str(stdscr.addstr.call_args_list)
    # Desc mode shows Esc hint
    assert "Esc" in calls_str or "Info" in calls_str


def test_q_exits(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    stdscr.getch.side_effect = [ord("q")]

    with (
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()  # should return without raising


def test_Q_exits(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    stdscr.getch.side_effect = [ord("Q")]

    with (
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()


def test_ctrl_d_raises_hard_exit(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    stdscr.getch.side_effect = [4]  # Ctrl+D

    with (
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        with pytest.raises(HardExit):
            view.run()


def test_number_key_activates_plugin(stdscr):
    session = make_session()
    plugin = make_plugin()
    view = make_view(stdscr, session, [plugin], menu_mode=True)
    run_menu(view, stdscr, [ord("1"), ord("\n")])
    plugin.run.assert_called_once_with(stdscr, session)


def test_digit_does_nothing_outside_the_numbered_menu(stdscr):
    session = make_session()
    plugins = [make_plugin("Plugin 1"), make_plugin("Plugin 2")]
    view = make_view(stdscr, session, plugins)
    stdscr.getch.side_effect = [ord("2"), ord("\n"), ord("q")]
    run_with_patches(view, stdscr)
    plugins[0].run.assert_called_once_with(stdscr, session)
    plugins[1].run.assert_not_called()


def test_up_down_navigation(stdscr):
    session = make_session()
    plugins = [make_plugin(f"Plugin {i}") for i in range(3)]
    view = make_view(stdscr, session, plugins)
    assert view.selected == 0

    stdscr.getch.side_effect = [
        curses.KEY_DOWN,
        curses.KEY_DOWN,
        curses.KEY_UP,
        ord("q"),
    ]

    with (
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
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()

    assert view.selected == 0  # stayed


def test_esc_switches_to_info_mode(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    view._info_mode = False  # start in desc mode

    stdscr.getch.side_effect = [27, -1, ord("q")]  # Esc → info mode, q → quit

    with (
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
        patch("curses.doupdate"),
        patch("curses.flushinp"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
        patch("truenas_tui.tui.main_view.error_dialog") as mock_msg,
    ):
        view.run()

    mock_msg.assert_called_once()


def test_down_navigation_switches_to_desc_mode(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [make_plugin(), make_plugin()])
    view._info_mode = True

    stdscr.getch.side_effect = [curses.KEY_DOWN, ord("q")]

    with (
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()

    assert view._info_mode is False


def menu_view(stdscr, count):
    session = make_session()
    plugins = [make_plugin(f"Item {i}") for i in range(count)]
    return make_view(stdscr, session, plugins, menu_mode=True), session, plugins


def run_menu(view, stdscr, keys):
    """Press the keys in --menu mode, then Ctrl+D, which is the only way to quit."""
    stdscr.getch.side_effect = [*keys, CTRL_D]
    with pytest.raises(HardExit):
        run_with_patches(view, stdscr)


def test_q_does_not_quit_in_menu_mode(stdscr):
    view, session, plugins = menu_view(stdscr, 3)
    run_menu(view, stdscr, [ord("q"), ord("2"), ord("\n")])
    plugins[1].run.assert_called_once_with(stdscr, session)


def test_two_digit_number_activates_plugin(stdscr):
    view, session, plugins = menu_view(stdscr, 12)
    run_menu(view, stdscr, [ord("1"), ord("1"), ord("\n")])
    plugins[10].run.assert_called_once_with(stdscr, session)


@pytest.mark.parametrize("number", ["0", "3"])
def test_number_not_in_menu_is_ignored(stdscr, number):
    view, _, plugins = menu_view(stdscr, 2)
    run_menu(view, stdscr, [ord(number), ord("\n")])
    for plugin in plugins:
        plugin.run.assert_not_called()


def test_backspace_corrects_the_number(stdscr):
    view, session, plugins = menu_view(stdscr, 3)
    run_menu(view, stdscr, [ord("3"), 127, ord("2"), ord("\n")])
    plugins[1].run.assert_called_once_with(stdscr, session)
    plugins[2].run.assert_not_called()


def test_digit_alone_does_not_activate(stdscr):
    view, _, plugins = menu_view(stdscr, 3)
    run_menu(view, stdscr, [ord("2")])
    plugins[1].run.assert_not_called()


def test_bare_enter_activates_nothing_in_menu_mode(stdscr):
    view, _, plugins = menu_view(stdscr, 3)
    run_menu(view, stdscr, [ord("\n")])
    for plugin in plugins:
        plugin.run.assert_not_called()


def test_enter_after_arrow_keys_activates_selected_in_menu_mode(stdscr):
    view, session, plugins = menu_view(stdscr, 3)
    run_menu(view, stdscr, [curses.KEY_DOWN, curses.KEY_DOWN, curses.KEY_UP, ord("\r")])
    plugins[1].run.assert_called_once_with(stdscr, session)
    plugins[0].run.assert_not_called()
    plugins[2].run.assert_not_called()


def test_enter_opens_the_item_again_after_it_ran(stdscr):
    view, session, plugins = menu_view(stdscr, 3)
    run_menu(view, stdscr, [ord("3"), ord("\r"), ord("\r")])
    assert plugins[2].run.call_count == 2


def header_text(view, stdscr):
    stdscr.addstr.reset_mock()
    with patch("truenas_tui.tui.main_view.pair", return_value=0):
        view.draw_header(24, 100)
    return [c.args[2] for c in stdscr.addstr.call_args_list]


def test_header_shows_web_ui_urls(stdscr):
    view = make_view(stdscr, make_session(), [make_plugin()])
    urls = ["https://10.0.0.5", "http://10.0.0.5"]
    with patch("truenas_tui.tui.main_view.ui_urls", return_value=urls):
        view.refresh_urls()
    assert any(
        "https://10.0.0.5   http://10.0.0.5" in t for t in header_text(view, stdscr)
    )


def test_midcli_labels_fit_in_80_columns(stdscr):
    label = 'Create one-time password for "root"'
    view = make_view(stdscr, make_session(), [make_plugin(label)])
    assert view.divider_x(80) > 5 + len(label)


def test_description_wraps_in_the_pane(stdscr):
    plugin = make_plugin(description="  - " + "word " * 20)
    view = make_view(stdscr, make_session(), [plugin])
    with patch("truenas_tui.tui.main_view.pair", return_value=0):
        view.draw_content(2, 20, 40, 80)
    texts = [c.args[2] for c in stdscr.addstr.call_args_list[1:-1]]
    assert all(len(t) <= 38 for t in texts)
    assert texts[0].startswith("  - word")
    assert texts[1].startswith("    word")


def test_access_line_does_not_cover_the_description(stdscr):
    plugin = make_plugin(description="\n".join(f"  - line {i}" for i in range(10)))
    view = make_view(stdscr, make_session(), [plugin])
    with patch("truenas_tui.tui.main_view.pair", return_value=0):
        view.draw_content(2, 6, 40, 80)
    at_bottom = [c.args[2] for c in stdscr.addstr.call_args_list if c.args[0] == 6]
    assert at_bottom == ["Access: Read/Write"]


def test_access_line_says_read_only_for_a_user_who_cannot_write(stdscr):
    plugin = make_plugin(can_write=False)
    view = make_view(stdscr, make_session(), [plugin])
    with patch("truenas_tui.tui.main_view.pair", return_value=0):
        view.draw_content(2, 6, 40, 80)
    at_bottom = [c.args[2] for c in stdscr.addstr.call_args_list if c.args[0] == 6]
    assert at_bottom == ["Access: Read-only"]


def test_a_long_host_name_does_not_take_the_role_off_the_header(stdscr):
    """The role is what tells a user who cannot make changes what they can do."""
    session = make_session(hostname="h" * 40, role_label="READONLY_ADMIN")
    view = make_view(stdscr, session, [make_plugin()])
    with patch("truenas_tui.tui.main_view.pair", return_value=0):
        view.draw_header(24, 80)
    header = [c.args[2] for c in stdscr.addstr.call_args_list if c.args[0] == 0][0]
    assert "[READONLY_ADMIN]" in header
    assert len(header) <= 80


def test_wrap_description_joins_the_lines_of_a_paragraph():
    text = "Erase all settings and reset to factory\ndefaults.\n\n  - One\n  - Two"
    assert wrap_description(text, 80) == [
        "Erase all settings and reset to factory defaults.",
        "",
        "  - One",
        "  - Two",
    ]


def test_web_ui_urls_stay_when_middleware_does_not_respond(stdscr):
    view = make_view(stdscr, make_session(), [make_plugin()])
    with patch("truenas_tui.tui.main_view.ui_urls", return_value=["https://10.0.0.5"]):
        view.refresh_urls()
    with patch("truenas_tui.tui.main_view.ui_urls", side_effect=ClientException("x")):
        view.refresh_urls()
    assert view._urls == ["https://10.0.0.5"]


def test_header_says_when_there_is_no_web_ui_address(stdscr):
    view = make_view(stdscr, make_session(), [make_plugin()])
    assert any("No address" in t for t in header_text(view, stdscr))


def test_sigusr1_reloads_web_ui_urls(stdscr):
    view = make_view(stdscr, make_session(), [make_plugin()])
    with patch("truenas_tui.tui.main_view.ui_urls", return_value=["https://10.0.0.9"]):
        view.handle_reload(signal.SIGUSR1, None)
        view.handle_events()
    assert view._urls == ["https://10.0.0.9"]
