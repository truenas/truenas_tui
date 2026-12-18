"""
Run the mock TUI in tmux and read what the terminal shows.

tmux keeps the screen of its pane, so a test can check where text is on the screen. A
check of the output with pexpect cannot do this, because curses often writes only the
characters that changed. Set TEST_TERM to change the TERM of the TUI, as with
pexpect_helpers. The line characters show as q and x, except with linux and
tmux-256color.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time

import pytest

from pexpect_helpers import SCRIPT, TIMEOUT

__all__ = ("TmuxScreen", "row_of")


def row_of(lines, text):
    """Return the first row that has text, or None."""
    return next((row for row, line in enumerate(lines) if text in line), None)


class TmuxScreen:
    """
    The mock TUI in a tmux server of its own, in a terminal of rows and cols. args go
    to run_mock_tui.py. env changes the environment of the TUI, and a value of None
    removes a variable.
    """

    def __init__(self, *args, rows=24, cols=80, term=None, env=None):
        if shutil.which("tmux") is None:
            pytest.fail(
                "These tests need tmux. Install tmux, or leave out the tests with "
                "-m 'not screen'.",
                pytrace=False,
            )
        # tmux does not remove its socket when it stops, so keep it in a directory
        # that close() removes.
        self.directory = tempfile.TemporaryDirectory(prefix="truenas-tui-tmux-")
        self.socket = os.path.join(self.directory.name, "socket")
        changes = {"TERM": term or os.environ.get("TEST_TERM", "xterm"), **(env or {})}
        # env takes its options only before the first NAME=VALUE.
        command = ["env"]
        command += [
            f"--unset={name}" for name, value in changes.items() if value is None
        ]
        command += [
            f"{name}={value}" for name, value in changes.items() if value is not None
        ]
        command += [sys.executable, SCRIPT, *args]
        self.tmux("new-session", "-d", "-x", str(cols), "-y", str(rows), "--", *command)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()

    def tmux(self, *args):
        """Run a tmux command on the server of this screen, and return what it prints."""
        environ = {name: value for name, value in os.environ.items() if name != "TMUX"}
        # -u makes tmux print UTF-8 also when the locale is not UTF-8. -f /dev/null
        # leaves out the tmux configuration of the user.
        result = subprocess.run(
            ["tmux", "-u", "-S", self.socket, "-f", "/dev/null", *args],
            env=environ,
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout

    def lines(self):
        """Return each row of the screen as text."""
        return self.tmux("capture-pane", "-p").splitlines()

    def cursor(self):
        """Return the row and the column of the cursor."""
        x, y = self.tmux("display-message", "-p", "#{cursor_x} #{cursor_y}").split()
        return int(y), int(x)

    def send(self, text):
        """Send text as the user types it."""
        self.tmux("send-keys", "-l", text)

    def press(self, *keys):
        """Send keys by their tmux names, such as Enter, Escape, Down or C-d."""
        self.tmux("send-keys", *keys)

    def resize(self, rows, cols):
        """Change the size of the terminal. The TUI gets SIGWINCH."""
        self.tmux("resize-window", "-x", str(cols), "-y", str(rows))

    def pane_pid(self):
        """Return the process ID of the TUI, which tmux started in the pane."""
        return int(self.tmux("display-message", "-p", "#{pane_pid}"))

    def write_to_terminal(self, data):
        """Write data to the terminal, as a kernel message does on a console."""
        tty = self.tmux("display-message", "-p", "#{pane_tty}").strip()
        with open(tty, "wb") as f:
            f.write(data)

    def wait_until(self, check, what, timeout=TIMEOUT):
        """Read the screen until check(lines) is true. After timeout, fail and show the screen."""
        deadline = time.monotonic() + timeout
        while True:
            lines = self.lines()
            if check(lines):
                return lines
            if time.monotonic() > deadline:
                screen = "\n".join(f"{row:2} |{line}" for row, line in enumerate(lines))
                pytest.fail(f"No {what} after {timeout}s. The screen:\n{screen}")
            time.sleep(0.05)

    def wait_for(self, text, timeout=TIMEOUT):
        """Wait until text is on the screen, and return the row and the column where it starts."""
        lines = self.wait_until(
            lambda lines: row_of(lines, text) is not None, repr(text), timeout
        )
        row = row_of(lines, text)
        return row, lines[row].index(text)

    def close(self):
        """Stop the tmux server, which also stops the TUI."""
        try:
            self.tmux("kill-server")
        except subprocess.CalledProcessError:
            pass  # The server stopped when the TUI exited.
        self.directory.cleanup()
