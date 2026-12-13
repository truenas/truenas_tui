"""
Group 2 – Interface Mapping: NetworkSettings and StaticRoutes plugins.

NetworkSettingsPlugin uses Form.run() — patched at the class level so the
form never renders to a real terminal.

StaticRoutesPlugin has an inner while loop driven by stdscr.getch().  We
control the loop by setting stdscr.getch.side_effect to an iterator that
emits a key sequence ending in 'q'.  The color helper pair() is also patched.
"""

from unittest.mock import MagicMock, patch

from truenas_tui.plugins.network.view import NetworkPlugin
from truenas_tui.plugins.network_settings.view import NetworkSettingsPlugin

NS = "truenas_tui.plugins.network_settings.view"
SR = "truenas_tui.plugins.static_routes.view"


class TestNetworkSettingsPlugin:
    def test_reads_network_config_on_open(self, recording_session, stdscr):
        with patch(f"{NS}.Form") as MockForm, patch(f"{NS}.message_dialog"):
            MockForm.return_value.run.return_value = None
            NetworkSettingsPlugin().run(stdscr, recording_session)

        assert recording_session.was_called("network.configuration.config")

    def test_form_pre_populated_with_current_config(self, recording_session, stdscr):
        """Form fields should be constructed with values from config response."""
        captured_fields = []

        def capture_form(win, title, fields):
            captured_fields.extend(fields)
            m = MagicMock()
            m.run.return_value = None
            return m

        with (
            patch(f"{NS}.Form", side_effect=capture_form),
            patch(f"{NS}.message_dialog"),
        ):
            NetworkSettingsPlugin().run(stdscr, recording_session)

        field_values = {}
        for f in captured_fields:
            field_values[f.key] = f.value
        assert field_values.get("hostname") == "mocknas"
        assert field_values.get("domain") == "test.local"
        assert field_values.get("ipv4gateway") == "192.168.1.1"

    def test_a_gateway_that_dhcp_set_is_named_on_the_empty_row(
        self, recording_session, stdscr
    ):
        """The database holds nothing for it, so the row would say nothing."""
        cfg = {
            "hostname": "mocknas",
            "domain": "",
            "ipv4gateway": "",
            "ipv6gateway": "",
            "nameserver1": "",
            "nameserver2": "",
            "nameserver3": "",
            "state": {"ipv4gateway": "192.168.1.1", "nameserver1": "8.8.8.8"},
        }
        recording_session.override("network.configuration.config", cfg)
        with patch(f"{NS}.Form") as MockForm, patch(f"{NS}.message_dialog"):
            MockForm.return_value.run.return_value = None
            NetworkSettingsPlugin().run(stdscr, recording_session)

        fields = {f.key: f for f in MockForm.call_args.args[2]}
        assert "192.168.1.1" in fields["ipv4gateway"].help_text
        assert "8.8.8.8" in fields["nameserver1"].help_text
        assert fields["nameserver2"].help_text == ""
        assert fields["hostname"].help_text == ""

    def test_save_calls_network_config_update(self, recording_session, stdscr):
        updated = {
            "hostname": "newnas",
            "domain": "new.local",
            "ipv4gateway": "192.168.1.1",
            "ipv6gateway": "",
            "nameserver1": "",
            "nameserver2": "",
            "nameserver3": "",
        }
        with patch(f"{NS}.Form") as MockForm, patch(f"{NS}.message_dialog"):
            MockForm.return_value.run.return_value = updated
            NetworkSettingsPlugin().run(stdscr, recording_session)

        assert recording_session.was_called("network.configuration.update")
        (args, _) = recording_session.called_with("network.configuration.update")[0]
        assert args[0] == updated

    def emptied_gateway(self):
        return {
            "hostname": "mocknas",
            "domain": "test.local",
            "ipv4gateway": "",
            "ipv6gateway": "",
            "nameserver1": "8.8.8.8",
            "nameserver2": "",
            "nameserver3": "",
        }

    def test_emptying_a_gateway_asks_first(self, recording_session, stdscr):
        """Middleware removes the default route at once, with no rollback."""
        with (
            patch(f"{NS}.Form") as MockForm,
            patch(f"{NS}.message_dialog"),
            patch(f"{NS}.confirm_dialog", return_value=True) as ask,
        ):
            MockForm.return_value.run.return_value = self.emptied_gateway()
            NetworkSettingsPlugin().run(stdscr, recording_session)

        assert ask.called
        assert "192.168.1.1" in ask.call_args.args[2]
        assert recording_session.was_called("network.configuration.update")

    def test_keeping_the_gateway_sends_nothing_and_opens_the_form_again(
        self, recording_session, stdscr
    ):
        with (
            patch(f"{NS}.Form") as MockForm,
            patch(f"{NS}.message_dialog"),
            patch(f"{NS}.confirm_dialog", return_value=False),
        ):
            MockForm.return_value.run.side_effect = [self.emptied_gateway(), None]
            NetworkSettingsPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("network.configuration.update")
        assert MockForm.return_value.run.call_count == 2

    def test_a_gateway_that_stays_empty_asks_nothing(self, recording_session, stdscr):
        """The IPv6 gateway is already empty, so emptying it removes nothing."""
        with (
            patch(f"{NS}.Form") as MockForm,
            patch(f"{NS}.message_dialog"),
            patch(f"{NS}.confirm_dialog") as ask,
        ):
            result = self.emptied_gateway()
            result["ipv4gateway"] = "192.168.1.1"
            MockForm.return_value.run.return_value = result
            NetworkSettingsPlugin().run(stdscr, recording_session)

        assert not ask.called
        assert recording_session.was_called("network.configuration.update")

    def test_cancel_skips_update(self, recording_session, stdscr):
        with patch(f"{NS}.Form") as MockForm, patch(f"{NS}.message_dialog"):
            MockForm.return_value.run.return_value = None
            NetworkSettingsPlugin().run(stdscr, recording_session)

        assert not recording_session.was_called("network.configuration.update")

    def test_success_message_shown_after_save(self, recording_session, stdscr):
        with (
            patch(f"{NS}.Form") as MockForm,
            patch(f"{NS}.message_dialog") as mock_msg,
        ):
            MockForm.return_value.run.return_value = {"hostname": "x"}
            NetworkSettingsPlugin().run(stdscr, recording_session)

        mock_msg.assert_called_once()


