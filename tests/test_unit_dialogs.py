"""
Unit tests for truenas_tui/tui/dialogs.py.

All tests patch curses.newwin to avoid requiring a real terminal.  The mock_win
fixture controls input via getch.side_effect.
"""

import curses
import itertools
from unittest.mock import patch

import pytest

from truenas_tui.tui import HardExit, colors
from truenas_tui.tui.dialogs import (
    center_win,
    confirm_dialog,
    draw_box,
    input_dialog,
    message_dialog,
    restore_screen,
)


def test_draw_box_calls_box(mock_win):
    draw_box(mock_win)
    mock_win.box.assert_called_once()


def test_draw_box_with_title(mock_win):
    mock_win.getmaxyx.return_value = (5, 40)
    draw_box(mock_win, title="My Title")
    mock_win.box.assert_called_once()
    # addstr should have been called for the title
    mock_win.addstr.assert_called()


def test_center_win_position(stdscr, mock_win):
    stdscr.getmaxyx.return_value = (24, 80)
    with patch("curses.newwin", return_value=mock_win) as mock_newwin:
        win = center_win(stdscr, 10, 50)
    # Should compute centered position: y=(24-10)//2=7, x=(80-50)//2=15
    mock_newwin.assert_called_once_with(10, 50, 7, 15)
    assert win is mock_win


def test_restore_screen(stdscr):
    restore_screen(stdscr)
    stdscr.touchwin.assert_called_once()
    stdscr.refresh.assert_called_once()


