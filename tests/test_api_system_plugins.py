"""
Group 2 – Interface Mapping: Reboot, Shutdown, ResetConfig plugins.

The tests patch the dialog helpers where each plugin module imports them.
RecordingMockSession shows which API methods the plugin called, and with which
arguments.
"""

from unittest.mock import patch

import pytest

from truenas_tui.plugins.legacy_reboot.view import RebootPlugin
from truenas_tui.plugins.legacy_reset_config.view import ResetConfigPlugin
from truenas_tui.plugins.legacy_shutdown.view import ShutdownPlugin
from truenas_tui.plugins.power_control.view import PowerControlPlugin


@pytest.fixture
def truenas_hardware(recording_session):
    """Make the session report TrueNAS hardware, where a reason is asked for."""
    recording_session.override(
        "truenas.entitlements.facts",
        {"hardware_type": "TRUENAS", "license_type": None},
    )


@pytest.mark.usefixtures("truenas_hardware")
class TestRebootPlugin:
    def test_requires_full_admin_write(self):
        assert RebootPlugin.REQUIRED_WRITE_ROLES == {"FULL_ADMIN"}

    def test_confirmed_calls_system_reboot(self, recording_session, stdscr):
        with (
            patch(
                "truenas_tui.plugins.legacy_reboot.view.input_dialog",
                return_value="Maintenance window",
            ) as _,
            patch(
                "truenas_tui.plugins.legacy_reboot.view.confirm_dialog",
                return_value=True,
            ),
            patch("truenas_tui.plugins.legacy_reboot.view.message_dialog"),
        ):
            RebootPlugin().run(stdscr, recording_session)

        assert recording_session.was_called("system.reboot")

    def test_reason_stripped_before_api_call(self, recording_session, stdscr):
        with (
            patch(
                "truenas_tui.plugins.legacy_reboot.view.input_dialog",
                return_value="  Maintenance  ",
            ),
            patch(
                "truenas_tui.plugins.legacy_reboot.view.confirm_dialog",
                return_value=True,
            ),
            patch("truenas_tui.plugins.legacy_reboot.view.message_dialog"),
        ):
            RebootPlugin().run(stdscr, recording_session)

        (args, _) = recording_session.called_with("system.reboot")[0]
        assert args[0] == "Maintenance"

    def test_success_dialog_shown_after_reboot(self, recording_session, stdscr):
        with (
            patch(
                "truenas_tui.plugins.legacy_reboot.view.input_dialog",
                return_value="reason",
            ),
            patch(
                "truenas_tui.plugins.legacy_reboot.view.confirm_dialog",
                return_value=True,
            ),
            patch("truenas_tui.plugins.legacy_reboot.view.message_dialog") as mock_msg,
        ):
            RebootPlugin().run(stdscr, recording_session)

        mock_msg.assert_called_once()

    def test_cancel_at_reason_dialog_no_api_call(self, recording_session, stdscr):
        with patch(
            "truenas_tui.plugins.legacy_reboot.view.input_dialog", return_value=None
        ):
            RebootPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("system.reboot")

    def test_blank_reason_treated_as_cancel(self, recording_session, stdscr):
        with patch(
            "truenas_tui.plugins.legacy_reboot.view.input_dialog", return_value="   "
        ):
            RebootPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("system.reboot")

    def test_empty_reason_treated_as_cancel(self, recording_session, stdscr):
        with patch(
            "truenas_tui.plugins.legacy_reboot.view.input_dialog", return_value=""
        ):
            RebootPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("system.reboot")

    def test_cancel_at_confirm_dialog_no_api_call(self, recording_session, stdscr):
        with (
            patch(
                "truenas_tui.plugins.legacy_reboot.view.input_dialog",
                return_value="reason",
            ),
            patch(
                "truenas_tui.plugins.legacy_reboot.view.confirm_dialog",
                return_value=False,
            ),
        ):
            RebootPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("system.reboot")


