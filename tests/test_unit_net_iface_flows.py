"""
Unit tests for the flows of the network interface plugin: the pending change
status, apply, persist, delete and create.
"""

from unittest.mock import MagicMock, call, patch

from truenas_tui.plugins.network_interface.fields import (
    build_edit_fields,
    collect_payload,
)
from truenas_tui.plugins.network_interface.view import NetworkInterfacePlugin


def make_plugin_and_stdscr():
    plugin = NetworkInterfacePlugin()
    stdscr = MagicMock()
    stdscr.getmaxyx.return_value = (24, 80)
    return plugin, stdscr


def test_get_status_waiting():
    plugin, _ = make_plugin_and_stdscr()
    session = MagicMock()
    session.call.return_value = 45  # 45 seconds remaining
    assert plugin.get_status(session) == (45, False)


def test_get_status_pending():
    plugin, _ = make_plugin_and_stdscr()
    session = MagicMock()
    # First call (checkin_waiting) returns None, second (has_pending_changes) returns True
    session.call.side_effect = [None, True]
    assert plugin.get_status(session) == (None, True)


def test_get_status_idle():
    plugin, _ = make_plugin_and_stdscr()
    session = MagicMock()
    session.call.side_effect = [None, False]
    assert plugin.get_status(session) == (None, False)


def test_get_status_exception():
    plugin, _ = make_plugin_and_stdscr()
    session = MagicMock()
    session.call.side_effect = Exception("API error")
    assert plugin.get_status(session) == (None, False)


def test_apply_changes_success():
    plugin, stdscr = make_plugin_and_stdscr()
    session = MagicMock()
    session.call.return_value = None  # commit succeeds

    with patch("truenas_tui.plugins.network_interface.view.message_dialog") as mock_msg:
        plugin.apply_changes(stdscr, session)

    assert call("interface.commit") in session.call.call_args_list
    mock_msg.assert_called_once()
    # Should show a success dialog (not 'Error')
    call_args = mock_msg.call_args[0]
    assert call_args[1] != "Error"


def test_apply_changes_exception():
    plugin, stdscr = make_plugin_and_stdscr()
    session = MagicMock()
    session.call.side_effect = Exception("commit failed")

    with patch("truenas_tui.plugins.network_interface.view.error_dialog") as mock_msg:
        plugin.apply_changes(stdscr, session)

    mock_msg.assert_called_once()


def test_persist_changes_success():
    plugin, stdscr = make_plugin_and_stdscr()
    session = MagicMock()
    session.call.side_effect = [45, None]  # The rollback waits 45 seconds.

    with patch("truenas_tui.plugins.network_interface.view.message_dialog") as mock_msg:
        plugin.persist_changes(stdscr, session)

    assert session.call.call_args_list == [
        call("interface.checkin_waiting"),
        call("interface.checkin"),
    ]
    mock_msg.assert_called_once()


def test_persist_changes_exception():
    plugin, stdscr = make_plugin_and_stdscr()
    session = MagicMock()
    session.call.side_effect = Exception("checkin failed")

    with patch("truenas_tui.plugins.network_interface.view.error_dialog") as mock_msg:
        plugin.persist_changes(stdscr, session)

    mock_msg.assert_called_once()


def test_delete_confirmed():
    plugin, stdscr = make_plugin_and_stdscr()
    session = MagicMock()
    iface = {"id": "vlan0", "name": "vlan0"}

    with (
        patch(
            "truenas_tui.plugins.network_interface.view.confirm_dialog",
            return_value=True,
        ),
        patch("truenas_tui.plugins.network_interface.view.message_dialog"),
    ):
        plugin.delete_interface(stdscr, session, iface)

    session.call.assert_called_once_with("interface.delete", "vlan0")


def test_delete_cancelled():
    plugin, stdscr = make_plugin_and_stdscr()
    session = MagicMock()
    iface = {"id": "vlan0", "name": "vlan0"}

    with patch(
        "truenas_tui.plugins.network_interface.view.confirm_dialog", return_value=False
    ):
        plugin.delete_interface(stdscr, session, iface)

    session.call.assert_not_called()