def test_message_dialog_enter_key(stdscr, mock_win):
    mock_win.getch.side_effect = [ord("\n")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        message_dialog(stdscr, "Title", "Hello world")  # should not raise


def test_message_dialog_space_key(stdscr, mock_win):
    mock_win.getch.side_effect = [ord(" ")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        message_dialog(stdscr, "Info", "Press space")


def test_message_dialog_q_key(stdscr, mock_win):
    mock_win.getch.side_effect = [ord("q")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        message_dialog(stdscr, "Info", "Press q")


def test_message_dialog_esc_key(stdscr, mock_win):
    mock_win.getch.side_effect = [27, -1]  # Esc
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        message_dialog(stdscr, "Info", "Press esc")


def test_message_dialog_ctrl_d(stdscr, mock_win):
    mock_win.getch.side_effect = [4]  # Ctrl+D
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        with pytest.raises(HardExit):
            message_dialog(stdscr, "Title", "Message")


def test_message_dialog_multiline(stdscr, mock_win):
    mock_win.getch.side_effect = [ord("\n")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        message_dialog(stdscr, "Title", "Line 1\nLine 2\nLine 3")
    drawn = [c.args[:3] for c in mock_win.addstr.call_args_list]
    assert (1, 2, "Line 1") in drawn
    assert (2, 2, "Line 2") in drawn
    assert (3, 2, "Line 3") in drawn


def test_message_dialog_timeout_ctrl_d(stdscr, mock_win):
    """Ctrl+D inside the timeout countdown loop raises HardExit."""
    mock_win.getch.side_effect = [4]  # Ctrl+D on first tick
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        with pytest.raises(HardExit):
            message_dialog(stdscr, "Title", "Message", timeout_secs=5)


def test_message_dialog_timeout_key_dismiss(stdscr, mock_win):
    """Any dismiss key inside the timeout loop breaks out."""
    mock_win.getch.side_effect = [ord("q")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        message_dialog(stdscr, "Title", "Message", timeout_secs=5)


def test_message_dialog_timeout_ends_while_a_key_repeats(stdscr, mock_win):
    """A key that is not a dismiss key must not hold a one-time password open."""
    clock = itertools.count(0, 0.6)
    mock_win.getch.side_effect = [ord("x")] * 40
    with (
        patch("curses.newwin", return_value=mock_win),
        patch("truenas_tui.tui.dialogs.time.monotonic", lambda: next(clock)),
    ):
        message_dialog(stdscr, "One-Time Password", "secret", timeout_secs=5)

    assert mock_win.getch.call_count < 40


def test_confirm_dialog_no_is_the_default(stdscr, mock_win):
    """Every caller asks before something that cannot be undone."""
    mock_win.getch.side_effect = [ord("\n")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = confirm_dialog(stdscr, "Confirm", "Are you sure?")
    assert result is False


def test_confirm_dialog_tab_then_enter(stdscr, mock_win):
    """Tab switches to Yes, Enter confirms Yes."""
    mock_win.getch.side_effect = [ord("\t"), ord("\n")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = confirm_dialog(stdscr, "Confirm", "Are you sure?")
    assert result is True


def test_confirm_dialog_y_key(stdscr, mock_win):
    mock_win.getch.side_effect = [ord("y")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = confirm_dialog(stdscr, "Confirm", "Delete?")
    assert result is True


def test_confirm_dialog_n_key(stdscr, mock_win):
    mock_win.getch.side_effect = [ord("n")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = confirm_dialog(stdscr, "Confirm", "Delete?")
    assert result is False


def test_confirm_dialog_esc(stdscr, mock_win):
    mock_win.getch.side_effect = [27, -1]  # Esc → No
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = confirm_dialog(stdscr, "Confirm", "Continue?")
    assert result is False


def test_message_dialog_without_a_timeout_waits_for_a_dismiss_key(stdscr, mock_win):
    """
    The deadline of a dialog with no timeout is already past, so only the test
    of timeout_secs keeps such a dialog on the screen.
    """
    mock_win.getch.side_effect = [curses.KEY_DOWN, ord("x"), ord("\n")]
    with patch("curses.newwin", return_value=mock_win):
        message_dialog(stdscr, "Note", "Press Enter to continue")
    assert mock_win.getch.call_count == 3
    mock_win.timeout.assert_called_once_with(-1)


def test_confirm_dialog_each_arrow_picks_its_own_side(stdscr, mock_win):
    """Yes is drawn on the left, so Left means Yes however often it is pressed."""
    for keys, answer in (
        ([curses.KEY_LEFT], True),
        ([curses.KEY_LEFT, curses.KEY_LEFT], True),
        ([curses.KEY_RIGHT], False),
        ([curses.KEY_RIGHT, curses.KEY_RIGHT], False),
        ([curses.KEY_RIGHT, curses.KEY_LEFT], True),
        ([curses.KEY_LEFT, curses.KEY_RIGHT], False),
    ):
        mock_win.getch.side_effect = [*keys, ord("\n")]
        with patch("curses.newwin", return_value=mock_win):
            assert confirm_dialog(stdscr, "Confirm", "Delete?") is answer, keys


def test_confirm_dialog_a_stray_arrow_cannot_answer_yes(stdscr, mock_win):
    """Right is the direction away from Yes, so it must never reach it."""
    mock_win.getch.side_effect = [curses.KEY_RIGHT] * 5 + [ord("\n")]
    with patch("curses.newwin", return_value=mock_win):
        assert confirm_dialog(stdscr, "Confirm", "Reboot?") is False


def test_confirm_dialog_ctrl_d(stdscr, mock_win):
    mock_win.getch.side_effect = [4]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        with pytest.raises(HardExit):
            confirm_dialog(stdscr, "Confirm", "Exit?")


def test_confirm_dialog_N_key(stdscr, mock_win):
    mock_win.getch.side_effect = [ord("N")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = confirm_dialog(stdscr, "Confirm", "Sure?")
    assert result is False


def test_confirm_dialog_Y_key(stdscr, mock_win):
    mock_win.getch.side_effect = [ord("Y")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = confirm_dialog(stdscr, "Confirm", "Sure?")
    assert result is True


def test_message_dialog_wraps_long_lines(stdscr, mock_win, sized_newwin):
    """The end of a long error message must not be cut off."""
    stdscr.getmaxyx.return_value = (24, 80)
    words = " ".join(f"word{i}" for i in range(40))
    mock_win.getch.side_effect = [ord("\n")]
    with patch("curses.newwin", side_effect=sized_newwin) as newwin:
        message_dialog(stdscr, "Error", words)
    height, width = newwin.call_args.args[:2]
    assert width <= 78
    drawn = ""
    for call in mock_win.addstr.call_args_list:
        drawn += call.args[2]
    assert "word0" in drawn and "word39" in drawn
    assert height > 6  # More than one line of text.


def test_message_dialog_fits_on_the_screen(stdscr, mock_win):
    """The OK button must be inside the window when the message is too long."""
    stdscr.getmaxyx.return_value = (12, 80)
    mock_win.getch.side_effect = [ord("\n")]
    with patch("curses.newwin", return_value=mock_win) as newwin:
        message_dialog(stdscr, "Error", "\n".join(["line"] * 50))
    height = newwin.call_args.args[0]
    button_rows = []
    for call in mock_win.addstr.call_args_list:
        if call.args[2] == "[ OK ]":
            button_rows.append(call.args[0])
    assert height <= 12
    assert button_rows and max(button_rows) < height


def test_input_dialog_simple_entry(stdscr, mock_win):
    # Type 'hello' then Enter
    keys = [ord("h"), ord("e"), ord("l"), ord("l"), ord("o"), ord("\n")]
    mock_win.get_wch.side_effect = keys
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = input_dialog(stdscr, "Title", "Enter text:")
    assert result == "hello"


def test_input_dialog_esc(stdscr, mock_win):
    mock_win.get_wch.side_effect = [27, curses.error]  # Esc, and then no key
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = input_dialog(stdscr, "Title", "Enter text:")
    assert result is None


def test_input_dialog_ctrl_d(stdscr, mock_win):
    mock_win.get_wch.side_effect = [4]  # Ctrl+D
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        with pytest.raises(HardExit):
            input_dialog(stdscr, "Title", "Enter text:")


def test_input_dialog_backspace(stdscr, mock_win):
    # Type 'hi', backspace, type 'x', Enter
    keys = [ord("h"), ord("i"), curses.KEY_BACKSPACE, ord("x"), ord("\n")]
    mock_win.get_wch.side_effect = keys
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = input_dialog(stdscr, "Title", "Enter:")
    assert result == "hx"


def test_input_dialog_ctrl_u_clears(stdscr, mock_win):
    keys = [ord("a"), ord("b"), ord("c"), 21, ord("\n")]  # Ctrl+U = 21
    mock_win.get_wch.side_effect = keys
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = input_dialog(stdscr, "Title", "Enter:")
    assert result == ""


@pytest.mark.parametrize("home, end", [(1, 5), (curses.KEY_HOME, curses.KEY_END)])
def test_input_dialog_home_end(stdscr, mock_win, home, end):
    # Type 'b', go home, type 'a', go to the end, type 'c', Enter. 1 is Ctrl+A and
    # 5 is Ctrl+E.
    keys = [ord("b"), home, ord("a"), end, ord("c"), ord("\n")]
    mock_win.get_wch.side_effect = keys
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = input_dialog(stdscr, "Title", "Enter:")
    assert result == "abc"


def test_input_dialog_default_value(stdscr, mock_win):
    # Press Enter immediately to accept default
    mock_win.get_wch.side_effect = [ord("\n")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = input_dialog(stdscr, "Title", "Enter:", default="prefilled")
    assert result == "prefilled"


def test_input_dialog_secret_keeps_characters_that_are_not_ascii(stdscr, mock_win):
    """A password can have any character. get_wch() returns each one as a str."""
    mock_win.get_wch.side_effect = [*"Grüße-2026!", "\n"]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = input_dialog(stdscr, "Title", "Password:", secret=True)
    assert result == "Grüße-2026!"


def test_input_dialog_secret_mode_accepts_ascii(stdscr, mock_win):
    keys = [ord("p"), ord("a"), ord("s"), ord("s"), ord("\n")]
    mock_win.get_wch.side_effect = keys
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = input_dialog(stdscr, "Title", "Password:", secret=True)
    assert result == "pass"


def test_input_dialog_keeps_characters_that_are_not_ascii(stdscr, mock_win):
    mock_win.get_wch.side_effect = [*"Büro", "\n"]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = input_dialog(stdscr, "Title", "Enter:", secret=False)
    assert result == "Büro"


def test_input_dialog_left_right_cursor(stdscr, mock_win):
    # Type 'ab', go left twice and right once, type 'x', Enter → 'axb'
    keys = [
        ord("a"),
        ord("b"),
        curses.KEY_LEFT,
        curses.KEY_LEFT,
        curses.KEY_RIGHT,
        ord("x"),
        ord("\n"),
    ]
    mock_win.get_wch.side_effect = keys
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = input_dialog(stdscr, "Title", "Enter:")
    assert result == "axb"


def test_input_dialog_delete_key(stdscr, mock_win):
    # Type 'ab', go left, delete (KEY_DC), Enter → 'a'
    keys = [ord("a"), ord("b"), curses.KEY_LEFT, curses.KEY_DC, ord("\n")]
    mock_win.get_wch.side_effect = keys
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        result = input_dialog(stdscr, "Title", "Enter:")
    assert result == "a"


def test_dialog_button_follows_theme(stdscr, mock_win, monkeypatch):
    """High contrast theme adds reverse video to the dialog button."""
    monkeypatch.setattr(colors, "active_theme", "high_contrast")
    mock_win.getch.side_effect = [ord("\n")]
    with (
        patch("curses.newwin", return_value=mock_win),
    ):
        message_dialog(stdscr, "Title", "Hello")
    button_calls = []
    for c in mock_win.addstr.call_args_list:
        if c.args[2] == "[ OK ]":
            button_calls.append(c)
    assert len(button_calls) == 1
    assert button_calls[0].args[3] & curses.A_REVERSE


def test_input_dialog_hides_a_secret_as_it_is_typed(stdscr, mock_win):
    """A password typed on a console must not reach the screen in clear."""
    mock_win.get_wch.side_effect = ["h", "u", "n", ord("\n")]
    with patch("curses.newwin", return_value=mock_win):
        result = input_dialog(stdscr, "Password", "New password:", secret=True)

    assert result == "hun"
    texts = [c.args[2] for c in mock_win.addstr.call_args_list if len(c.args) > 2]
    assert any(t.startswith("***") for t in texts)
    assert not any("hun" in t for t in texts)


def test_confirm_dialog_wraps_a_long_line(stdscr, mock_win):
    """
    The reason for a reboot has no length limit, and the operator confirms the
    reason the system is given.
    """
    reason = (
        "Replacing the failed NVMe in bay 7 and reseating the HBA cable "
        "before the maintenance window closes at 02:00"
    )
    mock_win.getch.side_effect = [ord("\n")]
    with patch("curses.newwin", return_value=mock_win):
        confirm_dialog(stdscr, "Rebooting", f"Reboot the system?\n\nReason: {reason}")
    drawn = [c.args[2] for c in mock_win.addstr.call_args_list if len(c.args) > 2]
    assert any("02:00" in line for line in drawn)
    assert all(len(line) <= 80 for line in drawn)


def test_input_dialog_shows_the_start_of_the_value_after_the_screen_grows(
    stdscr, mock_win, sized_newwin
):
    """
    The field is 60 columns wide at 80 columns. It shows 59 characters of the value,
    and the cursor takes the last column.
    """
    stdscr.getmaxyx.return_value = (24, 50)
    keys = list("abcdefghij" * 7) + [curses.KEY_RESIZE, "\n"]

    def get_wch(*args):
        key = keys.pop(0)
        if key == curses.KEY_RESIZE:
            stdscr.getmaxyx.return_value = (24, 80)
            mock_win.addstr.reset_mock()
        return key

    mock_win.get_wch.side_effect = get_wch
    with patch("curses.newwin", side_effect=sized_newwin):
        input_dialog(stdscr, "Change Password", "New password for admin:")

    field = [c.args[2] for c in mock_win.addstr.call_args_list if len(c.args) == 4]
    assert len(field[-1].rstrip()) == 59


def test_input_dialog_keeps_the_field_inside_a_short_box(
    stdscr, mock_win, sized_newwin
):
    """On a screen of four rows the field is between the title and the hint."""
    stdscr.getmaxyx.return_value = (4, 60)
    mock_win.get_wch.side_effect = ["\n"]
    with patch("curses.newwin", side_effect=sized_newwin):
        input_dialog(stdscr, "Confirm Reset", "Type RESET to confirm:", default="RESET")

    rows = [
        c.args[0]
        for c in mock_win.addstr.call_args_list
        if len(c.args) > 2 and c.args[2].startswith("RESET")
    ]
    assert rows == [1]
