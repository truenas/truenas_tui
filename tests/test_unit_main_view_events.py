"""
Unit tests for the events that the main view waits for, such as the info refresh,
a resize, kernel messages, SIGUSR1 and a closed terminal.
"""

from contextlib import contextmanager
import select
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


@contextmanager
def fake_poll(*events):
    """Make select.poll() return an object whose poll() gives the events."""
    poller = MagicMock()
    poller.poll.return_value = list(events)
    with patch("select.poll", return_value=poller):
        yield poller


def watched(poller):
    """Return the file descriptors that were given to poller.register()."""
    return [c.args[0] for c in poller.register.call_args_list]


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
    with fake_poll((99, select.POLLIN)) as poller:
        assert view.wait_for_key() == -1

    assert watched(poller) == [0, 98, 99]
    # Only the refresh timer is due. poll() takes the timeout in milliseconds.
    timeout = poller.poll.call_args.args[0]
    assert (INFO_REFRESH_SECS - 1) * 1000 < timeout <= INFO_REFRESH_SECS * 1000
    assert view._kmsg_redraw_at is not None
    kmsg.drain.assert_not_called()

    # Until the redraw, poll() does not watch the kernel messages.
    stdscr.getch.side_effect = [-1, -1]
    with fake_poll() as poller:
        view.wait_for_key()
    assert watched(poller) == [0, 98]
    assert 1000 < poller.poll.call_args.args[0] <= 2000  # In milliseconds.


def test_macos_waits_in_select(stdscr):
    """The BUGS section of poll(2) on macOS says that poll() does not support devices."""
    view, _ = kmsg_view(stdscr)
    stdscr.getch.side_effect = [-1, -1]
    with (
        patch("sys.platform", "darwin"),
        patch("select.select", return_value=([], [], [])) as select_select,
        patch("select.poll") as poll,
    ):
        assert view.wait_for_key() == -1
    poll.assert_not_called()
    fds, _, _, timeout = select_select.call_args.args
    assert fds == [0, 98, 99]
    # select() takes the timeout in seconds.
    assert INFO_REFRESH_SECS - 1 < timeout <= INFO_REFRESH_SECS


@pytest.mark.parametrize("printed", [True, False])
def test_kernel_messages_redraw_only_when_on_the_console(stdscr, printed):
    view, kmsg = kmsg_view(stdscr, printed)
    view._kmsg_redraw_at = 0.0
    view.handle_events()

    kmsg.drain.assert_called_once()
    assert view._kmsg_redraw_at is None
    assert stdscr.clearok.called is printed


def test_sigusr1_calls_handle_reload(stdscr):
    with patch("signal.signal") as set_handler:
        view = MainView(stdscr, make_session(), [make_plugin()])
    set_handler.assert_any_call(signal.SIGUSR1, view.handle_reload)


def test_sigusr1_reloads_system_info(stdscr):
    session = make_session()
    view = make_view(stdscr, session, [make_plugin()])
    view._info_next_refresh = float("inf")
    session.call.reset_mock()
    session.call.return_value = {"hostname": "renamed"}

    view.handle_reload(signal.SIGUSR1, None)
    view.handle_events()

    session.call.assert_called_once_with("system.info")
    assert session.system_info == {"hostname": "renamed"}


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
    with fake_poll((0, select.POLLHUP)):
        view.wait_for_key()
        view.wait_for_key()
        with pytest.raises(HardExit):
            view.wait_for_key()


def test_a_resize_stops_a_read_that_waits_for_a_key(stdscr):
    """
    A resize must stop a getch() that waits for a key, so that a plugin or a dialog
    draws itself at the new size at once. set_signal_handler() makes getch() continue
    after the signal, so only the handler for a reload uses it.
    """
    with patch("signal.signal"), patch("signal.siginterrupt") as siginterrupt:
        MainView(stdscr, make_session(), [make_plugin()])
    continued = [c.args[0] for c in siginterrupt.call_args_list]
    assert signal.SIGWINCH not in continued
    assert signal.SIGUSR1 in continued
