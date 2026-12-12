"""Unit tests for truenas_tui/tui/__init__.py — format_error() and HardExit."""

import curses
import errno
from unittest.mock import patch

import pytest
from truenas_api_client.exc import ValidationErrors

from truenas_tui.tui import HardExit, format_error, scroll_top, set_cursor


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


def test_format_error_empty_message():
    exc = ValueError("")
    # Empty message falls back to class name
    assert format_error(exc) == "ValueError"


def test_format_error_whitespace_lines():
    # Blank lines and lines of spaces are dropped.
    exc = ValueError("\n   \nfirst real line\n\nsecond line")
    assert format_error(exc) == "first real line\nsecond line"


def test_format_error_strips_leading_whitespace():
    # Inline whitespace on a line is stripped
    exc = ValueError("  trimmed  ")
    assert format_error(exc) == "trimmed"


def test_format_error_exception_subclass():
    exc = RuntimeError("runtime issue")
    assert format_error(exc) == "runtime issue"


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


def test_hard_exit_can_be_raised_and_caught():
    with pytest.raises(HardExit):
        raise HardExit()


def test_set_cursor_ignores_terminals_without_cursor_control():
    """vt220 on the serial console: curs_set() fails."""
    with patch("curses.curs_set", side_effect=curses.error("ERR")) as curs_set:
        set_cursor(0)
    curs_set.assert_called_once_with(0)


def test_scroll_top_keeps_the_selection_on_the_screen():
    assert scroll_top(0, 5, 10) == 0  # Already on the screen
    assert scroll_top(0, 25, 10) == 16  # Down past the last row
    assert scroll_top(16, 20, 10) == 16  # Up inside the screen
    assert scroll_top(16, 3, 10) == 3  # Up past the first row
