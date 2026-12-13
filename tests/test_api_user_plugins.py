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
from unittest.mock import patch

from truenas_tui.plugins.legacy_password.view import (
    PasswordPlugin,
    SetupAdministratorPlugin,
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
def password_flow(select, inputs, twofactor=True):
    """Patch the dialogs PasswordPlugin drives: selection, then password entry.

    Password prompts and their validation dialogs run inside
    dialogs.new_password_dialog, so they are patched in the dialogs module.
    The answer to the two-factor question defaults to yes, which is the
    behaviour these tests were written against.
    """
    with (
        patch(f"{PW}.select_dialog", return_value=select),
        patch(f"{DLG}.input_dialog", side_effect=inputs),
        patch(f"{DLG}.message_dialog"),
        patch(f"{PW}.message_dialog"),
        patch(f"{PW}.confirm_dialog", return_value=twofactor),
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


class TestTwoFactorIsNotDisabledWithoutAnAnswer:
    """
    The password change turns two-factor authentication off for every user, and
    the menu has no way to turn it on again.
    """

    def test_the_question_names_what_it_turns_off(self, recording_session, stdscr):
        with password_flow(select=0, inputs=["Sup3rSecret!", "Sup3rSecret!"]):
            with patch(f"{PW}.confirm_dialog", return_value=True) as confirm:
                PasswordPlugin().change_password(stdscr, recording_session)
        message = confirm.call_args[0][2]
        assert "every user" in message
        assert "cannot turn it on again" in message

    def test_no_keeps_two_factor_authentication(self, recording_session, stdscr):
        with password_flow(
            select=0, inputs=["Sup3rSecret!", "Sup3rSecret!"], twofactor=False
        ):
            PasswordPlugin().change_password(stdscr, recording_session)
        assert recording_session.was_called("user.update")
        assert not recording_session.was_called("auth.twofactor.update")

    def test_yes_turns_it_off(self, recording_session, stdscr):
        with password_flow(
            select=0, inputs=["Sup3rSecret!", "Sup3rSecret!"], twofactor=True
        ):
            PasswordPlugin().change_password(stdscr, recording_session)
        (args, _) = recording_session.called_with("auth.twofactor.update")[0]
        assert args[0] == {"enabled": False}

    def test_the_password_change_is_reported_either_way(
        self, recording_session, stdscr
    ):
        for answer, expected in ((False, "unchanged"), (True, "disabled for all")):
            with password_flow(
                select=0, inputs=["Sup3rSecret!", "Sup3rSecret!"], twofactor=answer
            ):
                with patch(f"{PW}.message_dialog") as said:
                    PasswordPlugin().change_password(stdscr, recording_session)
            body = said.call_args[0][2]
            assert "changed" in body
            assert expected in body

    def test_setting_up_the_first_administrator_says_it_leaves_2fa_alone(self):
        """That path calls user.setup_local_administrator, which does not touch it."""
        assert "leaves two-factor authentication alone" in (
            SetupAdministratorPlugin().get_description()
        )
        assert "disables two-factor" in PasswordPlugin().get_description()
