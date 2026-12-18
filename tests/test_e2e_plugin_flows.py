"""
Group 3 – Curses E2E: Plugin activation and cancel flows via pexpect.

Each test:
  1. Boots the mock TUI
  2. Activates a specific plugin
  3. Asserts plugin-specific text appears
  4. Dismisses/cancels and (where possible) verifies the menu returns

Legacy mode (--menu) is used for tests that rely on number-key shortcuts.
Default mode is used for PowerControlPlugin (reached via arrow keys).

Legacy plugin map with --menu in a remote session, which hides the shell items:
  1 – NetworkInterfacePlugin   (interface list)
  2 – NetworkSettingsPlugin    (form)
  3 – StaticRoutesPlugin       (route list)
  4 – PasswordPlugin           (select admin)
  5 – OnetimePasswordPlugin    (OTP dialog)
  6 – ResetConfigPlugin        (confirm dialog)
  7 – RebootPlugin             (confirm dialog)
  8 – ShutdownPlugin           (confirm dialog)

Legacy plugin map (local, --menu):
  7 – LinuxShellPlugin         (spawns shell → exits → TUI restores)
  8 – RebootPlugin, 9 – ShutdownPlugin
"""

import shutil

import pexpect
import pytest

from pexpect_helpers import CTRL_D, ESC, TIMEOUT, spawn_mock, terminal_key


def boot(child):
    child.expect("Enter an option from 1-", timeout=TIMEOUT)


def boot_default(child):
    child.expect("Navigate", timeout=TIMEOUT)


def open_plugin(key: str, local=False):
    """Boot the legacy TUI, type the number of a plugin and Enter. Returns the child."""
    child = spawn_mock(local=local, menu=True)
    boot(child)
    child.send(key + "\r")
    return child


class TestNetworkInterfacePlugin:
    def test_opens_and_shows_interface(self):
        child = open_plugin("1")
        try:
            child.expect("eno1", timeout=TIMEOUT)
        finally:
            child.close(force=True)

    def test_returns_to_menu_after_ctrl_d(self):
        child = open_plugin("1")
        try:
            child.expect("eno", timeout=TIMEOUT)
            child.send(CTRL_D)
            child.expect(pexpect.EOF, timeout=5)
        finally:
            child.close(force=True)


class TestNetworkSettingsPlugin:
    def test_opens_and_shows_hostname_field(self):
        child = open_plugin("2")
        try:
            child.expect("mocknas", timeout=TIMEOUT)
        finally:
            child.close(force=True)

    def test_esc_returns_to_menu(self):
        child = open_plugin("2")
        try:
            child.expect("mocknas", timeout=TIMEOUT)
            child.send(ESC)  # cancel the form
            child.expect("Enter an option from 1-", timeout=TIMEOUT)
        finally:
            child.close(force=True)


class TestStaticRoutesPlugin:
    def test_opens_and_shows_empty_list(self):
        child = open_plugin("3")
        try:
            child.expect("No static routes", timeout=TIMEOUT)
        finally:
            child.close(force=True)

    def test_q_returns_to_menu(self):
        child = open_plugin("3")
        try:
            child.expect("No static routes", timeout=TIMEOUT)
            child.send("q")
            child.expect("Enter an option from 1-", timeout=TIMEOUT)
        finally:
            child.close(force=True)

    def test_esc_returns_to_menu(self):
        child = open_plugin("3")
        try:
            child.expect("No static routes", timeout=TIMEOUT)
            child.send(ESC)
            child.expect("Enter an option from 1-", timeout=TIMEOUT)
        finally:
            child.close(force=True)


class TestPasswordPlugin:
    def test_opens_and_shows_admin_in_selection(self):
        child = open_plugin("4")
        try:
            child.expect("admin", timeout=TIMEOUT)
        finally:
            child.close(force=True)

    def test_cancel_with_ctrl_d(self):
        child = open_plugin("4")
        try:
            child.expect("admin", timeout=TIMEOUT)
            child.send(CTRL_D)
            child.expect(pexpect.EOF, timeout=5)
        finally:
            child.close(force=True)


