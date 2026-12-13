"""Unit tests for pure/near-pure helpers in plugins/network_interface."""

from truenas_tui.plugins.network_interface.fields import (
    alias_str,
    choice_idx,
    collect_payload,
    iface_summary,
    parse_ip_only,
    validate_alias_str,
    validate_ip_only,
)


def test_alias_str_with_netmask():
    alias = {"address": "192.168.1.1", "netmask": 24}
    assert alias_str(alias) == "192.168.1.1/24"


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


def test_alias_with_a_zero_prefix_length_is_refused():
    """A /0 alias makes middleware hold every network as used by this interface."""
    for s in ("192.168.1.1/0", "0.0.0.0/0", "2001:db8::1/0", "::/0"):
        assert validate_alias_str(s) is not None


def test_alias_with_the_smallest_real_prefix_length_is_accepted():
    assert validate_alias_str("192.168.1.1/1") is None
    assert validate_alias_str("2001:db8::1/1") is None


class TestTheSummaryFitsTheScreen:
    """
    The list cuts each line at the width of the screen, and the active
    addresses are at the end of it. Every interface has a link local address
    that nobody configured, so repeating the configured addresses under act:
    and adding that one made the line longer than the screen on a box with one
    address.
    """

    def iface(self, aliases, state_aliases):
        return {
            "name": "enp1s0",
            "type": "PHYSICAL",
            "aliases": aliases,
            "state": {"aliases": state_aliases},
        }

    def test_one_address_and_a_link_local_fits(self):
        summary = iface_summary(
            self.iface(
                [{"type": "INET", "address": "192.168.1.100", "netmask": 24}],
                [
                    {"type": "INET", "address": "192.168.1.100", "netmask": 24},
                    {
                        "type": "INET6",
                        "address": "fe80::5054:ff:fe12:3456",
                        "netmask": 64,
                    },
                ],
            )
        )
        assert len(summary) <= 77
        assert "192.168.1.100/24" in summary
        assert "fe80:" not in summary
        assert "act:" not in summary

    def test_a_dual_stack_interface_fits(self):
        summary = iface_summary(
            self.iface(
                [
                    {"type": "INET", "address": "192.168.1.100", "netmask": 24},
                    {
                        "type": "INET6",
                        "address": "2001:db8:1234:5678::100",
                        "netmask": 64,
                    },
                ],
                [
                    {"type": "INET", "address": "192.168.1.100", "netmask": 24},
                    {
                        "type": "INET6",
                        "address": "2001:db8:1234:5678::100",
                        "netmask": 64,
                    },
                    {"type": "INET6", "address": "fe80::1", "netmask": 64},
                ],
            )
        )
        assert len(summary) <= 77
        assert "2001:db8:1234:5678::100/64" in summary

    def test_a_configuration_that_never_reached_the_kernel_says_so(self):
        """This must not read the same as an interface that is working."""
        summary = iface_summary(
            self.iface(
                [{"type": "INET", "address": "192.168.1.100", "netmask": 24}],
                [{"type": "INET6", "address": "fe80::1", "netmask": 64}],
            )
        )
        assert "act: none" in summary

    def test_an_address_nobody_configured_is_named(self):
        summary = iface_summary(
            self.iface(
                [{"type": "INET", "address": "192.168.1.100", "netmask": 24}],
                [
                    {"type": "INET", "address": "192.168.1.100", "netmask": 24},
                    {"type": "INET", "address": "10.9.9.9", "netmask": 24},
                ],
            )
        )
        assert "act:" in summary
        assert "10.9.9.9/24" in summary
