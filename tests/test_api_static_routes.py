"""
Group 2 - Interface Mapping: the StaticRoutes plugin.

The plugin has an inner while loop driven by stdscr.getch(). The tests control
it with an iterator of key codes ending in 'q', and patch the colour helper.
"""

import curses
from unittest.mock import MagicMock, patch

import pytest

from truenas_tui.plugins.static_routes.view import (
    StaticRoutesPlugin,
    check_destination,
    is_default_route,
    short_address,
)

SR = "truenas_tui.plugins.static_routes.view"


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


class TestDeletingTheDefaultRoute:
    """
    The create and edit paths refuse a destination of 0.0.0.0/0, but a row made
    before, or by another client, is still there to delete.
    """

    def route(self):
        return {"id": 7, "destination": "0.0.0.0/0", "gateway": "192.168.1.1"}

    def test_the_confirmation_says_what_the_delete_takes_away(self):
        plugin = StaticRoutesPlugin()
        session = MagicMock()
        with patch(
            "truenas_tui.plugins.static_routes.view.confirm_dialog", return_value=False
        ) as dialog:
            plugin.delete_route(MagicMock(), session, self.route())
        message = dialog.call_args[0][2]
        assert "is the default route" in message
        assert "Network settings" in message
        session.call.assert_not_called()

    def test_another_destination_keeps_the_plain_question(self):
        plugin = StaticRoutesPlugin()
        with patch(
            "truenas_tui.plugins.static_routes.view.confirm_dialog", return_value=False
        ) as dialog:
            plugin.delete_route(
                MagicMock(), MagicMock(), {"id": 8, "destination": "10.0.0.0/8"}
            )
        assert dialog.call_args[0][2] == "Delete static route 10.0.0.0/8?"

    def test_the_delete_still_happens_when_the_operator_agrees(self):
        plugin = StaticRoutesPlugin()
        session = MagicMock()
        with patch(
            "truenas_tui.plugins.static_routes.view.confirm_dialog", return_value=True
        ):
            plugin.delete_route(MagicMock(), session, self.route())
        session.call.assert_called_once_with("staticroute.delete", 7)

    @pytest.mark.parametrize(
        "destination,expected",
        [
            ("0.0.0.0/0", True),
            ("::/0", True),
            ("0.0.0.0/0.0.0.0", True),
            ("10.0.0.0/8", False),
            ("10.0.0.1", False),
            ("nonsense", False),
            ("", False),
        ],
    )
    def test_is_default_route(self, destination, expected):
        assert is_default_route(destination) is expected


class TestTheListShowsTheWholeOfAnAddress:
    """
    A cut address reads as a different address, not as a cut one. 2001:db8::/64
    cut to 22 columns is 2001:db8:1234:5678::/6, which is a valid prefix.
    """

    def routes(self):
        return [
            {
                "id": 1,
                "destination": "2001:0db8:1234:5678:0000:0000:0000:0000/64",
                "gateway": "2001:0db8:1234:5678:0000:0000:0000:0001",
                "description": "the prefix",
            },
            {
                "id": 2,
                "destination": "2001:0db8:1234:5678:0000:0000:0000:0100/128",
                "gateway": "2001:0db8:1234:5678:0000:0000:0000:0001",
                "description": "a host route",
            },
        ]

    def drawn(self, stdscr):
        return [c.args[2] for c in stdscr.addstr.call_args_list if len(c.args) > 2]

    def test_the_prefix_length_and_the_gateway_survive(self, stdscr):
        plugin = StaticRoutesPlugin()
        session = MagicMock()
        session.call.return_value = self.routes()
        stdscr.getch.side_effect = [ord("q")]
        with patch(f"{SR}.pair", return_value=0):
            plugin.run(stdscr, session)
        shown = "\n".join(self.drawn(stdscr))
        assert "2001:db8:1234:5678::/64" in shown
        assert "2001:db8:1234:5678::100/128" in shown
        assert "2001:db8:1234:5678::1 " in shown or shown.endswith(
            "2001:db8:1234:5678::1"
        )
        # The cut that used to happen produced a valid shorter prefix.
        assert "2001:db8:1234:5678::/6 " not in shown

    def test_a_short_list_keeps_the_old_column_widths(self, stdscr):
        plugin = StaticRoutesPlugin()
        session = MagicMock()
        session.call.return_value = [
            {"id": 1, "destination": "10.0.0.0/8", "gateway": "10.0.0.1"}
        ]
        stdscr.getch.side_effect = [ord("q")]
        with patch(f"{SR}.pair", return_value=0):
            plugin.run(stdscr, session)
        header = next(d for d in self.drawn(stdscr) if "Destination" in d)
        assert header.startswith("  Destination" + " " * 11 + "  Gateway")
