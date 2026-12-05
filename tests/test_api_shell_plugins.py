"""
Group 2 – Interface Mapping: LinuxShellPlugin.

The plugin is LOCAL_ONLY and requires no API calls.  Tests verify:
  - Class attribute values (LOCAL_ONLY, REQUIRED_*_ROLES)
  - LinuxShell: pw_shell validated; safe → used directly, unsafe → fallback
               to /usr/bin/zsh; endwin → system → stdscr.refresh order

All real system calls (os.system, curses.endwin, pwd.getpwuid, os.getuid) are patched to avoid side effects.
"""

from unittest.mock import MagicMock, patch

import pytest

from truenas_tui.console import _SAFE_SHELLS
from truenas_tui.plugins.legacy_linux_shell.view import LinuxShellPlugin


class TestLinuxShellPlugin:
    def test_local_only_is_true(self):
        assert LinuxShellPlugin.LOCAL_ONLY is True

    def test_no_required_write_roles(self):
        assert LinuxShellPlugin.REQUIRED_WRITE_ROLES == set()

    def test_has_label(self):
        assert LinuxShellPlugin.LABEL  # non-empty string

    @pytest.mark.parametrize("shell", sorted(_SAFE_SHELLS))
    def test_safe_shell_used_directly(self, shell, local_session, stdscr):
        with (
            patch("os.getuid", return_value=0),
            patch("pwd.getpwuid") as mock_pwd,
            patch("curses.endwin"),
            patch("os.system") as mock_sys,
        ):
            mock_pwd.return_value = MagicMock(pw_shell=shell)
            LinuxShellPlugin().run(stdscr, local_session)

        mock_sys.assert_called_once_with(shell)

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
            patch("os.system") as mock_sys,
        ):
            mock_pwd.return_value = MagicMock(pw_shell=unsafe)
            LinuxShellPlugin().run(stdscr, local_session)

        mock_sys.assert_called_once_with("/usr/bin/zsh")

    def test_getpwuid_exception_falls_back_to_zsh(self, local_session, stdscr):
        with (
            patch("os.getuid", return_value=0),
            patch("pwd.getpwuid", side_effect=KeyError("unknown uid")),
            patch("curses.endwin"),
            patch("os.system") as mock_sys,
        ):
            LinuxShellPlugin().run(stdscr, local_session)

        mock_sys.assert_called_once_with("/usr/bin/zsh")

    def test_endwin_called_before_system(self, local_session, stdscr):
        order = []
        with (
            patch("os.getuid", return_value=0),
            patch("pwd.getpwuid") as mock_pwd,
            patch("curses.endwin", side_effect=lambda: order.append("endwin")),
            patch("os.system", side_effect=lambda s: order.append("system")),
        ):
            mock_pwd.return_value = MagicMock(pw_shell="/usr/bin/zsh")
            LinuxShellPlugin().run(stdscr, local_session)

        assert order.index("endwin") < order.index("system")

    def test_stdscr_refresh_called_after_system(self, local_session, stdscr):
        refresh_order = []
        with (
            patch("os.getuid", return_value=0),
            patch("pwd.getpwuid") as mock_pwd,
            patch("curses.endwin"),
            patch("os.system", side_effect=lambda s: refresh_order.append("system")),
        ):
            mock_pwd.return_value = MagicMock(pw_shell="/usr/bin/zsh")
            stdscr.refresh.side_effect = lambda: refresh_order.append("refresh")
            LinuxShellPlugin().run(stdscr, local_session)

        assert "refresh" in refresh_order
        assert refresh_order.index("system") < refresh_order.index("refresh")

    def test_stdscr_refresh_called_at_least_once(self, local_session, stdscr):
        with (
            patch("os.getuid", return_value=0),
            patch("pwd.getpwuid") as mock_pwd,
            patch("curses.endwin"),
            patch("os.system"),
        ):
            mock_pwd.return_value = MagicMock(pw_shell="/usr/bin/zsh")
            LinuxShellPlugin().run(stdscr, local_session)

        stdscr.refresh.assert_called()


def test_safe_shells_contains_bash():
    assert "/usr/bin/bash" in _SAFE_SHELLS


def test_safe_shells_contains_zsh():
    assert "/usr/bin/zsh" in _SAFE_SHELLS


def test_safe_shells_does_not_contain_fish():
    assert "/usr/bin/fish" not in _SAFE_SHELLS