class TestNetworkSubMenu:
    """Each option must open its own plugin, and the sub-menu must come back."""

    def run_choices(self, recording_session, stdscr, choices):
        opened = []

        def record(name):
            def run(self, stdscr_, session):
                opened.append(name)

            return run

        with (
            patch("truenas_tui.plugins.network.view.select_dialog") as select,
            patch(
                "truenas_tui.plugins.network_interface.view.NetworkInterfacePlugin.run",
                record("interface"),
            ),
            patch(
                "truenas_tui.plugins.network_settings.view.NetworkSettingsPlugin.run",
                record("settings"),
            ),
            patch(
                "truenas_tui.plugins.static_routes.view.StaticRoutesPlugin.run",
                record("routes"),
            ),
        ):
            select.side_effect = [*choices, None]
            NetworkPlugin().run(stdscr, recording_session)
        return opened

    def test_each_option_opens_its_own_plugin(self, recording_session, stdscr):
        assert self.run_choices(recording_session, stdscr, [0]) == ["interface"]
        assert self.run_choices(recording_session, stdscr, [1]) == ["settings"]
        assert self.run_choices(recording_session, stdscr, [2]) == ["routes"]

    def test_the_sub_menu_opens_again_after_a_plugin_returns(
        self, recording_session, stdscr
    ):
        assert self.run_choices(recording_session, stdscr, [2, 0]) == [
            "routes",
            "interface",
        ]

    def test_cancelling_the_sub_menu_opens_nothing(self, recording_session, stdscr):
        assert self.run_choices(recording_session, stdscr, []) == []