@pytest.mark.usefixtures("truenas_hardware")
class TestShutdownPlugin:
    def test_requires_full_admin_write(self):
        assert ShutdownPlugin.REQUIRED_WRITE_ROLES == {"FULL_ADMIN"}

    def test_confirmed_calls_system_shutdown(self, recording_session, stdscr):
        with (
            patch(
                "truenas_tui.plugins.legacy_reboot.view.input_dialog",
                return_value="Planned maintenance",
            ),
            patch(
                "truenas_tui.plugins.legacy_reboot.view.confirm_dialog",
                return_value=True,
            ),
            patch("truenas_tui.plugins.legacy_reboot.view.message_dialog"),
        ):
            ShutdownPlugin().run(stdscr, recording_session)

        assert recording_session.was_called("system.shutdown")

    def test_reason_stripped_before_api_call(self, recording_session, stdscr):
        with (
            patch(
                "truenas_tui.plugins.legacy_reboot.view.input_dialog",
                return_value="  Hardware swap  ",
            ),
            patch(
                "truenas_tui.plugins.legacy_reboot.view.confirm_dialog",
                return_value=True,
            ),
            patch("truenas_tui.plugins.legacy_reboot.view.message_dialog"),
        ):
            ShutdownPlugin().run(stdscr, recording_session)

        (args, _) = recording_session.called_with("system.shutdown")[0]
        assert args[0] == "Hardware swap"

    def test_cancel_at_reason_no_api_call(self, recording_session, stdscr):
        with patch(
            "truenas_tui.plugins.legacy_reboot.view.input_dialog", return_value=None
        ):
            ShutdownPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("system.shutdown")

    def test_blank_reason_treated_as_cancel(self, recording_session, stdscr):
        with patch(
            "truenas_tui.plugins.legacy_reboot.view.input_dialog", return_value=""
        ):
            ShutdownPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("system.shutdown")

    def test_cancel_at_confirm_no_api_call(self, recording_session, stdscr):
        with (
            patch(
                "truenas_tui.plugins.legacy_reboot.view.input_dialog",
                return_value="reason",
            ),
            patch(
                "truenas_tui.plugins.legacy_reboot.view.confirm_dialog",
                return_value=False,
            ),
        ):
            ShutdownPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("system.shutdown")


def fail_facts(method, *args):
    """A call that fails as on a middleware that has no truenas.entitlements.facts."""
    if method == "truenas.entitlements.facts":
        raise RuntimeError("no such method")


@pytest.mark.parametrize(
    ("plugin", "method"),
    [(RebootPlugin, "system.reboot"), (ShutdownPlugin, "system.shutdown")],
)
class TestNoReasonOffTrueNASHardware:
    def test_confirm_only_and_unspecified_reason(
        self, recording_session, stdscr, plugin, method
    ):
        with (
            patch("truenas_tui.plugins.legacy_reboot.view.input_dialog") as ask,
            patch(
                "truenas_tui.plugins.legacy_reboot.view.confirm_dialog",
                return_value=True,
            ) as confirm,
            patch("truenas_tui.plugins.legacy_reboot.view.message_dialog"),
        ):
            plugin().run(stdscr, recording_session)

        ask.assert_not_called()
        assert "Reason" not in confirm.call_args.args[2]
        (args, _) = recording_session.called_with(method)[0]
        assert args[0] == "Unspecified"

    def test_failed_facts_call_skips_the_reason(
        self, recording_session, stdscr, plugin, method
    ):
        with (
            patch.object(recording_session, "call", side_effect=fail_facts) as call,
            patch("truenas_tui.plugins.legacy_reboot.view.input_dialog") as ask,
            patch(
                "truenas_tui.plugins.legacy_reboot.view.confirm_dialog",
                return_value=True,
            ),
            patch("truenas_tui.plugins.legacy_reboot.view.message_dialog"),
        ):
            plugin().run(stdscr, recording_session)

        ask.assert_not_called()
        call.assert_called_with(method, "Unspecified")

    def test_cancel_at_confirm_no_api_call(
        self, recording_session, stdscr, plugin, method
    ):
        with patch(
            "truenas_tui.plugins.legacy_reboot.view.confirm_dialog",
            return_value=False,
        ):
            plugin().run(stdscr, recording_session)

        assert not recording_session.was_called(method)


