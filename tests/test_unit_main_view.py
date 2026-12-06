"""
Unit tests for truenas_tui/tui/main_view.py.

Tests patch signal.signal, curses functions, and colour pair calls so that no
real terminal is required.
"""

import curses
import signal
from unittest.mock import MagicMock, patch

import pytest

from truenas_tui.tui import HardExit
from truenas_tui.tui.main_view import MainView, _fmt_bytes, _fmt_load


@pytest.fixture(autouse=True)
def patch_curses_acs(monkeypatch):
    """curses.ACS_* constants are only available after curses.initscr(); mock them."""
    monkeypatch.setattr(curses, "ACS_VLINE", 0, raising=False)


def test_fmt_bytes_gib():
    # 1 GiB = 1073741824 bytes
    assert _fmt_bytes(1073741824) == "1.0 GiB"


def test_fmt_bytes_64_gib():
    assert _fmt_bytes(64 * 1024**3) == "64.0 GiB"


def test_fmt_bytes_partial():
    # 512 MiB = 0.5 GiB
    assert _fmt_bytes(512 * 1024**2) == "0.5 GiB"


def test_fmt_load_three_values():
    result = _fmt_load([0.1, 0.5, 1.2])
    assert "0.10" in result
    assert "0.50" in result
    assert "1.20" in result


def test_fmt_load_single_value():
    result = _fmt_load([0.25])
    assert "0.25" in result


def test_fmt_load_empty():
    # Should not raise with empty list (slices to empty)
    result = _fmt_load([])
    assert result == ""


def _make_session(
    username="admin",
    hostname="testnas",
    version="25.10.0",
    role_label="FULL_ADMIN",
    server="192.168.1.108",
):
    session = MagicMock()
    session.username = username
    session.hostname = hostname
    session.version = version
    session.role_label = role_label
    session.config.server = server
    sysinfo = {
        "version": version,
        "hostname": hostname,
        "loadavg": [0.1, 0.2, 0.3],
        "physmem": 1073741824,
        "ecc_memory": False,
        "model": "Test CPU",
        "cores": 4,
        "physical_cores": 2,
        "uptime": "1 day",
        "timezone": "UTC",
        "system_product": None,
        "system_serial": None,
        "system_manufacturer": None,
    }
    session.system_info = sysinfo
    # Ensure call() always returns a proper dict so system_info stays valid
    # after reassignment inside the tick/refresh handlers.
    session.call.return_value = sysinfo
    session.roles = {"FULL_ADMIN"}
    return session


def _make_plugin(label="Test Plugin", description="A test plugin", can_write=True):
    plugin = MagicMock()
    plugin.get_label.return_value = label
    plugin.get_description.return_value = description
    plugin.can_write.return_value = can_write
    return plugin


def _make_view(stdscr, session, plugins, *, patches=True, menu_mode=False):
    """Create a MainView with signal.signal patched."""
    with patch("signal.signal"):
        view = MainView(stdscr, session, plugins, menu_mode=menu_mode)
    return view


