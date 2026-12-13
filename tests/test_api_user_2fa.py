"""
Group 2 - Interface Mapping: the two-factor authentication screen of My
Account, and the QR code tool it runs.
"""

import curses
from unittest.mock import MagicMock, patch

import pytest

from truenas_tui.plugins.my_account.view import (
    MyAccountPlugin,
    extract_secret,
    find_qr_tool,
    qr_argv,
    render_qr,
)

MA = "truenas_tui.plugins.my_account.view"


class TestMyAccountPlugin2FA:
    """Tests for 2FA set-up, renewal, and disable flows in MyAccountPlugin."""

    @pytest.fixture(autouse=True)
    def patch_curses(self):
        """Patch curses drawing primitives so no real terminal is required."""
        with (
            patch("curses.doupdate"),
            patch(f"{MA}.pair", return_value=0),
        ):
            yield

    def test_setup_2fa_calls_renew(self, recording_session, stdscr):
        """Activating 'Set up two-factor authentication' calls USER_RENEW_2FA_SECRET."""
        # Default mock has secret_configured=False → "Set up 2FA" is at index 2.
        # Navigate: DOWN × 2, Enter to activate, Enter to dismiss QR screen, q to exit.
        stdscr.getch.side_effect = [
            curses.KEY_DOWN,
            curses.KEY_DOWN,
            ord("\n"),  # activate
            ord("\n"),  # dismiss show_2fa_setup
            ord("q"),  # exit main loop
        ]
        with (
            patch(f"{MA}.find_qr_tool", return_value="/usr/bin/qr"),
            patch(f"{MA}.render_qr", return_value="QR\n"),
            patch(f"{MA}.message_dialog"),
        ):
            MyAccountPlugin().run(stdscr, recording_session)

        assert recording_session.was_called("user.renew_2fa_secret")

    def test_setup_2fa_params(self, recording_session, stdscr):
        """USER_RENEW_2FA_SECRET is called with username and correct options dict."""
        stdscr.getch.side_effect = [
            curses.KEY_DOWN,
            curses.KEY_DOWN,
            ord("\n"),
            ord("\n"),
            ord("q"),
        ]
        with (
            patch(f"{MA}.find_qr_tool", return_value="/usr/bin/qr"),
            patch(f"{MA}.render_qr", return_value="QR\n"),
            patch(f"{MA}.message_dialog"),
        ):
            MyAccountPlugin().run(stdscr, recording_session)

        (args, _) = recording_session.called_with("user.renew_2fa_secret")[0]
        assert args[0] == recording_session.username
        assert args[1] == {"otp_digits": 6, "interval": 30}

    def test_disable_2fa_calls_unset(self, recording_session, stdscr):
        """Confirming 'Disable two-factor authentication' calls USER_UNSET_2FA_SECRET."""
        recording_session.override(
            "auth.me",
            {
                **recording_session.me,
                "two_factor_config": {
                    "secret_configured": True,
                    "provisioning_uri": None,
                    "interval": 30,
                    "otp_digits": 6,
                },
            },
        )
        # two_fa_configured=True → actions: Change pw(0), OTP(1), Renew(2), Disable(3)
        stdscr.getch.side_effect = [
            curses.KEY_DOWN,
            curses.KEY_DOWN,
            curses.KEY_DOWN,
            ord("\n"),  # activate "Disable two-factor authentication"
            ord("q"),  # exit after action completes
        ]
        with (
            patch(f"{MA}.find_qr_tool", return_value="/usr/bin/qr"),
            patch(f"{MA}.confirm_dialog", return_value=True),
            patch(f"{MA}.message_dialog"),
        ):
            MyAccountPlugin().run(stdscr, recording_session)

        assert recording_session.was_called("user.unset_2fa_secret")

    def test_disable_2fa_cancel_skips_unset(self, recording_session, stdscr):
        """Cancelling the confirm dialog does NOT call USER_UNSET_2FA_SECRET."""
        recording_session.override(
            "auth.me",
            {
                **recording_session.me,
                "two_factor_config": {
                    "secret_configured": True,
                    "provisioning_uri": None,
                    "interval": 30,
                    "otp_digits": 6,
                },
            },
        )
        stdscr.getch.side_effect = [
            curses.KEY_DOWN,
            curses.KEY_DOWN,
            curses.KEY_DOWN,
            ord("\n"),  # activate "Disable two-factor authentication"
            ord("q"),  # exit
        ]
        with (
            patch(f"{MA}.find_qr_tool", return_value="/usr/bin/qr"),
            patch(f"{MA}.confirm_dialog", return_value=False),
            patch(f"{MA}.message_dialog"),
        ):
            MyAccountPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("user.unset_2fa_secret")

    def test_2fa_status_is_read_again_after_a_change(self, recording_session, stdscr):
        """The 2FA row and the actions show the state after the change."""
        stdscr.getch.side_effect = [
            curses.KEY_DOWN,
            curses.KEY_DOWN,
            ord("\n"),  # activate "Set up two-factor authentication"
            ord("\n"),  # dismiss show_2fa_setup
            ord("q"),
        ]
        with (
            patch(f"{MA}.find_qr_tool", return_value=None),
            patch(f"{MA}.message_dialog"),
        ):
            MyAccountPlugin().run(stdscr, recording_session)

        assert len(recording_session.called_with("auth.me")) == 2

    def test_null_2fa_config_shows_unknown(self, recording_session, stdscr):
        """auth.me gives null when middleware cannot read the 2FA configuration."""
        recording_session.override(
            "auth.me", {**recording_session.me, "two_factor_config": None}
        )
        stdscr.getch.side_effect = [ord("q")]
        MyAccountPlugin().run(stdscr, recording_session)

        texts = [c.args[2] for c in stdscr.addstr.call_args_list]
        assert "Unknown" in texts

    def test_full_admin_roles_fit_on_the_screen(self, recording_session, stdscr):
        """auth.me gives FULL_ADMIN and every role that it includes."""
        roles = ["FULL_ADMIN", "READONLY_ADMIN", "ACCOUNT_WRITE", "ACCOUNT_READ"]
        recording_session.override(
            "auth.me", {**recording_session.me, "privilege": {"roles": roles}}
        )
        stdscr.getch.side_effect = [ord("q")]
        MyAccountPlugin().run(stdscr, recording_session)

        texts = [c.args[2] for c in stdscr.addstr.call_args_list]
        assert "FULL_ADMIN" in texts
        assert not any("ACCOUNT_WRITE" in t for t in texts)

    def test_extract_secret(self):
        """extract_secret returns the 'secret' query parameter from an otpauth URI."""
        uri = (
            "otpauth://totp/admin%40TrueNAS"
            "?secret=JBSWY3DPEBWW64TM&issuer=iXsystems&digits=6&period=30"
        )
        assert extract_secret(uri) == "JBSWY3DPEBWW64TM"

    def test_find_qr_tool_none_when_absent(self):
        """find_qr_tool returns None when neither qr nor qrcode-terminal is on PATH."""
        with patch("shutil.which", return_value=None):
            assert find_qr_tool() is None

    def test_render_qr_keeps_the_secret_off_the_command_line(self):
        """The process table is readable, so the URI goes in on stdin."""
        uri = "otpauth://totp/x?secret=JBSWY3DPEBLW64TMMQ"
        with patch(f"{MA}.subprocess.run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = "##  ##\n"
            render_qr(uri, "/usr/bin/qr")

        argv = run.call_args.args[0]
        assert all(uri not in arg for arg in argv)
        assert run.call_args.kwargs["input"] == uri

    def test_render_qr_refuses_a_code_that_is_not_ascii(self, tmp_path):
        """The menu shows only ASCII, and python3-qrcode draws half blocks."""
        tool = tmp_path / "blockqr"
        tool.write_text("#!/bin/sh\ncat >/dev/null\nprintf '\\342\\226\\200\\n'\n")
        tool.chmod(0o755)
        assert render_qr("otpauth://totp/x?secret=A", str(tool)) is None

    def test_render_qr_takes_a_code_that_is_ascii(self, tmp_path):
        tool = tmp_path / "asciiqr"
        tool.write_text("#!/bin/sh\ncat >/dev/null\nprintf '##  ##\\n'\n")
        tool.chmod(0o755)
        assert render_qr("otpauth://totp/x?secret=A", str(tool)) == "##  ##\n"

    def test_qr_argv_asks_only_the_tool_that_takes_the_option(self):
        assert qr_argv("/usr/bin/qr") == ["/usr/bin/qr", "--ascii"]
        assert qr_argv("/usr/bin/qrcode-terminal") == ["/usr/bin/qrcode-terminal"]

    def test_render_qr_asks_qr_for_text(self, tmp_path):
        """Without the option this tool writes bytes that are not text at all."""
        tool = tmp_path / "qr"
        tool.write_text(
            "#!/bin/sh\ncat >/dev/null\n"
            'if [ "$1" = "--ascii" ]; then printf \'##  ##\\n\'; '
            "else printf '\\211PNG\\r\\n'; fi\n"
        )
        tool.chmod(0o755)
        assert render_qr("otpauth://totp/x?secret=A", str(tool)) == "##  ##\n"

    def test_render_qr_gives_the_other_tool_no_option(self, tmp_path):
        """qrcode-terminal exits with an error when it gets one."""
        tool = tmp_path / "qrcode-terminal"
        tool.write_text(
            "#!/bin/sh\ncat >/dev/null\n[ $# -eq 0 ] || exit 2\nprintf '##  ##\\n'\n"
        )
        tool.chmod(0o755)
        assert render_qr("otpauth://totp/x?secret=A", str(tool)) == "##  ##\n"

    def test_setup_2fa_shows_the_whole_uri_over_several_rows(
        self, recording_session, stdscr
    ):
        """The URI is longer than the screen, and the user reads it to enrol."""
        stdscr.getch.side_effect = [
            curses.KEY_DOWN,
            curses.KEY_DOWN,
            ord("\n"),
            ord("\n"),
            ord("q"),
        ]
        with patch(f"{MA}.find_qr_tool", return_value=None):
            MyAccountPlugin().run(stdscr, recording_session)

        texts = [c.args[2] for c in stdscr.addstr.call_args_list]
        start = next(i for i, t in enumerate(texts) if t.startswith("otpauth://"))
        shown = "".join(texts[start : start + 4])
        # The mock URI is 100 characters, so the last field is past an 80 column row.
        assert shown.startswith("otpauth://totp/admin-mocknas%40TrueNAS")
        assert "&digits=6&period=30" in shown

    def test_setup_2fa_without_qr_tool(self, recording_session, stdscr):
        """Without a QR code tool, 2FA setup still works and shows the secret key."""
        stdscr.getch.side_effect = [
            curses.KEY_DOWN,
            curses.KEY_DOWN,
            ord("\n"),  # activate
            ord("\n"),  # dismiss show_2fa_setup
            ord("q"),  # exit
        ]
        with patch(f"{MA}.find_qr_tool", return_value=None):
            MyAccountPlugin().run(stdscr, recording_session)

        assert recording_session.was_called("user.renew_2fa_secret")
        texts = [c.args[2] for c in stdscr.addstr.call_args_list]
        assert any(t.startswith("Secret key: ") for t in texts)


class TestTheActionsASessionMayUse:
    """
    Two of the four methods this screen calls ask for ACCOUNT_WRITE, and
    middleware refuses them without it, so a session without it is not offered
    them.
    """

    def me(self, roles):
        return {
            "pw_name": "admin",
            "pw_uid": 950,
            "local": True,
            "privilege": {"roles": set(roles)},
            "two_factor_config": {"secret_configured": True},
        }

    def actions(self, roles):
        (_, _, _, _, actions) = MyAccountPlugin().account(self.me(roles), "admin")
        return actions

    def test_a_read_only_admin_is_offered_only_what_it_may_do(self):
        keys = [key for key, _ in self.actions({"READONLY_ADMIN"})]
        assert keys == ["password", "setup_2fa"]

    def test_an_account_write_session_is_offered_all_of_them(self):
        keys = [key for key, _ in self.actions({"ACCOUNT_WRITE"})]
        assert keys == ["password", "onetime", "setup_2fa", "disable_2fa"]

    def test_full_admin_is_offered_all_of_them(self):
        keys = [key for key, _ in self.actions({"FULL_ADMIN"})]
        assert keys == ["password", "onetime", "setup_2fa", "disable_2fa"]

    def test_the_position_of_an_action_is_not_its_name(self, stdscr):
        """
        The second row is the one-time password for one session and the
        two-factor setup for another, so the choice goes by name.
        """
        plugin = MyAccountPlugin()
        session = MagicMock()
        session.call.return_value = self.me({"READONLY_ADMIN"})
        session.username = "admin"
        stdscr.getch.side_effect = [curses.KEY_DOWN, ord("\n"), ord("q")]
        with (
            patch(f"{MA}.show_onetime_password") as onetime,
            patch.object(plugin, "setup_2fa") as setup,
            patch(f"{MA}.pair", return_value=0),
        ):
            plugin.run(stdscr, session)
        onetime.assert_not_called()
        setup.assert_called_once()
