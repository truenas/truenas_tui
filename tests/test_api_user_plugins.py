"""
Group 2 – Interface Mapping: Password, OnetimePassword, and MyAccount plugins.

The tests patch the dialog helpers where the plugins import them.
RecordingMockSession, with .override() where needed, checks the API calls.

Key flow for PasswordPlugin:
  run() → user.has_local_administrator_set_up
  True  → change_password() → user.query + user.update
  False → setup_administrator() → user.setup_local_administrator
"""

import contextlib
import curses
from unittest.mock import patch

import pytest

from truenas_tui.plugins.legacy_password.view import PasswordPlugin
from truenas_tui.plugins.my_account.view import (
    MyAccountPlugin,
    extract_secret,
    find_qr_tool,
    render_qr,
)
from truenas_tui.plugins.onetime_password.view import OnetimePasswordPlugin

# Aliases for the patch targets (import binding sites in plugin modules)
PW = "truenas_tui.plugins.legacy_password.view"
OTP = "truenas_tui.plugins.onetime_password.view"
DLG = "truenas_tui.tui.dialogs"


class TestOnetimePasswordPlugin:
    def test_calls_generate_with_session_username(self, recording_session, stdscr):
        with patch(f"{OTP}.message_dialog"):
            OnetimePasswordPlugin().run(stdscr, recording_session)

        assert recording_session.was_called("auth.generate_onetime_password")
        (args, _) = recording_session.called_with("auth.generate_onetime_password")[0]
        assert args[0] == {"username": recording_session.username}

    def test_otp_displayed_in_message_dialog(self, recording_session, stdscr):
        with patch(f"{OTP}.message_dialog") as mock_msg:
            OnetimePasswordPlugin().run(stdscr, recording_session)

        mock_msg.assert_called_once()
        # The OTP value returned by MockSession ('mock-otp-abc123') must appear
        # somewhere in the dialog body string argument.
        dialog_body = mock_msg.call_args[0][2]
        assert "mock-otp-abc123" in dialog_body

    def test_get_label_contains_username(self, recording_session):
        label = OnetimePasswordPlugin().get_label(recording_session)
        assert recording_session.username in label

    def test_error_from_api_shows_dialog(self, recording_session, stdscr):
        recording_session.override(
            "auth.generate_onetime_password", RuntimeError("server error")
        )
        # Call side_effect approach: make the call raise
        original_call = recording_session.call

        def raising_call(method, *args, **kwargs):
            if method == "auth.generate_onetime_password":
                raise RuntimeError("server error")
            return original_call(method, *args, **kwargs)

        recording_session.call = raising_call

        with patch(f"{OTP}.error_dialog") as mock_msg:
            OnetimePasswordPlugin().run(stdscr, recording_session)

        mock_msg.assert_called_once()


@contextlib.contextmanager
def password_flow(select, inputs):
    """Patch the dialogs PasswordPlugin drives: selection, then password entry.

    Password prompts and their validation dialogs run inside
    dialogs.new_password_dialog, so they are patched in the dialogs module.
    """
    with (
        patch(f"{PW}.select_dialog", return_value=select),
        patch(f"{DLG}.input_dialog", side_effect=inputs),
        patch(f"{DLG}.message_dialog"),
        patch(f"{PW}.message_dialog"),
    ):
        yield