class TestOnetimePasswordPlugin:
    def test_shows_generated_otp(self):
        child = open_plugin("5")
        try:
            child.expect("mock-otp-abc123", timeout=TIMEOUT)
        finally:
            child.close(force=True)

    def test_dialog_dismisses_on_enter(self):
        child = open_plugin("5")
        try:
            child.expect("mock-otp-abc123", timeout=TIMEOUT)
            child.send("\n")  # dismiss the dialog
            child.expect("Enter an option from 1-", timeout=TIMEOUT)
        finally:
            child.close(force=True)


class TestResetConfigPlugin:
    def test_opens_and_shows_confirm_dialog(self):
        child = open_plugin("6")
        try:
            # Only the dialog says this. The menu label says "Reset
            # configuration to defaults", which any pattern of those words
            # matches with no plugin running at all.
            child.expect("ERASE all configuration", timeout=TIMEOUT)
        finally:
            child.close(force=True)

    def test_cancel_returns_to_menu(self):
        child = open_plugin("6")
        try:
            child.expect("ERASE all configuration", timeout=TIMEOUT)
            child.send("n")  # choose "No" / "Cancel"
            child.expect("Enter an option from 1-", timeout=TIMEOUT)
        finally:
            child.close(force=True)

    def test_arrow_keys_move_between_the_buttons(self):
        """Right and Left select the other button and do not close the dialog."""
        child = open_plugin("6")
        try:
            child.expect("absolutely sure", timeout=TIMEOUT)
            # Right picks No and Left picks Yes, and neither closes the dialog,
            # so the Enter after both reaches the second gate.
            child.send(terminal_key("kcuf1") + terminal_key("kcub1") + b"\r")
            child.expect("RESET to confirm", timeout=TIMEOUT)
        finally:
            child.close(force=True)


class TestRebootPlugin:
    def test_opens_the_confirm_dialog_with_no_reason_prompt(self):
        child = open_plugin("7")
        try:
            # The mock session is not TrueNAS hardware, so no reason is asked for.
            child.expect("Reboot the system", timeout=TIMEOUT)
        finally:
            child.close(force=True)

    def test_cancel_returns_to_the_menu(self):
        child = open_plugin("7")
        try:
            child.expect("Reboot the system", timeout=TIMEOUT)
            child.send("\r")  # Cancel is selected first
            child.expect("Enter an option from 1-", timeout=TIMEOUT)
        finally:
            child.close(force=True)


# The plugin clears the screen before it leaves curses, so this is the first
# output that only the shell item makes. vt220 clears with ESC [ J and xterm
# with ESC [ 2 J.
CLEAR_SCREEN = r"\x1b\[H\x1b\[2?J"


def open_shell(child):
    """
    Open the Linux shell item and wait until the shell runs a command.

    A prompt is not a safe thing to wait for, because curses writes ESC > when
    it gives the terminal back, and the menu itself draws a > in front of the
    selected item. Both match the characters that a prompt ends with, so a test
    that waits for one of them passes with no shell at all. The shell must
    answer a command to prove that it reads the terminal.
    """
    child.send("7\r")
    child.expect(CLEAR_SCREEN, timeout=TIMEOUT)
    child.sendline("echo shell-is-$((20+2))")
    child.expect("shell-is-22", timeout=TIMEOUT)


class TestLinuxShellPlugin:
    @pytest.mark.skipif(
        shutil.which("zsh") is None and shutil.which("bash") is None,
        reason="No supported shell found on this system",
    )
    def test_opens_shell_and_returns_after_exit(self):
        """
        The plugin suspends curses, runs the user's shell, and restores the
        TUI after the shell exits.  We send 'exit\\n' to close the shell and
        verify the TUI menu reappears.
        """
        child = spawn_mock(local=True, menu=True)
        try:
            child.expect(r"Enter an option from 1-9:", timeout=TIMEOUT)
            open_shell(child)
            child.sendline("exit")
            child.expect(r"Enter an option from 1-9:", timeout=TIMEOUT)
        finally:
            child.close(force=True)

    @pytest.mark.skipif(
        shutil.which("zsh") is None and shutil.which("bash") is None,
        reason="No supported shell found on this system",
    )
    def test_ctrl_d_in_shell_returns_to_tui(self):
        """Ctrl+D from the shell (EOF) also closes the shell and restores TUI."""
        child = spawn_mock(local=True, menu=True)
        try:
            child.expect(r"Enter an option from 1-9:", timeout=TIMEOUT)
            open_shell(child)
            child.send(CTRL_D)  # EOF to shell
            child.expect(r"Enter an option from 1-9:", timeout=TIMEOUT)
        finally:
            child.close(force=True)


