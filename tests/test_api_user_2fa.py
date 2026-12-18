"""
Group 2 - Interface Mapping: the two-factor authentication screen of My
Account.
"""

import curses
from unittest.mock import MagicMock, patch

import pytest

from truenas_tui.plugins.my_account.view import MyAccountPlugin, extract_secret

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
        # Navigate: DOWN × 2, Enter to activate, Enter to dismiss the setup screen, q to exit.
        stdscr.getch.side_effect = [
            curses.KEY_DOWN,
            curses.KEY_DOWN,
            ord("\n"),  # activate
            ord("\n"),  # dismiss show_2fa_setup
            ord("q"),  # exit main loop
        ]
        with (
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
            patch(f"{MA}.confirm_dialog", return_value=True),
            patch(f"{MA}.message_dialog"),
        ):
            MyAccountPlugin().run(stdscr, recording_session)

        assert recording_session.was_called("user.unset_2fa_secret")

    def test_disable_2fa_cancel_skips_unset(self, recording_session, stdscr):
        """Canceling the confirm dialog does NOT call USER_UNSET_2FA_SECRET."""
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

    def test_setup_2fa_shows_the_whole_uri_over_several_rows(
        self, recording_session, stdscr
    ):
        """The URI is longer than the screen, and the user reads it to enroll."""
        stdscr.getch.side_effect = [
            curses.KEY_DOWN,
            curses.KEY_DOWN,
            ord("\n"),
            ord("\n"),
            ord("q"),
        ]
        MyAccountPlugin().run(stdscr, recording_session)

        texts = [c.args[2] for c in stdscr.addstr.call_args_list]
        start = next(i for i, t in enumerate(texts) if t.startswith("otpauth://"))
        shown = "".join(texts[start : start + 4])
        # The mock URI is 100 characters, so the last field is past an 80 column row.
        assert shown.startswith("otpauth://totp/admin-mocknas%40TrueNAS")
        assert "&digits=6&period=30" in shown

    def test_setup_2fa_shows_the_secret_key(self, recording_session, stdscr):
        """2FA setup shows the secret key for manual entry."""
        stdscr.getch.side_effect = [
            curses.KEY_DOWN,
            curses.KEY_DOWN,
            ord("\n"),  # activate
            ord("\n"),  # dismiss show_2fa_setup
            ord("q"),  # exit
        ]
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