class TestResetConfigPlugin:
    def test_requires_full_admin_write(self):
        assert ResetConfigPlugin.REQUIRED_WRITE_ROLES == {"FULL_ADMIN"}

    def test_correct_string_calls_config_reset(self, recording_session, stdscr):
        with (
            patch(
                "truenas_tui.plugins.legacy_reset_config.view.confirm_dialog",
                return_value=True,
            ),
            patch(
                "truenas_tui.plugins.legacy_reset_config.view.input_dialog",
                return_value="RESET",
            ),
            patch("truenas_tui.plugins.legacy_reset_config.view.message_dialog"),
        ):
            ResetConfigPlugin().run(stdscr, recording_session)

        assert recording_session.was_called("config.reset")

    def test_first_confirm_cancel_no_api_call(self, recording_session, stdscr):
        with patch(
            "truenas_tui.plugins.legacy_reset_config.view.confirm_dialog",
            return_value=False,
        ):
            ResetConfigPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("config.reset")

    @pytest.mark.parametrize(
        "wrong",
        [
            "reset",  # lowercase
            "Reset",  # mixed case
            "RESET ",  # trailing space
            " RESET",  # leading space
            "",  # empty
            "yes",  # wrong word
            "RESET\n",  # embedded newline
        ],
    )
    def test_wrong_string_no_api_call(self, wrong, stdscr):
        from mock_session import RecordingMockSession

        rs = RecordingMockSession()
        with (
            patch(
                "truenas_tui.plugins.legacy_reset_config.view.confirm_dialog",
                return_value=True,
            ),
            patch(
                "truenas_tui.plugins.legacy_reset_config.view.input_dialog",
                return_value=wrong,
            ),
            patch("truenas_tui.plugins.legacy_reset_config.view.message_dialog"),
        ):
            ResetConfigPlugin().run(stdscr, rs)

        assert not rs.was_called("config.reset"), (
            f"Should not reset for confirmation string {wrong!r}"
        )

    def test_none_input_no_api_call(self, recording_session, stdscr):
        with (
            patch(
                "truenas_tui.plugins.legacy_reset_config.view.confirm_dialog",
                return_value=True,
            ),
            patch(
                "truenas_tui.plugins.legacy_reset_config.view.input_dialog",
                return_value=None,
            ),
            patch("truenas_tui.plugins.legacy_reset_config.view.message_dialog"),
        ):
            ResetConfigPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("config.reset")

    def test_cancel_message_shown_for_wrong_string(self, recording_session, stdscr):
        with (
            patch(
                "truenas_tui.plugins.legacy_reset_config.view.confirm_dialog",
                return_value=True,
            ),
            patch(
                "truenas_tui.plugins.legacy_reset_config.view.input_dialog",
                return_value="wrong",
            ),
            patch(
                "truenas_tui.plugins.legacy_reset_config.view.message_dialog"
            ) as mock_msg,
        ):
            ResetConfigPlugin().run(stdscr, recording_session)

        mock_msg.assert_called_once()


class TestPowerControlPlugin:
    """The sub-menu must not send one choice to the other plugin."""

    def run_choice(self, recording_session, stdscr, choice):
        with (
            patch(
                "truenas_tui.plugins.power_control.view.select_dialog",
                return_value=choice,
            ),
            patch(
                "truenas_tui.plugins.legacy_reboot.view.input_dialog",
                return_value="a reason",
            ),
            patch(
                "truenas_tui.plugins.legacy_reboot.view.confirm_dialog",
                return_value=True,
            ),
            patch("truenas_tui.plugins.legacy_reboot.view.message_dialog"),
        ):
            PowerControlPlugin().run(stdscr, recording_session)

    def test_the_first_choice_reboots(self, recording_session, stdscr):
        self.run_choice(recording_session, stdscr, 0)
        assert recording_session.was_called("system.reboot")
        assert not recording_session.was_called("system.shutdown")

    def test_the_second_choice_shuts_down(self, recording_session, stdscr):
        self.run_choice(recording_session, stdscr, 1)
        assert recording_session.was_called("system.shutdown")
        assert not recording_session.was_called("system.reboot")

    def test_a_canceled_choice_does_neither(self, recording_session, stdscr):
        self.run_choice(recording_session, stdscr, None)
        assert not recording_session.was_called("system.reboot")
        assert not recording_session.was_called("system.shutdown")