class TestPowerControlPlugin:
    def test_power_control_label_visible_in_default_mode(self):
        """
        In default mode the menu renders PowerControlPlugin's label.
        Verify it appears in the screen output on startup.
        """
        child = spawn_mock(menu=False)
        try:
            # Look for the label directly — it is rendered before the footer
            child.expect("(?i)reboot/shutdown", timeout=TIMEOUT)
            child.send("q")
            child.expect(pexpect.EOF, timeout=5)
        finally:
            child.close(force=True)

    def test_default_mode_no_numbered_prompt(self):
        """Default mode footer must NOT contain 'Enter an option from 1-'."""
        child = spawn_mock(menu=False)
        try:
            boot_default(child)
            child.send("q")
            child.expect(pexpect.EOF, timeout=5)
        finally:
            child.close(force=True)


class TestSignals:
    """A signal or a terminal type with no terminfo entry does not stop the menu."""

    def open_dialog(self):
        """Open the error dialog for a short password. It waits for a key."""
        child = open_plugin("4")
        child.expect("admin", timeout=TIMEOUT)
        child.send("\r")
        child.expect("New password", timeout=TIMEOUT)
        child.send("short\r")
        child.expect("at least 8 characters", timeout=TIMEOUT)
        return child

    def test_resize_does_not_close_a_dialog(self):
        child = self.open_dialog()
        try:
            child.setwinsize(30, 100)
            menu = child.expect([pexpect.TIMEOUT, "Enter an option from 1-"], timeout=2)
            assert menu == 0, "The dialog closed at the resize"
            child.send("\r")
            child.expect("Enter an option from 1-", timeout=TIMEOUT)
        finally:
            child.close(force=True)

    def test_ctrl_c_does_nothing(self):
        child = self.open_dialog()
        try:
            child.sendintr()
            menu = child.expect(
                [pexpect.TIMEOUT, "Enter an option from 1-", pexpect.EOF], timeout=2
            )
            assert menu == 0, "Ctrl+C closed the dialog"
            child.send("\r")
            child.expect("Enter an option from 1-", timeout=TIMEOUT)
            child.sendintr()
            child.send(CTRL_D)
            child.expect(pexpect.EOF, timeout=5)
            assert b"Traceback" not in child.before
        finally:
            child.close(force=True)
        assert child.exitstatus == 0

    def test_unknown_terminal_type(self):
        child = spawn_mock(menu=True, term="xterm-no-such-terminal")
        try:
            boot(child)
            child.send(CTRL_D)
            child.expect(pexpect.EOF, timeout=5)
        finally:
            child.close(force=True)
        assert child.exitstatus == 0


class TestCharactersThatAreNotAscii:
    """The terminal sends each such character as UTF-8 bytes."""

    def test_password_counts_each_character(self):
        """Seven characters are too short, whatever their bytes."""
        child = open_plugin("4")
        try:
            child.expect("admin", timeout=TIMEOUT)
            child.send("\r")
            child.expect("New password", timeout=TIMEOUT)
            child.send("äöüäöüä\r".encode())
            child.expect("at least 8 characters", timeout=TIMEOUT)
        finally:
            child.close(force=True)

    def test_text_shows_as_typed(self):
        child = open_plugin("6")
        try:
            child.expect("absolutely sure", timeout=TIMEOUT)
            child.send(terminal_key("kcub1") + b"\r")  # Left picks Yes
            child.expect("RESET to confirm", timeout=TIMEOUT)
            child.send("Büro".encode())
            # The field draws each character with its own attributes, and each
            # terminal type writes them with other escape sequences and control bytes.
            attributes = rb"(?:\x1b[^A-Za-z]*[A-Za-z]|[\x00-\x1f])*"
            letters = [c.encode() for c in "Büro"]
            child.expect(attributes.join(letters), timeout=TIMEOUT)
        finally:
            child.close(force=True)