def test_delete_api_exception():
    plugin, stdscr = make_plugin_and_stdscr()
    session = MagicMock()
    session.call.side_effect = Exception("permission denied")
    iface = {"id": "vlan0", "name": "vlan0"}

    with (
        patch(
            "truenas_tui.plugins.network_interface.view.confirm_dialog",
            return_value=True,
        ),
        patch("truenas_tui.plugins.network_interface.view.error_dialog") as mock_msg,
    ):
        plugin.delete_interface(stdscr, session, iface)

    mock_msg.assert_called_once()


def test_create_uses_the_values_of_step_2():
    plugin, stdscr = make_plugin_and_stdscr()
    session = MagicMock()
    session.call.return_value = []
    step1 = {"type": "BRIDGE", "name": "mybridge", "description": "first"}
    step2 = {
        "name": "br0",
        "description": "second",
        "ipv4_dhcp": False,
        "ipv6_auto": False,
        "_aliases": [],
        "bridge_members": [],
        "mtu": None,
    }

    with (
        patch("truenas_tui.plugins.network_interface.view.Form") as MockForm,
        patch("truenas_tui.plugins.network_interface.view.message_dialog"),
    ):
        MockForm.return_value.run.side_effect = [step1, step2]
        plugin.create_interface(stdscr, session)

    name_field = MockForm.call_args_list[1].args[2][1]
    assert name_field.key == "name"
    # Middleware refuses a name that does not suit the type, and step 2 is the
    # form that opens again, so the name of a new interface stays editable.
    assert not name_field.readonly
    payload = session.call.call_args_list[-1].args[1]
    assert payload["name"] == "br0"
    assert payload["type"] == "BRIDGE"
    assert payload["description"] == "second"


def test_create_refuses_an_empty_name_in_step_2():
    plugin, stdscr = make_plugin_and_stdscr()
    session = MagicMock()
    session.call.return_value = []
    step1 = {"type": "BRIDGE", "name": "br0", "description": ""}
    empty = {
        "name": "   ",
        "description": "",
        "ipv4_dhcp": False,
        "ipv6_auto": False,
        "_aliases": [],
        "bridge_members": [],
        "mtu": None,
    }

    with (
        patch("truenas_tui.plugins.network_interface.view.Form") as MockForm,
        patch("truenas_tui.tui.forms.error_dialog") as dialog,
        patch("truenas_tui.plugins.network_interface.view.message_dialog"),
    ):
        MockForm.return_value.run.side_effect = [step1, empty, None]
        plugin.create_interface(stdscr, session)

    assert dialog.called
    assert [
        c for c in session.call.call_args_list if c.args[0] == "interface.create"
    ] == []


def test_edit_keeps_the_name_of_an_existing_interface_read_only():
    _, stdscr = make_plugin_and_stdscr()
    session = MagicMock()
    iface = {"id": "eno1", "name": "eno1", "type": "PHYSICAL", "aliases": []}
    fields = build_edit_fields(stdscr, session, iface, False)
    name_field = [f for f in fields if f.key == "name"][0]
    assert name_field.readonly


def test_a_licensed_failover_system_offers_no_dhcp():
    """Middleware refuses DHCP and IPv6 auto on an HA system, as midcli knew."""
    _, stdscr = make_plugin_and_stdscr()
    session = MagicMock()
    session.call.return_value = "A"
    iface = {"id": "eno1", "name": "eno1", "type": "PHYSICAL", "aliases": []}

    without_ha = build_edit_fields(stdscr, session, iface, False)
    with_ha = build_edit_fields(stdscr, session, iface, True)

    assert {f.key for f in without_ha} >= {"ipv4_dhcp", "ipv6_auto"}
    assert {f.key for f in with_ha}.isdisjoint({"ipv4_dhcp", "ipv6_auto"})


def test_a_licensed_failover_system_sends_dhcp_off():
    """The payload says so as well, because the fields are not on the form."""
    result = {"description": "", "_aliases": [], "mtu": None}
    payload = collect_payload(result, {"type": "PHYSICAL"}, True)
    assert payload["ipv4_dhcp"] is False
    assert payload["ipv6_auto"] is False