class TestPasswordPluginChangePassword:
    """Tests the path where a local administrator already exists."""

    def test_has_local_admin_queried_on_run(self, recording_session, stdscr):
        with password_flow(select=None, inputs=[]):
            PasswordPlugin().run(stdscr, recording_session)

        assert recording_session.was_called("user.has_local_administrator_set_up")

    def test_admin_list_fetched_when_admin_exists(self, recording_session, stdscr):
        with password_flow(select=None, inputs=[]):
            PasswordPlugin().run(stdscr, recording_session)

        (args, _) = recording_session.called_with("user.query")[0]
        assert ["roles", "rin", "FULL_ADMIN"] in args[0]

    def test_successful_password_change_calls_user_update(
        self, recording_session, stdscr
    ):
        with password_flow(select=0, inputs=["goodpassword", "goodpassword"]):
            PasswordPlugin().run(stdscr, recording_session)

        assert recording_session.was_called("user.update")

    def test_password_update_payload_correct(self, recording_session, stdscr):
        with password_flow(select=0, inputs=["s3cur3pass", "s3cur3pass"]):
            PasswordPlugin().run(stdscr, recording_session)

        (args, _) = recording_session.called_with("user.update")[0]
        # args = (user_id, {'password': pw})
        assert args[1] == {"password": "s3cur3pass"}

    def test_user_update_uses_correct_admin_id(self, recording_session, stdscr):
        # MockSession returns admin with id=1
        with password_flow(select=0, inputs=["s3cur3pass", "s3cur3pass"]):
            PasswordPlugin().run(stdscr, recording_session)

        (args, _) = recording_session.called_with("user.update")[0]
        assert args[0] == 1  # id from FAKE_ADMINS

    def test_twofactor_disabled_after_password_change(self, recording_session, stdscr):
        with password_flow(select=0, inputs=["s3cur3pass", "s3cur3pass"]):
            PasswordPlugin().run(stdscr, recording_session)

        assert recording_session.was_called("auth.twofactor.update")
        (args, _) = recording_session.called_with("auth.twofactor.update")[0]
        assert args[0] == {"enabled": False}

    def test_password_change_is_reported_when_twofactor_stays_on(
        self, recording_session, stdscr
    ):
        """Middleware refuses to disable 2FA in STIG mode."""
        call = recording_session.call

        def refuse_twofactor(method, *args, **kwargs):
            if method == "auth.twofactor.update":
                raise ValueError("Two factor authentication may not be disabled")
            return call(method, *args, **kwargs)

        with (
            password_flow(select=0, inputs=["s3cur3pass", "s3cur3pass"]),
            patch.object(recording_session, "call", side_effect=refuse_twofactor),
            patch(f"{PW}.error_dialog") as error_dialog,
        ):
            PasswordPlugin().run(stdscr, recording_session)

        prefix = error_dialog.call_args.args[2]
        assert prefix.startswith("Password for admin changed")

    def test_cancel_admin_select_no_update(self, recording_session, stdscr):
        with password_flow(select=None, inputs=[]):
            PasswordPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("user.update")

    def test_cancel_first_password_no_update(self, recording_session, stdscr):
        with password_flow(select=0, inputs=[None]):
            PasswordPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("user.update")

    def test_empty_first_password_no_update(self, recording_session, stdscr):
        with password_flow(select=0, inputs=[""]):
            PasswordPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("user.update")

    def test_too_short_password_no_update(self, recording_session, stdscr):
        # The minimum is 8 characters.
        with password_flow(select=0, inputs=["short"]):
            PasswordPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("user.update")

    def test_exactly_min_length_password_accepted(self, recording_session, stdscr):
        # 8 chars exactly should pass
        pw = "exactly8"
        assert len(pw) == 8
        with password_flow(select=0, inputs=[pw, pw]):
            PasswordPlugin().run(stdscr, recording_session)

        assert recording_session.was_called("user.update")

    def test_mismatched_passwords_no_update(self, recording_session, stdscr):
        with password_flow(select=0, inputs=["password1", "password2"]):
            PasswordPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("user.update")

    def test_cancel_second_password_no_update(self, recording_session, stdscr):
        with password_flow(select=0, inputs=["goodpassword", None]):
            PasswordPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("user.update")


class TestPasswordPluginSetupAdministrator:
    """Tests the path where no local administrator has been set up yet."""

    def no_admin_session(self):
        from mock_session import RecordingMockSession

        return RecordingMockSession().override(
            "user.has_local_administrator_set_up", False
        )

    def test_setup_admin_called_when_no_admin(self, stdscr):
        session = self.no_admin_session()
        with password_flow(select=0, inputs=["newpassword", "newpassword"]):
            PasswordPlugin().run(stdscr, session)

        assert session.was_called("user.setup_local_administrator")

    def test_setup_uses_truenas_admin_username_for_index_0(self, stdscr):
        session = self.no_admin_session()
        with password_flow(select=0, inputs=["newpassword", "newpassword"]):
            PasswordPlugin().run(stdscr, session)

        (args, _) = session.called_with("user.setup_local_administrator")[0]
        assert args[0] == "truenas_admin"

    def test_setup_uses_root_username_for_index_1(self, stdscr):
        session = self.no_admin_session()
        with password_flow(select=1, inputs=["newpassword", "newpassword"]):
            PasswordPlugin().run(stdscr, session)

        (args, _) = session.called_with("user.setup_local_administrator")[0]
        assert args[0] == "root"

    def test_setup_passes_password_as_second_arg(self, stdscr):
        session = self.no_admin_session()
        with password_flow(select=0, inputs=["mynewpass", "mynewpass"]):
            PasswordPlugin().run(stdscr, session)

        (args, _) = session.called_with("user.setup_local_administrator")[0]
        assert args[1] == "mynewpass"

    def test_cancel_method_select_no_setup(self, stdscr):
        session = self.no_admin_session()
        with password_flow(select=None, inputs=[]):
            PasswordPlugin().run(stdscr, session)

        assert not session.was_called("user.setup_local_administrator")

    def test_mismatched_passwords_no_setup(self, stdscr):
        session = self.no_admin_session()
        with password_flow(select=0, inputs=["password1", "password2"]):
            PasswordPlugin().run(stdscr, session)

        assert not session.was_called("user.setup_local_administrator")

    def test_user_update_not_called_in_setup_path(self, stdscr):
        session = self.no_admin_session()
        with password_flow(select=0, inputs=["newpassword", "newpassword"]):
            PasswordPlugin().run(stdscr, session)

        assert not session.was_called("user.update")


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
