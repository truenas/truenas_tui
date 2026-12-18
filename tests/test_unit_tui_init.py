"""Unit tests for truenas_tui/tui/__init__.py — format_error() and HardExit."""

import curses
import errno

import pytest
from truenas_api_client.exc import ValidationErrors

from truenas_tui.tui import (
    HardExit,
    edit_buffer,
    format_error,
    scroll_top,
    set_cursor,
)


def test_format_error_single_line():
    exc = ValueError("something went wrong")
    assert format_error(exc) == "something went wrong"


def test_format_error_multiline():
    exc = ValueError("first non-empty line\nsecond line\nthird line")
    assert format_error(exc) == "first non-empty line\nsecond line\nthird line"


def test_format_error_shows_each_validation_error():
    exc = ValidationErrors(
        [
            ("user.set_password.new_password", "Too short", errno.EINVAL),
            ("user.set_password.old_password", "Wrong password", errno.EPERM),
        ]
    )
    assert format_error(exc) == (
        "[EINVAL] user.set_password.new_password: Too short\n"
        "[EPERM] user.set_password.old_password: Wrong password"
    )


def test_format_error_keeps_a_long_message():
    exc = ValueError("x" * 500)
    assert format_error(exc) == "x" * 500


@pytest.mark.parametrize(
    "exc, text", [(ValueError(""), "ValueError"), (RuntimeError(), "RuntimeError")]
)
def test_format_error_empty_message(exc, text):
    # Empty message falls back to class name
    assert format_error(exc) == text


def test_format_error_whitespace_lines():
    # Blank lines and lines of spaces are dropped.
    exc = ValueError("\n   \nfirst real line\n\nsecond line")
    assert format_error(exc) == "first real line\nsecond line"


def test_format_error_strips_leading_whitespace():
    # Inline whitespace on a line is stripped
    exc = ValueError("  trimmed  ")
    assert format_error(exc) == "trimmed"


def test_hard_exit_is_base_exception():
    assert isinstance(HardExit(), BaseException)


def test_hard_exit_is_not_exception():
    # HardExit must NOT be a subclass of Exception so that broad
    # `except Exception:` handlers do not swallow it.
    assert not isinstance(HardExit(), Exception)


def test_hard_exit_not_caught_by_except_exception():
    caught_by_exception = False
    caught_by_base = False
    try:
        raise HardExit()
    except Exception:
        caught_by_exception = True
    except BaseException:
        caught_by_base = True

    assert not caught_by_exception, "HardExit must not be caught by 'except Exception'"
    assert caught_by_base, "HardExit must be caught by 'except BaseException'"


def test_set_cursor_ignores_terminals_without_cursor_control():
    """curs_set() fails as on vt220, because the test does not call initscr()."""
    set_cursor(0)


def test_scroll_top_keeps_the_selection_on_the_screen():
    assert scroll_top(0, 5, 10, 30) == 0  # Already on the screen
    assert scroll_top(0, 25, 10, 30) == 16  # Down past the last row
    assert scroll_top(16, 20, 10, 30) == 16  # Up inside the screen
    assert scroll_top(16, 3, 10, 30) == 3  # Up past the first row


def test_scroll_top_fills_the_rows_after_the_screen_grows():
    # The list showed items 25 to 30 of 40 in 6 rows, and now it has 18 rows.
    assert scroll_top(25, 30, 18, 40) == 22
    assert scroll_top(5, 8, 18, 12) == 0  # All of the items fit.


def test_edit_buffer_takes_both_backspace_bytes():
    """A serial terminal sends 8 or 127 for Backspace, and vt220 sends 127."""
    for key in (8, 127, curses.KEY_BACKSPACE):
        buf = list("abc")
        assert edit_buffer(buf, 3, key) == 2
        assert buf == list("ab")
