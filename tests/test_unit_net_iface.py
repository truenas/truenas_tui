"""Unit tests for pure/near-pure helpers in plugins/network_interface."""

from unittest.mock import MagicMock, call, patch

from truenas_tui.plugins.network_interface.fields import (
    alias_str,
    build_edit_fields,
    choice_idx,
    collect_payload,
    iface_summary,
    parse_ip_only,
    validate_alias_str,
    validate_ip_only,
)
from truenas_tui.plugins.network_interface.view import NetworkInterfacePlugin


def test_alias_str_with_netmask():
    alias = {"address": "192.168.1.1", "netmask": 24}
    assert alias_str(alias) == "192.168.1.1/24"


def test_alias_str_with_prefix_length():
    alias = {"address": "10.0.0.1", "prefix_length": 8}
    assert alias_str(alias) == "10.0.0.1/8"


def test_alias_str_no_prefix():
    alias = {"address": "192.168.1.1"}
    assert alias_str(alias) == "192.168.1.1"


def test_summary_basic():
    iface = {
        "name": "eno1",
        "type": "PHYSICAL",
        "aliases": [{"type": "INET", "address": "192.168.1.1", "netmask": 24}],
        "state": {"aliases": []},
    }
    result = iface_summary(iface)
    assert "eno1" in result
    assert "192.168.1.1/24" in result


def test_summary_no_addresses():
    iface = {
        "name": "eno2",
        "type": "PHYSICAL",
        "aliases": [],
        "state": {"aliases": []},
    }
    result = iface_summary(iface)
    assert "eno2" in result
    assert "no addresses" in result


def test_summary_ipv6():
    iface = {
        "name": "eno3",
        "type": "PHYSICAL",
        "aliases": [{"type": "INET6", "address": "2001:db8::1", "netmask": 64}],
        "state": {"aliases": []},
    }
    result = iface_summary(iface)
    assert "2001:db8::1/64" in result


def test_summary_state_aliases():
    iface = {
        "name": "eno4",
        "type": "PHYSICAL",
        "aliases": [],
        "state": {"aliases": [{"type": "INET", "address": "10.0.0.1", "netmask": 8}]},
    }
    result = iface_summary(iface)
    assert "10.0.0.1/8" in result


def test_summary_non_physical_type_shown():
    iface = {
        "name": "vlan0",
        "type": "VLAN",
        "aliases": [],
        "state": {"aliases": []},
    }
    result = iface_summary(iface)
    assert "[VLAN]" in result


def test_summary_physical_type_not_shown():
    iface = {
        "name": "eno1",
        "type": "PHYSICAL",
        "aliases": [],
        "state": {"aliases": []},
    }
    result = iface_summary(iface)
    assert "[PHYSICAL]" not in result


def test_summary_uses_id_fallback():
    iface = {"id": "bond0", "type": "PHYSICAL", "aliases": [], "state": {"aliases": []}}
    result = iface_summary(iface)
    assert "bond0" in result


def test_validate_alias_str_valid():
    assert validate_alias_str("10.0.0.1/8") is None


def test_validate_alias_str_invalid():
    err = validate_alias_str("not-valid")
    assert err is not None
    assert isinstance(err, str)


def test_validate_ip_only_valid_ipv4():
    assert validate_ip_only("192.168.1.1") is None


def test_validate_ip_only_valid_ipv6():
    assert validate_ip_only("2001:db8::1") is None


def test_validate_ip_only_with_slash():
    err = validate_ip_only("192.168.1.1/24")
    assert err is not None


def test_validate_ip_only_invalid():
    err = validate_ip_only("not-an-ip")
    assert err is not None


def test_parse_ip_only_ipv4():
    result = parse_ip_only("10.0.0.1")
    assert result == {"type": "INET", "address": "10.0.0.1"}


def test_parse_ip_only_ipv6():
    result = parse_ip_only("2001:db8::1")
    assert result == {"type": "INET6", "address": "2001:db8::1"}


def test_choice_idx_found():
    assert choice_idx(["A", "B", "C"], "B") == 1


def test_choice_idx_first():
    assert choice_idx(["A", "B", "C"], "A") == 0


def test_choice_idx_missing():
    assert choice_idx(["A", "B", "C"], "X") == 0


def test_choice_idx_empty_list():
    assert choice_idx([], "A") == 0


def make_basic_result(**overrides):
    base = {
        "description": "test iface",
        "ipv4_dhcp": False,
        "ipv6_auto": False,
        "_aliases": [],
        "mtu": None,
    }
    base.update(overrides)
    return base


