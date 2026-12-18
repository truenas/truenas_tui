"""
Curses E2E on the screen: the header, and where the TUI draws its text after a resize,
on a narrow screen and on a console with no alternate screen. These tests read the
screen of a tmux pane, so they need tmux.
"""

import math
import os
import re
import signal
import time

import pytest

from tmux_screen import TmuxScreen, row_of

pytestmark = pytest.mark.screen

MENU = "Enter an option from 1-"
DIALOG = "at least 8 characters"
PANE = "Refreshes every"  # The last row of the information pane.


def boot(*args, **kwargs):
    """Start the TUI in the numbered menu mode, and wait for the menu."""
    screen = TmuxScreen("--menu", *args, **kwargs)
    try:
        screen.wait_for(MENU)
    except BaseException:
        screen.close()
        raise
    return screen


@pytest.mark.parametrize(
    ("args", "server"), [((), "192.168.1.108"), (("--local",), "local")]
)
def test_header_names_the_system_and_the_user(args, server):
    with boot(*args) as screen:
        header = screen.lines()[0]
    assert re.match(rf" TrueNAS 27\.0\.0 - mocknas \({re.escape(server)}\) ", header)
    assert header.rstrip().endswith("User: admin [FULL_ADMIN]")


@pytest.mark.parametrize(
    ("keys", "text"),
    [
        ((), MENU),
        (("2", "Enter"), "Esc: cancel"),
        (("1", "Enter"), "Navigate  Enter Edit"),
    ],
)
def test_view_draws_itself_at_the_new_size(keys, text):
    """The menu, a form and a list keep their last row at the bottom of the screen."""
    with boot() as screen:
        if keys:
            screen.press(*keys)
        row, _ = screen.wait_for(text)
        screen.resize(30, 100)
        screen.wait_until(
            lambda lines: row_of(lines, text) == row + 6, f"{text!r} on row {row + 6}"
        )


def test_dialog_stays_open_in_the_middle_after_a_resize():
    with boot() as screen:
        screen.wait_for(PANE)
        screen.press("4", "Enter")
        screen.wait_for("admin")
        screen.press("Enter")
        screen.wait_for("New password")
        screen.send("short")
        screen.press("Enter")
        row, _ = screen.wait_for(DIALOG)
        screen.resize(30, 100)
        # The screen has 6 more rows, so the middle moves down by 3. The view under
        # the dialog has the layout of the old size, so the dialog erases it.
        screen.wait_until(
            lambda lines: (
                row_of(lines, DIALOG) == row + 3 and row_of(lines, PANE) is None
            ),
            f"the dialog on row {row + 3} on an empty screen",
        )
        screen.press("Enter")
        screen.wait_until(lambda lines: row_of(lines, DIALOG) is None, "closed dialog")
        screen.wait_for(MENU)


def open_confirm(screen):
    """Item 6 asks to confirm the reset of the configuration."""
    screen.press("6", "Enter")
    return "absolutely sure"


def open_select(screen):
    """Item 4 opens the list of local administrators."""
    screen.press("4", "Enter")
    return "Select Administrator"


def open_input(screen):
    open_select(screen)
    screen.wait_for("Select Administrator")
    screen.press("Enter")
    return "New password"


@pytest.mark.parametrize("open_it", [open_confirm, open_select, open_input])
def test_each_dialog_draws_itself_at_the_new_size(open_it):
    """
    The screen has 6 more rows, so the middle moves down by 3. The view under the
    dialog has the layout of the old size, so the dialog erases it.
    """
    with boot() as screen:
        screen.wait_for(PANE)
        text = open_it(screen)
        row, _ = screen.wait_for(text)
        screen.resize(30, 100)
        screen.wait_until(
            lambda lines: (
                row_of(lines, text) == row + 3 and row_of(lines, PANE) is None
            ),
            f"{text!r} on row {row + 3} on an empty screen",
        )


def test_the_view_draws_itself_at_the_new_size_after_the_dialog_closes():
    """The dialog erased the view at the resize."""
    with boot() as screen:
        screen.wait_for(PANE)
        screen.press("4", "Enter")
        screen.wait_for("Select Administrator")
        screen.resize(30, 100)
        screen.wait_until(lambda lines: row_of(lines, PANE) is None, "an empty screen")
        screen.press("Escape")
        screen.wait_until(
            lambda lines: row_of(lines, MENU) == 29, "the menu on the last row"
        )


