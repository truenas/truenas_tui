"""
Unit tests for the events that the main view waits for, such as the info refresh,
a resize, kernel messages, SIGUSR1 and a closed terminal.
"""

import signal
from unittest.mock import MagicMock, patch

import pytest

from main_view_helpers import make_plugin, make_session, make_view
from truenas_tui.tui import HardExit
from truenas_tui.tui.main_view import MainView
from truenas_tui.tui.system_info import INFO_REFRESH_SECS


def test_timeout_tick_triggers_info_refresh(stdscr):
    """On a -1 (timeout) tick when in info mode, system_info is refreshed."""
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    view._info_mode = True
    # Force immediate refresh by setting next_refresh to past
    view._info_next_refresh = 0.0

    stdscr.getch.side_effect = [-1, ord("q")]  # tick, then quit

    with (
        patch("curses.doupdate"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ):
        view.run()

    session.call.assert_called_with("system.info")


def test_handle_resize_sets_pending(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [])
    assert view._resize_pending is False
    view.handle_resize(signal.SIGWINCH, None)
    assert view._resize_pending is True


def kmsg_view(stdscr, printed=True):
    kmsg = MagicMock()
    kmsg.fd = 99
    kmsg.drain.return_value = printed
    session = make_session()
    with patch("signal.signal"):
        view = MainView(stdscr, session, [make_plugin()], kernel_messages=kmsg)
    view._info_mode = False
    view._wakeup_fd = 98
    return view, kmsg


def test_kernel_message_schedules_one_redraw(stdscr):
    view, kmsg = kmsg_view(stdscr)
    stdscr.getch.side_effect = [-1, -1]
    with patch("select.select", return_value=([99], [], [])) as sel:
        assert view.wait_for_key() == -1

    assert sel.call_args[0][0] == [0, 98, 99]
    # Only the refresh timer is due.
    assert 0 < sel.call_args[0][3] <= INFO_REFRESH_SECS
    assert view._kmsg_redraw_at is not None
    kmsg.drain.assert_not_called()

    # Until the redraw, select() does not watch the kernel messages.
    stdscr.getch.side_effect = [-1, -1]
    with patch("select.select", return_value=([], [], [])) as sel:
        view.wait_for_key()
    assert sel.call_args[0][0] == [0, 98]
    assert 0 < sel.call_args[0][3] <= 2


@pytest.mark.parametrize("printed", [True, False])
def test_kernel_messages_redraw_only_when_on_the_console(stdscr, printed):
    view, kmsg = kmsg_view(stdscr, printed)
    view._kmsg_redraw_at = 0.0
    view.handle_events()

    kmsg.drain.assert_called_once()
    assert view._kmsg_redraw_at is None
    assert stdscr.clearok.called is printed


def test_sigusr1_reloads_system_info(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    view._info_next_refresh = float("inf")
    session.call.reset_mock()

    view.handle_reload(signal.SIGUSR1, None)
    view.handle_events()

    session.call.assert_called_once_with("system.info")


def test_header_is_read_again_after_a_plugin(stdscr):
    """A plugin can change the hostname or the addresses, and middleware sends no signal."""
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    session.call.return_value = {"hostname": "newnas"}
    with (
        patch("curses.flushinp"),
        patch("truenas_tui.tui.main_view.ui_urls", return_value=["https://10.0.0.9"]),
    ):
        view.run_plugin(make_plugin())
    assert session.system_info == {"hostname": "newnas"}
    assert view._urls == ["https://10.0.0.9"]


def test_timer_reads_the_header_again_in_the_description_view(stdscr):
    """An interface rollback changes the addresses and sends no signal."""
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    view._info_mode = False
    view._info_next_refresh = 0.0
    session.call.reset_mock()
    with patch("truenas_tui.tui.main_view.ui_urls", return_value=["https://10.0.0.9"]):
        view.handle_events()
    session.call.assert_called_once_with("system.info")
    assert view._urls == ["https://10.0.0.9"]


def test_closed_terminal_exits(stdscr):
    view, _ = kmsg_view(stdscr)
    stdscr.getch.return_value = -1
    with patch("select.select", return_value=([0], [], [])):
        view.wait_for_key()
        view.wait_for_key()
        with pytest.raises(HardExit):
            view.wait_for_key()
