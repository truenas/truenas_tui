"""
Group 2 – Interface Mapping: NetworkSettings and StaticRoutes plugins.

NetworkSettingsPlugin uses Form.run() — patched at the class level so the
form never renders to a real terminal.

StaticRoutesPlugin has an inner while loop driven by stdscr.getch().  We
control the loop by setting stdscr.getch.side_effect to an iterator that
emits a key sequence ending in 'q'.  The color helper pair() is also patched.
"""

import curses
from unittest.mock import MagicMock, patch

import pytest

from truenas_tui.plugins.network.view import NetworkPlugin
from truenas_tui.plugins.network_settings.view import NetworkSettingsPlugin
from truenas_tui.plugins.static_routes.view import (
    StaticRoutesPlugin,
    check_destination,
    short_address,
)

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


def run_static_routes(plugin, stdscr, session, keys):
    """
    Run StaticRoutesPlugin.run() with a controlled key sequence.

    The pair() color helper is patched. keys is a list of integer key codes, and
    the last key must be Esc or 'q' to exit the loop.
    """
    stdscr.getch.side_effect = iter(keys)
    with (
        patch(f"{SR}.pair", return_value=0),
        patch(f"{SR}.colors"),
    ):
        plugin.run(stdscr, session)


def session_with_route(route=None):
    """RecordingMockSession pre-loaded with one static route."""
    from mock_session import RecordingMockSession

    r = route or {
        "id": 42,
        "destination": "10.0.0.0/8",
        "gateway": "192.168.1.1",
        "description": "test",
    }
    return RecordingMockSession().override("staticroute.query", [r])


class TestStaticRoutesPlugin:
    def test_queries_routes_on_open(self, recording_session, stdscr):
        run_static_routes(
            StaticRoutesPlugin(), stdscr, recording_session, keys=[ord("q")]
        )
        assert recording_session.was_called("staticroute.query")

    def test_loads_routes_only_at_open_and_after_a_change(self, stdscr):
        """Moving the selection does not call middleware. A change loads again."""
        session = session_with_route()
        plugin = StaticRoutesPlugin()
        keys = [curses.KEY_DOWN, curses.KEY_UP] * 20 + [ord("a"), ord("q")]
        with patch.object(plugin, "add_route"):
            run_static_routes(plugin, stdscr, session, keys=keys)
        assert len(session.called_with("staticroute.query")) == 2

    def test_a_list_that_comes_back_shorter_does_not_index_past_its_end(self, stdscr):
        """Another client can remove routes while this list sits on a console."""
        from mock_session import RecordingMockSession

        three = [
            {
                "id": i,
                "destination": f"10.{i}.0.0/16",
                "gateway": "192.168.1.1",
                "description": f"r{i}",
            }
            for i in (1, 2, 3)
        ]
        shrinking = iter([three, three[:1], three[:1], three[:1]])

        class Shrinking(RecordingMockSession):
            def call(self, method, *args, **kwargs):
                self.calls.append((method, args, kwargs))
                return next(shrinking) if method == "staticroute.query" else None

        session = Shrinking()
        plugin = StaticRoutesPlugin()
        keys = [curses.KEY_DOWN, curses.KEY_DOWN, ord("d"), ord("d"), ord("q")]
        with patch(f"{SR}.confirm_dialog", return_value=True):
            run_static_routes(plugin, stdscr, session, keys=keys)

        assert len(session.called_with("staticroute.delete")) == 2

    def test_add_route_calls_create(self, stdscr):
        session = (
            session_with_route.__func__()
            if hasattr(session_with_route, "__func__")
            else session_with_route()
        )
        from mock_session import RecordingMockSession

        session = RecordingMockSession()
        new_route = {
            "destination": "172.16.0.0/12",
            "gateway": "192.168.0.1",
            "description": "vpn",
        }
        with patch(f"{SR}.Form") as MockForm, patch(f"{SR}.error_dialog"):
            MockForm.return_value.run.return_value = new_route
            run_static_routes(
                StaticRoutesPlugin(), stdscr, session, keys=[ord("a"), ord("q")]
            )

        assert session.was_called("staticroute.create")
        (args, _) = session.called_with("staticroute.create")[0]
        assert args[0] == new_route

    def test_add_route_cancel_no_create(self, stdscr):
        from mock_session import RecordingMockSession

        session = RecordingMockSession()
        with patch(f"{SR}.Form") as MockForm:
            MockForm.return_value.run.return_value = None
            run_static_routes(
                StaticRoutesPlugin(), stdscr, session, keys=[ord("a"), ord("q")]
            )

        assert not session.was_called("staticroute.create")

    def test_delete_confirmed_calls_delete(self, stdscr):
        route = {
            "id": 7,
            "destination": "10.0.0.0/8",
            "gateway": "192.168.1.1",
            "description": "",
        }
        session = session_with_route(route)
        with (
            patch(f"{SR}.confirm_dialog", return_value=True),
            patch(f"{SR}.error_dialog"),
        ):
            run_static_routes(
                StaticRoutesPlugin(), stdscr, session, keys=[ord("d"), ord("q")]
            )

        assert session.was_called("staticroute.delete")
        (args, _) = session.called_with("staticroute.delete")[0]
        assert args[0] == 7  # route id

    def test_delete_cancelled_no_delete(self, stdscr):
        route = {
            "id": 7,
            "destination": "10.0.0.0/8",
            "gateway": "192.168.1.1",
            "description": "",
        }
        session = session_with_route(route)
        with patch(f"{SR}.confirm_dialog", return_value=False):
            run_static_routes(
                StaticRoutesPlugin(), stdscr, session, keys=[ord("d"), ord("q")]
            )

        assert not session.was_called("staticroute.delete")

    def test_delete_on_empty_list_no_delete(self, recording_session, stdscr):
        # Empty route list — 'd' key should do nothing
        run_static_routes(
            StaticRoutesPlugin(), stdscr, recording_session, keys=[ord("d"), ord("q")]
        )
        assert not recording_session.was_called("staticroute.delete")

    def test_edit_route_calls_update(self, stdscr):
        route = {
            "id": 5,
            "destination": "10.0.0.0/8",
            "gateway": "192.168.1.1",
            "description": "old",
        }
        session = session_with_route(route)
        updated = {
            "destination": "10.0.0.0/8",
            "gateway": "10.0.0.1",
            "description": "updated",
        }
        with patch(f"{SR}.Form") as MockForm, patch(f"{SR}.error_dialog"):
            MockForm.return_value.run.return_value = updated
            run_static_routes(
                StaticRoutesPlugin(), stdscr, session, keys=[ord("\n"), ord("q")]
            )

        assert session.was_called("staticroute.update")
        (args, _) = session.called_with("staticroute.update")[0]
        assert args[0] == 5  # route id
        assert args[1] == updated  # new payload

    def test_edit_route_cancel_no_update(self, stdscr):
        route = {
            "id": 5,
            "destination": "10.0.0.0/8",
            "gateway": "192.168.1.1",
            "description": "",
        }
        session = session_with_route(route)
        with patch(f"{SR}.Form") as MockForm:
            MockForm.return_value.run.return_value = None
            run_static_routes(
                StaticRoutesPlugin(), stdscr, session, keys=[ord("\n"), ord("q")]
            )

        assert not session.was_called("staticroute.update")

    def test_esc_exits_loop(self, recording_session, stdscr):
        run_static_routes(
            StaticRoutesPlugin(), stdscr, recording_session, keys=[27]
        )  # ESC
        # Just verify it completed (no StopIteration / hang)
        assert recording_session.was_called("staticroute.query")


