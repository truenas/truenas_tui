"""
Group 3 – Curses E2E: Menu navigation via pexpect.

Spawns run_mock_tui.py as a subprocess through a real pty and interacts
with the TUI using pexpect patterns.  Does not test any plugin internals —
only the main view shell behavior.

Legacy mode (--menu):
  Remote: 8 plugins numbered 1-8, footer "1-8:"
  Local:  9 plugins (indices 1-9), footer "1-9:"

Default mode (no --menu):
  Remote: 3 plugins (Network sub-menu, My Account, Power Control), no numbered footer prompt
  Local:  3 plugins, no numbered footer prompt
"""

import pexpect

from pexpect_helpers import CTRL_D, TIMEOUT, spawn_mock, terminal_key


def boot_legacy(child):
    """Wait for the legacy TUI menu footer to appear."""
    child.expect("Enter an option from 1-", timeout=TIMEOUT)


def boot_default(child):
    """Wait for the default mode TUI to appear (no numbered footer)."""
    child.expect("Navigate", timeout=TIMEOUT)


class TestFooterOptionCount:
    def test_legacy_remote_shows_1_to_8(self):
        """Legacy remote: the two shell items are hidden, footer shows 1-8."""
        child = spawn_mock(menu=True)
        try:
            child.expect(r"Enter an option from 1-8:", timeout=TIMEOUT)
        finally:
            child.close(force=True)

    def test_legacy_local_shows_1_to_9(self):
        """Legacy local: all 9 items visible, footer shows 1-9."""
        child = spawn_mock(local=True, menu=True)
        try:
            child.expect(r"Enter an option from 1-9:", timeout=TIMEOUT)
        finally:
            child.close(force=True)

    def test_default_mode_has_no_numbered_prompt(self):
        """Default mode footer has no numbered prompt."""
        child = spawn_mock()
        try:
            # The footer shows the prompt before the keys.
            child.expect("Navigate", timeout=TIMEOUT)
            assert b"Enter an option" not in child.before
            child.send("q")
            child.expect(pexpect.EOF, timeout=5)
        finally:
            child.close(force=True)

    def test_default_mode_footer_shows_settings_hint(self):
        """Default mode footer advertises the 's Settings' hotkey."""
        child = spawn_mock()
        try:
            child.expect("Settings", timeout=TIMEOUT)
            child.send("q")
            child.expect(pexpect.EOF, timeout=5)
        finally:
            child.close(force=True)


class TestExitPaths:
    def test_q_does_not_quit_in_menu_mode(self):
        """In menu mode q does not quit. The menu still opens an item after it."""
        child = spawn_mock(menu=True)
        try:
            boot_legacy(child)
            child.send("q")
            child.send("5\r")
            child.expect("mock-otp-abc123", timeout=TIMEOUT)
        finally:
            child.close(force=True)

    def test_ctrl_d_exits_from_inside_plugin(self):
        child = spawn_mock(menu=True)
        try:
            boot_legacy(child)
            child.send("1\r")  # activate first plugin
            child.send(CTRL_D)
            child.expect(pexpect.EOF, timeout=5)
        finally:
            child.close(force=True)

    def test_q_exits_default_mode(self):
        child = spawn_mock()
        try:
            boot_default(child)
            child.send("q")
            child.expect(pexpect.EOF, timeout=5)
        finally:
            child.close(force=True)


class TestNumberKeyNavigation:
    def test_key_1_activates_first_plugin(self):
        """Typing '1' and Enter opens the first legacy item (network interfaces)."""
        child = spawn_mock(menu=True)
        try:
            boot_legacy(child)
            child.send("1\r")
            child.expect("eno", timeout=TIMEOUT)
        finally:
            child.close(force=True)


class TestArrowKeyNavigation:
    def test_down_and_enter_activates_the_selected_item(self):
        """In --menu mode, Enter opens the item that the arrow keys selected (OTP)."""
        child = spawn_mock(menu=True)
        try:
            boot_legacy(child)
            child.send(terminal_key("kcud1") * 4 + b"\r")
            child.expect("mock-otp-abc123", timeout=TIMEOUT)
        finally:
            child.close(force=True)


class TestRefreshKey:
    def test_r_key_does_not_crash(self):
        """The TUI stays alive after 'r' refreshes the system information."""
        child = spawn_mock(menu=True)
        try:
            boot_legacy(child)
            child.send("r")
            boot_legacy(child)  # r draws the whole screen again.
            child.send(CTRL_D)
            child.expect(pexpect.EOF, timeout=5)
        finally:
            child.close(force=True)
        assert child.exitstatus == 0


class TestTerminalSize:
    def test_narrow_terminal_does_not_crash(self):
        child = spawn_mock(menu=True, cols=40, rows=12)
        try:
            child.expect("Enter an option from 1-", timeout=TIMEOUT)
            child.send(CTRL_D)
            child.expect(pexpect.EOF, timeout=5)
        finally:
            child.close(force=True)

    def test_wide_terminal_does_not_crash(self):
        child = spawn_mock(menu=True, cols=220, rows=50)
        try:
            child.expect("Enter an option from 1-", timeout=TIMEOUT)
            child.send(CTRL_D)
            child.expect(pexpect.EOF, timeout=5)
        finally:
            child.close(force=True)
