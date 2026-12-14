"""
Unit tests for select_dialog in truenas_tui/tui/dialogs.py.
"""

import curses
from unittest.mock import patch

import pytest

from truenas_tui.tui import HardExit
from truenas_tui.tui.dialogs import select_dialog


def test_select_dialog_empty_options(stdscr, mock_win):
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = select_dialog(stdscr, "Pick", [])
    assert result is None


def test_select_dialog_enter_selects_current(stdscr, mock_win):
    mock_win.getch.side_effect = [ord("\n")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = select_dialog(stdscr, "Pick", ["Alpha", "Beta", "Gamma"])
    assert result == 0  # default selected=0


def test_select_dialog_down_then_enter(stdscr, mock_win):
    mock_win.getch.side_effect = [curses.KEY_DOWN, ord("\n")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = select_dialog(stdscr, "Pick", ["Alpha", "Beta", "Gamma"])
    assert result == 1


def test_select_dialog_up_then_enter(stdscr, mock_win):
    # Start at index 2, go up, Enter
    mock_win.getch.side_effect = [curses.KEY_UP, ord("\n")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = select_dialog(stdscr, "Pick", ["Alpha", "Beta", "Gamma"], selected=2)
    assert result == 1


def test_select_dialog_shows_the_whole_hint(stdscr, mock_win, sized_newwin):
    """A short title and short options must not cut off how to cancel."""
    mock_win.getch.side_effect = [27, -1]
    with patch("curses.newwin", side_effect=sized_newwin):
        select_dialog(stdscr, "Pick", ["admin"])
    drawn = [c.args[2] for c in mock_win.addstr.call_args_list]
    assert "Up/Down Navigate  Enter Select  Esc Cancel" in drawn


def test_select_dialog_q_cancel(stdscr, mock_win):
    mock_win.getch.side_effect = [ord("q")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = select_dialog(stdscr, "Pick", ["Alpha", "Beta"])
    assert result is None


def test_select_dialog_esc_cancel(stdscr, mock_win):
    mock_win.getch.side_effect = [27, -1]  # Esc
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = select_dialog(stdscr, "Pick", ["Alpha", "Beta"])
    assert result is None


def test_select_dialog_number_key(stdscr, mock_win):
    # Press '2' → returns index 1 (1-based → 0-based)
    mock_win.getch.side_effect = [ord("2")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = select_dialog(stdscr, "Pick", ["Alpha", "Beta", "Gamma"])
    assert result == 1


def test_select_dialog_ctrl_d(stdscr, mock_win):
    mock_win.getch.side_effect = [4]  # Ctrl+D
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        with pytest.raises(HardExit):
            select_dialog(stdscr, "Pick", ["Alpha", "Beta"])


def test_select_dialog_number_out_of_range(stdscr, mock_win):
    # '9' when only 2 options → no action, next key Enter at current=0
    mock_win.getch.side_effect = [ord("9"), ord("\n")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = select_dialog(stdscr, "Pick", ["Alpha", "Beta"])
    assert result == 0  # stayed at 0


def test_select_dialog_up_at_top_stays(stdscr, mock_win):
    # At top, up arrow stays at 0
    mock_win.getch.side_effect = [curses.KEY_UP, ord("\n")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = select_dialog(stdscr, "Pick", ["Alpha", "Beta", "Gamma"], selected=0)
    assert result == 0


def test_select_dialog_down_at_bottom_stays(stdscr, mock_win):
    # At bottom, down arrow stays
    mock_win.getch.side_effect = [curses.KEY_DOWN, ord("\n")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = select_dialog(stdscr, "Pick", ["Alpha", "Beta", "Gamma"], selected=2)
    assert result == 2  # stayed at 2


def test_select_dialog_fills_the_list_after_the_screen_grows(
    stdscr, mock_win, sized_newwin
):
    """The list has 18 rows at 24 rows, so it shows 18 of the 40 options."""
    options = [f"option-{i:02d}" for i in range(40)]
    stdscr.getmaxyx.return_value = (12, 80)
    keys = [curses.KEY_DOWN] * 30 + [curses.KEY_RESIZE, ord("\n")]

    def getch(*args):
        key = keys.pop(0)
        if key == curses.KEY_RESIZE:
            stdscr.getmaxyx.return_value = (24, 80)
            mock_win.addstr.reset_mock()
        return key

    mock_win.getch.side_effect = getch
    with patch("curses.newwin", side_effect=sized_newwin):
        select_dialog(stdscr, "Pick", options)

    rows = [c.args[2] for c in mock_win.addstr.call_args_list if "option-" in c.args[2]]
    assert len(rows) == 18
