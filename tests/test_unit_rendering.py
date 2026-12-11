"""
Unit tests for drawing on small screens, for reading keys, and for the terminal type.
"""

import curses
import os
from unittest.mock import patch

import pytest

from main_view_helpers import make_plugin, make_session, make_view
from truenas_tui.main import FALLBACK_TERM, prepare_terminal
from truenas_tui.plugins.network_interface.view import NetworkInterfacePlugin
from truenas_tui.tui import IGNORED_KEY, clip, read_key, wrap_lines
from truenas_tui.tui.dialogs import center_win, message_dialog
from truenas_tui.tui.forms import Form, FormField
from truenas_tui.tui.system_info import draw_system_info


def drawn(win):
    return [c.args[2] for c in win.addstr.call_args_list]


# [[A is kf1 in the linux terminfo entry, which PuTTY also sends in its Linux mode.
# O2P is kf13 in the xterm-xfree86 entry.
@pytest.mark.parametrize("sequence", ["[1~", "[4~", "[1;5D", "OH", "[[A", "O2P"])
@pytest.mark.parametrize("wide", [False, True])
def test_unknown_escape_sequence_is_ignored(mock_win, sequence, wide):
    if wide:
        # get_wch() returns each character as a str.
        mock_win.get_wch.side_effect = ["\x1b", *sequence, "q"]
    else:
        mock_win.getch.side_effect = [27, *map(ord, sequence), ord("q")]
    assert read_key(mock_win, wide=wide) == IGNORED_KEY
    assert read_key(mock_win, wide=wide) == ord("q")


def test_esc_alone_is_esc(mock_win):
    mock_win.getch.side_effect = [27, -1]
    assert read_key(mock_win, 1000) == 27
    mock_win.timeout.assert_called_with(1000)


@pytest.mark.parametrize("key", [curses.KEY_UP, ord("2"), ord("x")])
def test_esc_before_another_key_keeps_the_key(mock_win, key):
    """Keys that the user types while the TUI is busy arrive together."""
    mock_win.getch.side_effect = [27, key]
    with patch("curses.ungetch") as ungetch:
        assert read_key(mock_win) == 27
    ungetch.assert_called_once_with(key)


def test_esc_before_a_character_that_is_not_ascii_keeps_the_character(mock_win):
    mock_win.get_wch.side_effect = ["\x1b", "ü"]
    with patch("curses.unget_wch") as unget_wch:
        assert read_key(mock_win, wide=True) == 27
    unget_wch.assert_called_once_with("ü")


@pytest.mark.parametrize(
    ("keys", "resized"),
    [
        ([curses.KEY_RESIZE], [True]),  # The resize came while the view drew.
        ([-1, curses.KEY_RESIZE], [False, True]),  # The resize stopped getch.
    ],
)
def test_resize_gives_curses_the_new_size(mock_win, keys, resized):
    mock_win.getch.side_effect = keys
    with (
        patch("os.get_terminal_size", return_value=os.terminal_size((100, 30))),
        patch("curses.is_term_resized", side_effect=resized),
        patch("curses.resizeterm") as resizeterm,
    ):
        assert read_key(mock_win) == curses.KEY_RESIZE
    resizeterm.assert_called_once_with(30, 100)


def test_serial_console_without_a_size_keeps_the_size(mock_win):
    mock_win.getch.side_effect = [-1]
    with (
        patch("os.get_terminal_size", return_value=os.terminal_size((0, 0))),
        patch("curses.resizeterm") as resizeterm,
    ):
        assert read_key(mock_win) == -1
    resizeterm.assert_not_called()


@pytest.mark.parametrize("error", [True, False])
def test_unknown_terminal_uses_the_fallback(monkeypatch, error):
    """With no terminfo entry, setupterm() fails. With TERM=dumb, curses cannot move the cursor."""
    monkeypatch.setenv("TERM", "xterm-ghostty" if error else "dumb")
    with (
        patch("truenas_tui.main.set_signal_handler"),  # Keep the SIGINT of pytest.
        patch("curses.setupterm", side_effect=curses.error() if error else None),
        patch("curses.tigetstr", return_value=None),
    ):
        prepare_terminal()
    assert os.environ["TERM"] == FALLBACK_TERM


def test_known_terminal_is_kept(monkeypatch):
    monkeypatch.setenv("TERM", "linux")
    with (
        patch("truenas_tui.main.set_signal_handler"),
        patch("curses.setupterm"),
        patch("curses.tigetstr", return_value=b"\x1b[%i%p1%d;%p2%dH"),
    ):
        prepare_terminal()
    assert os.environ["TERM"] == "linux"