def _run_with_patches(view, stdscr, extra_patches=None):
    """Run the MainView loop with standard curses patches applied."""
    patchlist = [
        patch("curses.curs_set"),
        patch("curses.color_pair", return_value=0),
        patch("curses.doupdate"),
        patch("curses.endwin"),
        patch("curses.flushinp"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ]
    if extra_patches:
        patchlist.extend(extra_patches)

    for p in patchlist:
        p.__enter__()
    try:
        view.run()
    finally:
        for i, p in enumerate(patchlist):
            p.__exit__(None, None, None)


def test_draw_header_shows_hostname(stdscr):
    session = _make_session(hostname="bobnas")
    view = _make_view(stdscr, session, [])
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
    session = _make_session(server="10.0.0.1")
    view = _make_view(stdscr, session, [])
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
    session = _make_session(server=None)
    view = _make_view(stdscr, session, [])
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
    session = _make_session(username="root")
    view = _make_view(stdscr, session, [])
    with (
        patch("curses.color_pair", return_value=0),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view._draw_header(24, 80)
    # root warning should appear
    all_calls_str = str(stdscr.addstr.call_args_list)
    assert "WARNING" in all_calls_str or "root" in all_calls_str


def test_draw_footer_shows_plugin_count(stdscr):
    session = _make_session()
    plugins = []
    for i in range(8):
        plugins.append(_make_plugin(f"Plugin {i}"))
    view = _make_view(stdscr, session, plugins, menu_mode=True)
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
    session = _make_session()
    view = _make_view(stdscr, session, [_make_plugin()])
    view._info_mode = True
    with patch("truenas_tui.tui.main_view.pair", return_value=0):
        view._draw_footer(24, 80)
    calls_str = str(stdscr.addstr.call_args_list)
    assert "Refresh" in calls_str or "refresh" in calls_str.lower()


def test_draw_footer_desc_mode_hints(stdscr):
    session = _make_session()
    view = _make_view(stdscr, session, [_make_plugin()])
    view._info_mode = False
    with patch("truenas_tui.tui.main_view.pair", return_value=0):
        view._draw_footer(24, 80)
    calls_str = str(stdscr.addstr.call_args_list)
    # Desc mode shows Esc hint
    assert "Esc" in calls_str or "Info" in calls_str


def test_q_exits(stdscr):
    session = _make_session()
    view = _make_view(stdscr, session, [_make_plugin()])
    stdscr.getch.side_effect = [ord("q")]

    with (
        patch("curses.curs_set"),
        patch("curses.color_pair", return_value=0),
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()  # should return without raising


def test_Q_exits(stdscr):
    session = _make_session()
    view = _make_view(stdscr, session, [_make_plugin()])
    stdscr.getch.side_effect = [ord("Q")]

    with (
        patch("curses.curs_set"),
        patch("curses.color_pair", return_value=0),
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()


def test_ctrl_d_raises_hard_exit(stdscr):
    session = _make_session()
    view = _make_view(stdscr, session, [_make_plugin()])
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
    session = _make_session()
    plugin = _make_plugin()
    view = _make_view(stdscr, session, [plugin], menu_mode=True)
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
    session = _make_session()
    plugin = _make_plugin()
    view = _make_view(stdscr, session, [plugin])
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
    session = _make_session()
    p1 = _make_plugin("Plugin 1")
    p2 = _make_plugin("Plugin 2")
    view = _make_view(stdscr, session, [p1, p2])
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
    session = _make_session()
    view = _make_view(stdscr, session, [_make_plugin()])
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
    session = _make_session()
    view = _make_view(stdscr, session, [_make_plugin()])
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
    session = _make_session()
    view = _make_view(stdscr, session, [_make_plugin()])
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
    session = _make_session()
    plugin = _make_plugin()
    view = _make_view(stdscr, session, [plugin])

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
    session = _make_session()
    plugin = _make_plugin()
    plugin.run.side_effect = Exception("Something broke")
    view = _make_view(stdscr, session, [plugin])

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


def test_timeout_tick_triggers_info_refresh(stdscr):
    """On a -1 (timeout) tick when in info mode, system_info is refreshed."""
    session = _make_session()
    view = _make_view(stdscr, session, [_make_plugin()])
    view._info_mode = True
    # Force immediate refresh by setting next_refresh to past
    view._info_next_refresh = 0.0

    stdscr.getch.side_effect = [-1, ord("q")]  # tick, then quit

    with (
        patch("curses.curs_set"),
        patch("curses.color_pair", return_value=0),
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()

    session.call.assert_called_with("system.info")


def test_handle_resize_sets_pending(stdscr):
    session = _make_session()
    view = _make_view(stdscr, session, [])
    assert view._resize_pending is False
    view._handle_resize(signal.SIGWINCH, None)
    assert view._resize_pending is True


def test_down_navigation_switches_to_desc_mode(stdscr):
    session = _make_session()
    view = _make_view(stdscr, session, [_make_plugin(), _make_plugin()])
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


def _kmsg_view(stdscr, printed=True):
    kmsg = MagicMock()
    kmsg.fd = 99
    kmsg.drain.return_value = printed
    session = _make_session()
    with patch("signal.signal"):
        view = MainView(stdscr, session, [_make_plugin()], kernel_messages=kmsg)
    view._info_mode = False
    view._wakeup_fd = 98
    return view, kmsg


def test_kernel_message_schedules_one_redraw(stdscr):
    view, kmsg = _kmsg_view(stdscr)
    stdscr.getch.side_effect = [-1, -1]
    with patch("select.select", return_value=([99], [], [])) as sel:
        assert view._wait_for_key() == -1

    assert sel.call_args[0][0] == [0, 98, 99]
    assert sel.call_args[0][3] is None  # Nothing else to wait for: no timeout.
    assert view._kmsg_redraw_at is not None
    kmsg.drain.assert_not_called()

    # Until the redraw, select() does not watch the kernel messages.
    stdscr.getch.side_effect = [-1, -1]
    with patch("select.select", return_value=([], [], [])) as sel:
        view._wait_for_key()
    assert sel.call_args[0][0] == [0, 98]
    assert 0 < sel.call_args[0][3] <= 2


@pytest.mark.parametrize("printed", [True, False])
def test_kernel_messages_redraw_only_when_on_the_console(stdscr, printed):
    view, kmsg = _kmsg_view(stdscr, printed)
    view._kmsg_redraw_at = 0.0
    view._handle_events()

    kmsg.drain.assert_called_once()
    assert view._kmsg_redraw_at is None
    assert stdscr.clearok.called is printed


def test_sigusr1_reloads_system_info(stdscr):
    session = _make_session()
    view = _make_view(stdscr, session, [_make_plugin()])
    view._info_next_refresh = float("inf")
    session.call.reset_mock()

    view._handle_reload(signal.SIGUSR1, None)
    view._handle_events()

    session.call.assert_called_once_with("system.info")


def test_closed_terminal_exits(stdscr):
    view, _ = _kmsg_view(stdscr)
    stdscr.getch.return_value = -1
    with patch("select.select", return_value=([0], [], [])):
        view._wait_for_key()
        view._wait_for_key()
        with pytest.raises(HardExit):
            view._wait_for_key()


def _menu_view(stdscr, count):
    session = _make_session()
    plugins = [_make_plugin(f"Item {i}") for i in range(count)]
    return _make_view(stdscr, session, plugins, menu_mode=True), session, plugins


def test_two_digit_number_activates_plugin(stdscr):
    view, session, plugins = _menu_view(stdscr, 12)
    stdscr.getch.side_effect = [ord("1"), ord("1"), ord("\n"), ord("q")]
    _run_with_patches(view, stdscr)
    plugins[10].run.assert_called_once_with(stdscr, session)


@pytest.mark.parametrize("number", ["0", "3"])
def test_number_not_in_menu_is_ignored(stdscr, number):
    view, _, plugins = _menu_view(stdscr, 2)
    stdscr.getch.side_effect = [ord(number), ord("\n"), ord("q")]
    _run_with_patches(view, stdscr)
    for plugin in plugins:
        plugin.run.assert_not_called()


def test_backspace_corrects_the_number(stdscr):
    view, session, plugins = _menu_view(stdscr, 3)
    stdscr.getch.side_effect = [ord("3"), 127, ord("2"), ord("\n"), ord("q")]
    _run_with_patches(view, stdscr)
    plugins[1].run.assert_called_once_with(stdscr, session)
    plugins[2].run.assert_not_called()


def test_digit_alone_does_not_activate(stdscr):
    view, _, plugins = _menu_view(stdscr, 3)
    stdscr.getch.side_effect = [ord("2"), ord("q")]
    _run_with_patches(view, stdscr)
    plugins[1].run.assert_not_called()


def _header_text(view, stdscr):
    stdscr.addstr.reset_mock()
    with patch("truenas_tui.tui.main_view.pair", return_value=0):
        view._draw_header(24, 100)
    return [c.args[2] for c in stdscr.addstr.call_args_list]


def test_header_shows_web_ui_urls(stdscr):
    view = _make_view(stdscr, _make_session(), [_make_plugin()])
    urls = ["https://10.0.0.5", "http://10.0.0.5"]
    with patch("truenas_tui.tui.main_view.ui_urls", return_value=urls):
        view._refresh_urls()
    assert any(
        "https://10.0.0.5   http://10.0.0.5" in t for t in _header_text(view, stdscr)
    )


def test_header_says_when_there_is_no_web_ui_address(stdscr):
    view = _make_view(stdscr, _make_session(), [_make_plugin()])
    assert any("No address" in t for t in _header_text(view, stdscr))


def test_sigusr1_reloads_web_ui_urls(stdscr):
    view = _make_view(stdscr, _make_session(), [_make_plugin()])
    with patch("truenas_tui.tui.main_view.ui_urls", return_value=["https://10.0.0.9"]):
        view._handle_reload(signal.SIGUSR1, None)
        view._handle_events()
    assert view._urls == ["https://10.0.0.9"]