def drawn_text(win):
    """All the text that the code wrote to win with addstr."""
    text = ""
    for call in win.addstr.call_args_list:
        text += str(call.args[2]) + "\n"
    return text


def test_static_route_list_shows_a_selected_route_below_the_screen(stdscr):
    routes = []
    for i in range(30):
        routes.append({"id": i, "destination": f"10.{i}.0.0/16", "gateway": "10.0.0.1"})
    with patch(f"{SR}.pair", return_value=0), patch(f"{SR}.colors"):
        top = StaticRoutesPlugin().draw_list(stdscr, routes, 25, 0)
    assert "10.25.0.0/16" in drawn_text(stdscr)
    assert top > 0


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


class TestRouteListShortensAddresses:
    """Middleware stores the long form, which does not fit the two columns."""

    def test_two_v6_networks_that_differ_only_in_the_prefix_look_different(
        self, stdscr
    ):
        from mock_session import RecordingMockSession

        routes = [
            {
                "id": 1,
                "destination": "2001:0db8:0000:0000:0000:0000:0000:0000/32",
                "gateway": "2001:0db8:0000:0000:0000:0000:0000:0001",
                "description": "site A",
            },
            {
                "id": 2,
                "destination": "2001:0db8:0000:0000:0000:0000:0000:0000/48",
                "gateway": "2001:0db8:0000:0000:0000:0000:0000:0001",
                "description": "site B",
            },
        ]
        session = RecordingMockSession().override("staticroute.query", routes)
        run_static_routes(StaticRoutesPlugin(), stdscr, session, keys=[ord("q")])
        drawn = [c.args[2] for c in stdscr.addstr.call_args_list]
        shown = [d for d in drawn if "2001" in d]
        assert any("/32" in d for d in shown)
        assert any("/48" in d for d in shown)

    def test_short_address_leaves_what_it_cannot_parse(self):
        assert short_address("nonsense") == "nonsense"
        assert short_address("") == ""
        assert short_address("10.0.0.0/8") == "10.0.0.0/8"


class TestRouteDestination:
    """A /0 destination is the default route, which this list must not own."""

    def test_a_zero_prefix_length_is_refused(self):
        for destination in ("0.0.0.0/0", "::/0"):
            with pytest.raises(ValueError):
                check_destination({"destination": destination})

    def test_a_real_destination_is_accepted(self):
        for destination in ("10.0.0.0/8", "10.0.0.5", "2001:db8::/32"):
            check_destination({"destination": destination})

    def test_what_it_cannot_parse_is_left_to_middleware(self):
        check_destination({"destination": "nonsense"})
        check_destination({})

    def test_add_route_does_not_send_a_default_route(self, recording_session, stdscr):
        plugin = StaticRoutesPlugin()
        result = {
            "destination": "0.0.0.0/0",
            "gateway": "192.168.1.1",
            "description": "",
        }
        with (
            patch(f"{SR}.Form") as MockForm,
            patch("truenas_tui.tui.forms.error_dialog") as shown,
        ):
            MockForm.return_value.run.side_effect = [result, None]
            plugin.add_route(stdscr, recording_session)

        assert not recording_session.was_called("staticroute.create")
        assert "default route" in str(shown.call_args.args[1])
