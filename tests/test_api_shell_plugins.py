"""
Group 2 – Interface Mapping: LinuxShellPlugin.

The plugin is LOCAL_ONLY and requires no API calls.  Tests verify:
  - Class attribute values (LOCAL_ONLY, REQUIRED_*_ROLES)
  - LinuxShell uses pw_shell when it is safe, and /usr/bin/zsh when it is not.
  - LinuxShell calls clear, endwin, the shell and refresh in that order.

All real system calls (subprocess.run, curses.endwin, pwd.getpwuid, os.getuid) are patched to avoid side effects.
"""

from unittest.mock import MagicMock, patch

import pytest

from truenas_tui.console import SAFE_SHELLS
from truenas_tui.plugins.legacy_linux_shell.view import LinuxShellPlugin


@pytest.fixture(autouse=True)
def no_terminfo():
    """
    Make curses.tigetstr() give the same result in each test. It needs setupterm(),
    which only some tests call.
    """
    with patch("curses.tigetstr", return_value=None):
        yield


class TestLinuxShellPlugin:
    def test_local_only_is_true(self):
        assert LinuxShellPlugin.LOCAL_ONLY is True

    def test_no_required_write_roles(self):
        assert LinuxShellPlugin.REQUIRED_WRITE_ROLES == set()

    def test_has_label(self):
        assert LinuxShellPlugin.LABEL  # non-empty string

    @pytest.mark.parametrize("shell", sorted(SAFE_SHELLS))
    def test_safe_shell_used_directly(self, shell, local_session, stdscr):
        with (
            patch("os.getuid", return_value=0),
            patch("pwd.getpwuid") as mock_pwd,
            patch("curses.endwin"),
            patch("os.chdir"),
            patch("subprocess.run") as mock_sys,
        ):
            mock_pwd.return_value = MagicMock(pw_shell=shell)
            LinuxShellPlugin().run(stdscr, local_session)

        mock_sys.assert_called_once_with([shell])

    @pytest.mark.parametrize(
        "unsafe",
        [
            "/usr/bin/fish",
            "/usr/bin/tcsh",
            "/usr/bin/csh",
            "/usr/local/bin/fish",
            "/bin/login",
            "",
        ],
    )
    def test_unsafe_shell_falls_back_to_zsh(self, unsafe, local_session, stdscr):
        with (
            patch("os.getuid", return_value=0),
            patch("pwd.getpwuid") as mock_pwd,
            patch("curses.endwin"),
            patch("os.chdir"),
            patch("subprocess.run") as mock_sys,
        ):
            mock_pwd.return_value = MagicMock(pw_shell=unsafe)
            LinuxShellPlugin().run(stdscr, local_session)

        mock_sys.assert_called_once_with(["/usr/bin/zsh"])

    def test_getpwuid_exception_falls_back_to_zsh(self, local_session, stdscr):
        with (
            patch("os.getuid", return_value=0),
            patch("pwd.getpwuid", side_effect=KeyError("unknown uid")),
            patch("curses.endwin"),
            patch("os.chdir"),
            patch("subprocess.run") as mock_sys,
        ):
            LinuxShellPlugin().run(stdscr, local_session)

        mock_sys.assert_called_once_with(["/usr/bin/zsh"])

    @pytest.mark.parametrize("error", [None, FileNotFoundError()])
    def test_shell_starts_in_the_home_directory(self, error, local_session, stdscr):
        user = MagicMock(pw_shell="/usr/bin/zsh", pw_dir="/root")
        with (
            patch("os.getuid", return_value=0),
            patch("pwd.getpwuid", return_value=user),
            patch("curses.endwin"),
            patch("os.chdir", side_effect=error) as chdir,
            patch("subprocess.run") as mock_sys,
        ):
            LinuxShellPlugin().run(stdscr, local_session)

        chdir.assert_called_once_with("/root")
        mock_sys.assert_called_once_with(["/usr/bin/zsh"])

    def test_menu_cleared_before_the_shell(self, local_session, stdscr):
        order = []
        stdscr.clear.side_effect = lambda: order.append("clear")
        stdscr.refresh.side_effect = lambda: order.append("refresh")
        with (
            patch("os.getuid", return_value=0),
            patch("pwd.getpwuid") as mock_pwd,
            patch("curses.endwin", side_effect=lambda: order.append("endwin")),
            patch("os.chdir"),
            patch("subprocess.run", side_effect=lambda args: order.append("shell")),
        ):
            mock_pwd.return_value = MagicMock(pw_shell="/usr/bin/zsh")
            LinuxShellPlugin().run(stdscr, local_session)

        assert order == ["clear", "refresh", "endwin", "shell", "refresh"]

    @pytest.mark.parametrize(
        ("smcup", "written"), [(None, [b"\x1b[H"]), (b"\x1b[?1049h", [])]
    )
    def test_shell_starts_at_the_top_of_the_console(
        self, smcup, written, local_session, stdscr
    ):
        """The Linux console has no alternate screen, and endwin leaves the cursor
        on the last line."""
        caps = {"smcup": smcup, "home": b"\x1b[H"}
        with (
            patch("curses.tigetstr", side_effect=caps.get),
            patch("os.getuid", return_value=0),
            patch("pwd.getpwuid") as mock_pwd,
            patch("curses.endwin"),
            patch("os.chdir"),
            patch("os.write") as write,
            patch("subprocess.run"),
        ):
            mock_pwd.return_value = MagicMock(pw_shell="/usr/bin/zsh")
            LinuxShellPlugin().run(stdscr, local_session)

        assert [c.args[1] for c in write.call_args_list] == written


def test_safe_shells_contains_bash():
    assert "/usr/bin/bash" in SAFE_SHELLS


def test_safe_shells_contains_zsh():
    assert "/usr/bin/zsh" in SAFE_SHELLS


def test_safe_shells_does_not_contain_fish():
    assert "/usr/bin/fish" not in SAFE_SHELLS
