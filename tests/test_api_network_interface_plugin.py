"""NetworkInterfacePlugin: the interface list, and the persist of applied changes."""

from unittest.mock import patch

from mock_session import RecordingMockSession
from truenas_tui.plugins.network_interface.fields import (
    build_edit_fields,
    collect_payload,
)
from truenas_tui.plugins.network_interface.view import NetworkInterfacePlugin
from truenas_tui.tui.forms import Form

NI = "truenas_tui.plugins.network_interface.view"


def run_plugin(session, stdscr, keys):
    """
    Run the plugin with keys, a list that ends with q or a function that returns the
    next key. Return the message_dialog mock.
    """
    stdscr.getch.side_effect = keys if callable(keys) else iter(keys)
    with (
        patch(f"{NI}.pair", return_value=0),
        patch(f"{NI}.message_dialog") as message_dialog,
    ):
        NetworkInterfacePlugin().run(stdscr, session)
    return message_dialog


class TestPersist:
    def test_no_checkin_without_applied_changes(self, stdscr):
        """interface.checkin would forget the pending changes, with no rollback."""
        session = RecordingMockSession().override("interface.has_pending_changes", True)
        message_dialog = run_plugin(session, stdscr, [ord("p"), ord("q")])
        assert not session.was_called("interface.checkin")
        assert message_dialog.call_args.args[1] == "Nothing to Persist"

    def test_checkin_while_the_rollback_waits(self, stdscr):
        session = RecordingMockSession().override("interface.checkin_waiting", 42)
        message_dialog = run_plugin(session, stdscr, [ord("p"), ord("q")])
        assert session.was_called("interface.checkin")
        assert message_dialog.call_args.args[1] == "Persisted"


class TestCountdown:
    def test_countdown_follows_the_clock(self):
        plugin = NetworkInterfacePlugin()
        with patch(f"{NI}.time.monotonic", return_value=100.0):
            assert "roll back in 30s" in plugin.status_text(130.0, False)
        with patch(f"{NI}.time.monotonic", return_value=110.5):
            assert "roll back in 20s" in plugin.status_text(130.0, False)

    def test_list_wakes_up_each_second_while_the_rollback_waits(self, stdscr):
        session = RecordingMockSession().override("interface.checkin_waiting", 42)
        run_plugin(session, stdscr, [-1, ord("q")])
        stdscr.timeout.assert_any_call(1000)

    def test_list_loads_again_after_the_rollback(self, stdscr):
        session = RecordingMockSession().override("interface.checkin_waiting", 1)
        now = [100.0]
        keys = iter([-1, ord("q")])

        def wait_for_key():
            now[0] += 5  # The rollback deadline passes while we wait.
            return next(keys)

        with patch(f"{NI}.time.monotonic", side_effect=lambda: now[0]):
            run_plugin(session, stdscr, wait_for_key)
        assert len(session.called_with("interface.query")) == 2


def save_form(stdscr, iface, failover_licensed, session=None):
    """Build the edit form of iface, keep its values and return the API payload."""
    fields = build_edit_fields(
        stdscr, session or RecordingMockSession(), iface, failover_licensed
    )
    form = Form(stdscr, "Test", fields)
    result = form.collect()
    assert form.validate(result) == ""
    return collect_payload(result, iface, failover_licensed)


class TestFailoverGroup:
    def test_no_failover_group_stays_null(self, stdscr):
        """
        A group makes interface.create ask for all the HA addresses, and middleware
        does not accept one for a link aggregation port.
        """
        iface = {"name": "eno1", "type": "PHYSICAL", "failover_group": None}
        assert save_form(stdscr, iface, True)["failover_group"] is None

    def test_failover_group_is_kept(self, stdscr):
        iface = {"name": "eno1", "type": "PHYSICAL", "failover_group": 3}
        assert save_form(stdscr, iface, True)["failover_group"] == 3


class TestMtu:
    def test_jumbo_mtu_is_kept(self, stdscr):
        """The API accepts up to 9216."""
        iface = {"name": "eno1", "type": "PHYSICAL", "mtu": 9216}
        assert save_form(stdscr, iface, False)["mtu"] == 9216

    def test_default_mtu_stays_null(self, stdscr):
        iface = {"name": "eno1", "type": "PHYSICAL", "mtu": None}
        assert save_form(stdscr, iface, False)["mtu"] is None

    def test_mtu_below_68_is_refused(self, stdscr):
        iface = {"name": "eno1", "type": "PHYSICAL", "mtu": 67}
        fields = build_edit_fields(stdscr, RecordingMockSession(), iface, False)
        form = Form(stdscr, "Test", fields)
        assert form.validate(form.collect()) == '"MTU" must be at least 68'


class TestHaLabels:
    """aliases has the addresses of controller 1 (A), and failover_aliases of controller 2."""

    def fields(self, stdscr, node):
        session = RecordingMockSession().override("failover.node", node)
        iface = {"name": "eno1", "type": "PHYSICAL"}
        by_key = {}
        for field in build_edit_fields(stdscr, session, iface, True):
            by_key[field.key] = field
        return by_key

    def test_labels_name_the_controllers(self, stdscr):
        fields = self.fields(stdscr, "B")
        assert fields["_aliases"].label == "Controller 1 (CIDR)"
        assert fields["_failover_aliases"].label == "Controller 2 IPs"

    def test_help_text_tells_which_controller_you_are_on(self, stdscr):
        on_a = self.fields(stdscr, "A")
        assert "You are on" in on_a["_aliases"].help_text
        assert "You are on" not in on_a["_failover_aliases"].help_text
        on_b = self.fields(stdscr, "B")
        assert "You are on" not in on_b["_aliases"].help_text
        assert "You are on" in on_b["_failover_aliases"].help_text


def test_lag_form_offers_only_the_protocols_that_middleware_accepts(stdscr):
    session = RecordingMockSession().override("interface.lag_ports_choices", {})
    iface = {"name": "bond0", "type": "LINK_AGGREGATION", "lag_protocol": "LACP"}
    by_key = {}
    for field in build_edit_fields(stdscr, session, iface, False):
        by_key[field.key] = field
    assert by_key["lag_protocol"].choices == ("LACP", "FAILOVER", "LOADBALANCE")


def drawn_text(win):
    """All the text that the code wrote to win with addstr."""
    text = ""
    for call in win.addstr.call_args_list:
        text += str(call.args[2]) + "\n"
    return text


class TestScroll:
    def test_list_shows_a_selected_interface_below_the_screen(self, stdscr):
        ifaces = []
        for i in range(30):
            ifaces.append({"name": f"vlan{i}", "type": "VLAN"})
        with patch(f"{NI}.pair", return_value=0):
            top = NetworkInterfacePlugin().draw_list(stdscr, ifaces, 25, 0, "")
        assert "vlan25 " in drawn_text(stdscr)
        assert top > 0