def test_the_2fa_setup_screen_draws_itself_at_the_new_size():
    """The operator reads the secret key from this screen."""
    with TmuxScreen() as screen:
        screen.wait_for("Navigate")
        screen.press("Down", "Enter")
        screen.wait_for("Actions:")
        screen.press("Down", "Down", "Enter")
        screen.wait_for("Secret key:")
        screen.resize(30, 100)
        screen.wait_until(
            lambda lines: row_of(lines, "Press Enter to continue") == 29,
            "the hint on the last row of the taller screen",
        )


def test_countdown_follows_the_clock_during_resizes():
    """
    Each resize stops the wait for a key. It must not take a second from the countdown
    or start the countdown again.
    """
    with boot() as screen:
        screen.press("5", "Enter")
        screen.wait_for("mock-otp-abc123")
        start = time.monotonic()
        # tmux sends one SIGWINCH for resizes that come close together.
        for i in range(10):
            screen.resize(25 - i % 2, 80)
            time.sleep(0.3)
        lines = screen.wait_until(
            lambda lines: re.search(r"OK \(\d+s\)", "\n".join(lines)), "countdown"
        )
        elapsed = time.monotonic() - start
        seconds = int(re.search(r"OK \((\d+)s\)", "\n".join(lines)).group(1))
        # The dialog opened before start. The screen can show the number from up to a
        # second before.
        assert 30 - math.ceil(elapsed) - 1 <= seconds <= 30 - math.floor(elapsed) + 2
        assert row_of(lines, "mock-otp-abc123") is not None


def test_r_draws_the_whole_screen_again():
    """Other output, such as a kernel message on a console, can write over the TUI."""
    with boot() as screen:
        screen.write_to_terminal(b"\x1b[1;1HSPOILED SPOILED SPOILED")
        screen.wait_for("SPOILED")
        screen.press("r")
        screen.wait_until(
            lambda lines: "SPOILED" not in lines[0] and "mocknas" in lines[0],
            "header on row 0",
        )


def test_an_escape_sequence_that_terminfo_does_not_know_does_nothing_at_the_menu():
    """
    PuTTY sends ESC [ 1 ~ for Home, which the xterm terminfo entry does not define.
    Esc shows the information pane again, and Home must not. The digit after the
    sequence shows that the menu read past it.
    """
    with boot() as screen:
        screen.wait_for(PANE)
        screen.press("Down")
        screen.wait_until(
            lambda lines: row_of(lines, PANE) is None,
            "the pane with the description of the item",
        )
        screen.send("\x1b[1~3")
        screen.wait_for(": 3")
        assert row_of(screen.lines(), PANE) is None
        screen.send("\x1b")
        screen.wait_for(PANE)


def test_a_resize_draws_the_whole_screen_again():
    """
    curses draws only the rows that it changed, so it does not take away text that
    another program wrote. A resize draws the whole screen again. The size stays the
    same, so that only that redraw can take the text away.
    """
    with boot() as screen:
        screen.write_to_terminal(b"\x1b[1;1HSPOILED SPOILED SPOILED")
        screen.wait_for("SPOILED")
        os.kill(screen.pane_pid(), signal.SIGWINCH)
        screen.wait_until(
            lambda lines: "SPOILED" not in lines[0] and "mocknas" in lines[0],
            "header on row 0",
        )


def test_long_text_stays_on_a_narrow_screen():
    with boot(cols=60) as screen:
        lines = screen.lines()
        assert lines[0].rstrip().endswith("User: admin [FULL_ADMIN]")
        # The end of the long CPU value goes on a row of its own.
        screen.wait_for("threads)")


def test_shell_starts_at_the_top_of_a_console_with_no_alternate_screen():
    """With TERM=linux, the shell must not start under the menu, on the last row."""
    with boot("--local", term="linux") as screen:
        item = re.search(r"(\d+)\. Open Linux Shell", "\n".join(screen.lines())).group(
            1
        )
        screen.send(item)
        screen.press("Enter")
        screen.wait_until(
            lambda lines: (
                row_of(lines, MENU) is None
                and "TrueNAS" not in lines[0]
                and lines[0].strip()
            ),
            "shell prompt on row 0",
        )
        screen.send("exit")
        screen.press("Enter")
        screen.wait_for(MENU)
