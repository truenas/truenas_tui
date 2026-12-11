"""
Group 1 – Internal Logic: Network interface helper functions.

Tests alias_str, parse_alias and validate_alias_str directly,
without curses or network.
"""

import pytest

from truenas_tui.plugins.network_interface.fields import (
    alias_str,
    parse_alias,
    validate_alias_str,
)


class TestAliasStr:
    def test_inet_with_netmask(self):
        alias = {"type": "INET", "address": "192.168.1.1", "netmask": 24}
        assert alias_str(alias) == "192.168.1.1/24"

    def test_inet6_with_netmask(self):
        alias = {"type": "INET6", "address": "::1", "netmask": 128}
        assert alias_str(alias) == "::1/128"

    def test_netmask_zero(self):
        alias = {"type": "INET", "address": "0.0.0.0", "netmask": 0}
        assert alias_str(alias) == "0.0.0.0/0"

    def test_netmask_none_omitted(self):
        alias = {"type": "INET", "address": "10.0.0.1", "netmask": None}
        assert alias_str(alias) == "10.0.0.1"

    def test_prefix_length_key_used_as_fallback(self):
        # Some API responses use 'prefix_length' instead of 'netmask'
        alias = {"type": "INET", "address": "10.0.0.1", "prefix_length": 16}
        assert alias_str(alias) == "10.0.0.1/16"

    def test_empty_dict(self):
        # Gracefully handles missing keys
        result = alias_str({})
        assert "/" not in result  # no spurious slash when no netmask


class TestParseAlias:
    def test_valid_ipv4(self):
        alias = parse_alias("192.168.1.1/24")
        assert alias == {"type": "INET", "address": "192.168.1.1", "netmask": 24}

    def test_valid_ipv6(self):
        alias = parse_alias("::1/128")
        assert alias == {"type": "INET6", "address": "::1", "netmask": 128}

    def test_full_ipv6_address(self):
        alias = parse_alias("2001:db8::1/64")
        assert alias["type"] == "INET6"
        assert alias["netmask"] == 64

    def test_ipv4_prefix_zero(self):
        assert parse_alias("0.0.0.0/0")["netmask"] == 0

    def test_ipv4_prefix_max(self):
        assert parse_alias("192.168.1.1/32")["netmask"] == 32

    def test_ipv4_netmask(self):
        assert parse_alias("10.0.0.1/255.255.0.0")["netmask"] == 16


class TestValidateAliasStr:
    def test_valid(self):
        assert validate_alias_str("10.0.0.1/8") is None
        assert validate_alias_str("::1/128") is None

    @pytest.mark.parametrize(
        "entry",
        [
            "192.168.1.1",
            "192.168.1.1/abc",
            "notanip/24",
            "10.0.0.1/33",
            "::1/129",
            "10.0.0.1/-1",
            "",
        ],
    )
    def test_invalid(self, entry):
        assert validate_alias_str(entry)