def test_an_unset_vlan_priority_stays_unset():
    """vlan_pcp is nullable, and a save must not turn "no priority" into 0."""
    _, stdscr = make_plugin_and_stdscr()
    session = MagicMock()
    session.call.return_value = {"eno1": "eno1"}
    vlan = {
        "id": "vlan10",
        "name": "vlan10",
        "type": "VLAN",
        "aliases": [],
        "vlan_parent_interface": "eno1",
        "vlan_tag": 10,
        "vlan_pcp": None,
    }
    fields = build_edit_fields(stdscr, session, vlan, False)
    pcp = [f for f in fields if f.key == "vlan_pcp"][0]
    assert pcp.value == ""
    assert pcp.optional

    payload = collect_payload(
        {"description": "", "_aliases": [], "mtu": None, "vlan_pcp": None}, vlan, False
    )
    assert payload["vlan_pcp"] is None


def test_a_vlan_priority_of_zero_is_shown_as_zero():
    _, stdscr = make_plugin_and_stdscr()
    session = MagicMock()
    session.call.return_value = {"eno1": "eno1"}
    vlan = {
        "id": "vlan10",
        "name": "vlan10",
        "type": "VLAN",
        "aliases": [],
        "vlan_pcp": 0,
    }
    fields = build_edit_fields(stdscr, session, vlan, False)
    pcp = [f for f in fields if f.key == "vlan_pcp"][0]
    assert pcp.value == 0


NI = "truenas_tui.plugins.network_interface.view"


def apply_with(answers, confirm=True):
    """Run apply_changes with middleware answering from a dict of methods."""
    plugin, stdscr = make_plugin_and_stdscr()
    session = MagicMock()
    session.call.side_effect = lambda m, *a, **k: answers.get(m)
    with (
        patch(f"{NI}.confirm_dialog", return_value=confirm) as ask,
        patch(f"{NI}.message_dialog"),
        patch(f"{NI}.error_dialog"),
    ):
        plugin.apply_changes(stdscr, session)
    methods = [c.args[0] for c in session.call.call_args_list]
    return ask, methods


def test_apply_warns_about_the_settings_a_commit_takes_away():
    """A system on DHCP holds a gateway and nameservers the database does not."""
    ask, methods = apply_with(
        {
            "interface.has_pending_changes": True,
            "interface.network_config_to_be_removed": ["ipv4gateway", "nameserver1"],
            "network.configuration.config": {
                "state": {"ipv4gateway": "192.168.1.1", "nameserver1": "8.8.8.8"}
            },
        }
    )
    assert ask.called
    shown = ask.call_args.args[2]
    assert "ipv4gateway" in shown and "192.168.1.1" in shown
    assert "nameserver1" in shown and "8.8.8.8" in shown
    assert "interface.commit" in methods


def test_apply_does_not_commit_when_the_warning_is_declined():
    ask, methods = apply_with(
        {
            "interface.has_pending_changes": True,
            "interface.network_config_to_be_removed": ["ipv4gateway"],
            "network.configuration.config": {"state": {"ipv4gateway": "192.168.1.1"}},
        },
        confirm=False,
    )
    assert ask.called
    assert "interface.commit" not in methods


def test_apply_asks_nothing_when_a_commit_takes_nothing_away():
    ask, methods = apply_with(
        {
            "interface.has_pending_changes": True,
            "interface.network_config_to_be_removed": [],
        }
    )
    assert not ask.called
    assert "interface.commit" in methods


def test_apply_asks_nothing_when_no_change_is_waiting():
    ask, methods = apply_with({"interface.has_pending_changes": False})
    assert not ask.called
    assert "interface.network_config_to_be_removed" not in methods
    assert "interface.commit" in methods


def test_a_check_that_fails_does_not_stop_the_commit():
    """The check is advisory, and the commit still has its rollback."""
    plugin, stdscr = make_plugin_and_stdscr()
    session = MagicMock()

    def call(method, *args, **kwargs):
        if method == "interface.has_pending_changes":
            raise OSError("middleware is busy")
        return None

    session.call.side_effect = call
    with (
        patch(f"{NI}.confirm_dialog") as ask,
        patch(f"{NI}.message_dialog"),
    ):
        plugin.apply_changes(stdscr, session)

    assert not ask.called
    assert call_names(session) == ["interface.has_pending_changes", "interface.commit"]


def call_names(session):
    return [c.args[0] for c in session.call.call_args_list]