def test_clip_marks_the_cut():
    assert clip("act: 192.168.1.10/24", 12) == "act: 192...."
    assert clip("eno1", 12) == "eno1"


def test_wrap_lines_keeps_the_line_breaks():
    assert wrap_lines("one two three\n\nfour", 7) == ["one two", "three", "", "four"]


def test_interface_summary_shows_that_it_is_cut(stdscr):
    iface = {
        "name": "eno1",
        "type": "PHYSICAL",
        "aliases": [{"type": "INET", "address": "192.168.1.10", "netmask": 24}],
        "state": {
            "aliases": [{"type": "INET6", "address": "fe80::1:2:3:4", "netmask": 64}]
        },
    }
    stdscr.getmaxyx.return_value = (24, 40)
    NetworkInterfacePlugin().draw_list(stdscr, [iface], 0, 0, "")
    row = next(t for t in drawn(stdscr) if t.startswith("eno1"))
    assert row.rstrip().endswith("...")
    assert len(row) == 36


def test_header_keeps_the_role_when_the_names_are_long(stdscr):
    session = make_session(
        username="CORP\\svc-storage-admin",
        hostname="truenas-prod-storage-01",
        role_label="READONLY_ADMIN",
        version="TrueNAS-SCALE-27.0.0",
    )
    view = make_view(stdscr, session, [make_plugin()])
    with patch("truenas_tui.tui.main_view.pair", return_value=0):
        view.draw_header(24, 80)
    header = drawn(stdscr)[0]
    assert header.startswith(" TrueNAS 27.0.0 - ")
    assert "User: CORP\\svc-storage-admin [READONLY_ADMIN]" in header
    assert len(header) == 80


def test_long_system_info_values_continue_on_the_next_rows(stdscr):
    info = {
        "hostname": "truenas-prod-storage-01",
        "model": "Intel(R) Xeon(R) E-2136 CPU @ 3.30GHz",
        "physical_cores": 6,
        "cores": 12,
    }
    draw_system_info(stdscr, info, 2, 22, 44, 80)
    calls = [c.args for c in stdscr.addstr.call_args_list if c.args[1] == 60]
    values = [text for _, _, text, *_ in calls]
    rows = [row for row, *_ in calls]
    assert len(set(rows)) == len(rows)
    assert all(len(v) <= 20 for v in values)
    assert "E-2136" in " ".join(values)
    assert "storage-01" in " ".join(values)


def test_dialog_fits_on_a_tiny_screen(stdscr, mock_win):
    stdscr.getmaxyx.return_value = (1, 1)
    with patch("curses.newwin", return_value=mock_win) as newwin:
        center_win(stdscr, 10, 50)
    newwin.assert_called_once_with(1, 1, 0, 0)


def test_countdown_follows_the_clock(stdscr, mock_win):
    """A resize interrupts the wait for a key. It must not count as a second."""
    mock_win.getch.side_effect = [-1] * 40 + [ord("\n")]
    with patch("curses.newwin", return_value=mock_win):
        message_dialog(stdscr, "OTP", "secret", timeout_secs=30)
    buttons = [t for t in drawn(mock_win) if t.startswith("[ OK")]
    assert len(buttons) == 41
    assert buttons[-1] in ("[ OK (30s) ]", "[ OK (29s) ]")


def test_countdown_closes_the_dialog(stdscr, mock_win):
    mock_win.getch.side_effect = [-1, -1, -1]
    with (
        patch("curses.newwin", return_value=mock_win),
        patch("truenas_tui.tui.dialogs.time") as clock,
    ):
        clock.monotonic.side_effect = [0.0, 0.0, 10.0, 31.0]
        message_dialog(stdscr, "OTP", "secret", timeout_secs=30)
    assert mock_win.getch.call_count == 2


def test_form_marks_the_rows_off_the_screen(stdscr):
    stdscr.getmaxyx.return_value = (10, 80)
    fields = [FormField(key=f"f{i}", label=f"Field {i}") for i in range(12)]
    form = Form(stdscr, "Long form", fields)
    form.draw()
    assert any(t.endswith("v more") for t in drawn(stdscr))
    assert "^ more" not in drawn(stdscr)

    stdscr.addstr.reset_mock()
    form._cursor_field = len(fields)  # The Save button
    form.draw()
    assert "^ more" in drawn(stdscr)
    assert not any(t.endswith("v more") for t in drawn(stdscr))