def test_collect_basic_fields():
    result = make_basic_result(description="My Interface")
    payload = collect_payload(result, {"type": "PHYSICAL"}, False)
    assert isinstance(payload, dict)
    assert payload["description"] == "My Interface"
    assert payload["ipv4_dhcp"] is False
    assert payload["ipv6_auto"] is False
    assert payload["aliases"] == []


def test_collect_mtu_empty():
    result = make_basic_result(mtu=None)
    payload = collect_payload(result, {"type": "PHYSICAL"}, False)
    assert payload["mtu"] is None  # The default MTU


def test_collect_mtu_nonzero():
    result = make_basic_result(mtu=9000)
    payload = collect_payload(result, {"type": "PHYSICAL"}, False)
    assert payload["mtu"] == 9000


def test_collect_dhcp_mode():
    result = make_basic_result(ipv4_dhcp=True, ipv6_auto=True)
    payload = collect_payload(result, {"type": "PHYSICAL"}, False)
    assert payload["ipv4_dhcp"] is True
    assert payload["ipv6_auto"] is True


def test_collect_aliases():
    result = make_basic_result(_aliases=["192.168.1.1/24", "2001:db8::1/64"])
    payload = collect_payload(result, {"type": "PHYSICAL"}, False)
    assert payload["aliases"] == [
        {"type": "INET", "address": "192.168.1.1", "netmask": 24},
        {"type": "INET6", "address": "2001:db8::1", "netmask": 64},
    ]


def test_collect_vlan():
    result = {
        "description": "",
        "_aliases": [],
        "vlan_parent_interface": "eno1",
        "vlan_tag": 100,
        "vlan_pcp": 2,
        "mtu": 1500,
    }
    payload = collect_payload(result, {"type": "VLAN"}, False)
    assert isinstance(payload, dict)
    assert payload["vlan_parent_interface"] == "eno1"
    assert payload["vlan_tag"] == 100
    assert payload["vlan_pcp"] == 2
    assert payload["mtu"] == 1500


def test_collect_bridge():
    result = {
        "description": "",
        "_aliases": [],
        "bridge_members": ["eno1", "eno2"],
        "mtu": None,
    }
    payload = collect_payload(result, {"type": "BRIDGE"}, False)
    assert isinstance(payload, dict)
    assert payload["bridge_members"] == ["eno1", "eno2"]


def test_collect_lag():
    result = {
        "description": "",
        "_aliases": [],
        "lag_protocol": "LACP",
        "lag_ports": ["eno1", "eno2"],
        "xmit_hash_policy": "LAYER2+3",
        "lacpdu_rate": "SLOW",
        "mtu": None,
    }
    payload = collect_payload(result, {"type": "LINK_AGGREGATION"}, False)
    assert isinstance(payload, dict)
    assert payload["lag_protocol"] == "LACP"
    assert payload["lag_ports"] == ["eno1", "eno2"]
    assert payload["xmit_hash_policy"] == "LAYER2+3"
    assert payload["lacpdu_rate"] == "SLOW"


def test_collect_failover_licensed():
    result = {
        "description": "",
        "_aliases": [],
        "failover_critical": True,
        "failover_group": 2,
        "_failover_aliases": ["10.0.0.1"],
        "_failover_virtual_aliases": ["10.0.0.254"],
        "mtu": None,
    }
    payload = collect_payload(result, {"type": "PHYSICAL"}, failover_licensed=True)
    assert isinstance(payload, dict)
    # DHCP must be False when HA licensed
    assert payload["ipv4_dhcp"] is False
    assert payload["ipv6_auto"] is False
    assert payload["failover_critical"] is True
    assert payload["failover_group"] == 2
    assert payload["failover_aliases"] == [{"type": "INET", "address": "10.0.0.1"}]
    assert payload["failover_virtual_aliases"] == [
        {"type": "INET", "address": "10.0.0.254"}
    ]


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

    session.call.assert_called_once_with("interface.commit")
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


def test_alias_with_a_zero_prefix_length_is_refused():
    """A /0 alias makes middleware hold every network as used by this interface."""
    for s in ("192.168.1.1/0", "0.0.0.0/0", "2001:db8::1/0", "::/0"):
        assert validate_alias_str(s) is not None


def test_alias_with_the_smallest_real_prefix_length_is_accepted():
    assert validate_alias_str("192.168.1.1/1") is None
    assert validate_alias_str("2001:db8::1/1") is None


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
