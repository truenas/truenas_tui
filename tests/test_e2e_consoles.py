"""
Curses E2E: the TUI on the terminals that TrueNAS users have, such as a serial console
and a terminal that TrueNAS has no terminfo entry for. test_e2e_screen.py checks the screen.
"""

import io
import time

import pexpect
import pytest

from pexpect_helpers import CTRL_D, ESC, TIMEOUT, spawn_mock

MENU = "Enter an option from 1-"
FORM_HINT = "Esc: cancel"


def boot(env=None, menu=True):
    """Start the TUI, record what it writes, and wait for the menu."""
    child = spawn_mock(menu=menu, env=env)
    child.logfile_read = io.BytesIO()
    child.expect(MENU if menu else "Settings", timeout=TIMEOUT)
    return child


def written(child):
    return child.logfile_read.getvalue()


@pytest.mark.parametrize("term", ["", None, "dumb"])
def test_terminal_that_cannot_move_the_cursor(term):
    """With no TERM, or with TERM=dumb, the TUI uses a terminal type that can move the cursor."""
    child = boot({"TERM": term})
    try:
        child.send(CTRL_D)
        child.expect(pexpect.EOF, timeout=5)
        child.close()
        assert child.exitstatus == 0
        assert b"Traceback" not in written(child)
        assert b"\x1b[" in written(child)  # The TUI moves the cursor.
    finally:
        child.close(force=True)


@pytest.mark.parametrize("keys", ["\x1b[1~", "\x1b[4~", "\x1bOH"])
def test_unknown_escape_sequence_does_not_cancel_a_form(keys):
    """PuTTY sends ESC [1~ for Home, and terminfo for xterm does not know it."""
    child = boot()
    try:
        child.send("2\r")
        child.expect(FORM_HINT, timeout=TIMEOUT)
        child.send(keys)
        assert child.expect([MENU, pexpect.TIMEOUT], timeout=1) == 1
        child.send(ESC)
        child.expect(MENU, timeout=TIMEOUT)
    finally:
        child.close(force=True)


def test_esc_and_a_key_that_arrive_together_are_two_keys():
    """Keys that the user types while the TUI is busy arrive together."""
    child = boot()
    try:
        # Esc clears the 1, so that the menu opens item 2.
        child.send("1" + ESC + "2\r")
        child.expect(FORM_HINT, timeout=TIMEOUT)
    finally:
        child.close(force=True)


def test_the_menu_stays_open_when_the_bytes_of_a_character_arrive_apart():
    """get_wch() gives -1 for each part. The menu takes -1 with input as a closed terminal."""
    child = boot()
    try:
        for _ in range(5):
            child.send(b"\xc3")
            time.sleep(0.1)
            child.send(b"\xbc")  # The second byte of the UTF-8 for u with two dots
            time.sleep(0.1)
        child.send("2\r")
        child.expect(FORM_HINT, timeout=TIMEOUT)
    finally:
        child.close(force=True)


@pytest.mark.parametrize("env", [{"TERM": "vt220"}, {"TERM": "xterm", "LC_ALL": "C"}])
def test_only_ascii_for_a_serial_console_or_an_ascii_locale(env):
    """A VT220 cannot show UTF-8, and the C locale is ASCII."""
    child = boot(env)
    try:
        child.send("2\r")
        child.expect(FORM_HINT, timeout=TIMEOUT)
        child.send(ESC)
        child.expect(MENU, timeout=TIMEOUT)
        child.send(CTRL_D)
        child.expect(pexpect.EOF, timeout=5)
        output = written(child)
        assert b"Up/Down Navigate" in output
        assert max(output) < 0x80
    finally:
        child.close(force=True)
