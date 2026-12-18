#!/usr/bin/env python3
"""
Verifies that the TUI is compatible with the pexpect patterns used by
ixnode/expect.py for boot detection and console interaction.

Uses the copies of wait_for_boot() and find_ip_addresses() from ixnode/expect.py
in pexpect_helpers.py.

Run with:
    python3 tests/test_expect_compat.py
"""

import sys

import pexpect

from pexpect_helpers import (
    CTRL_D,
    SCRIPT,
    find_ip_addresses,
    run_tests,
    spawn_console,
    spawn_mock,
    wait_for_boot,
)


def console():
    """The TUI on a console, where getty starts it again after Ctrl+D."""
    return spawn_console(SCRIPT, "--menu")


def test_wait_for_boot():
    """ixnode wait_for_boot() detects the TUI as a booted system."""
    child = spawn_mock(menu=True)
    try:
        assert wait_for_boot(lambda: child, timeout=10, initial_delay_secs=0) is True
    finally:
        child.close(force=True)


def test_wait_for_boot_at_the_menu():
    """A system that already shows the menu shows the prompt again after Enter."""
    child = spawn_mock(menu=True)
    try:
        child.expect("Enter an option from 1-", timeout=10)
        assert wait_for_boot(lambda: child, timeout=10, initial_delay_secs=0) is True
    finally:
        child.close(force=True)


def test_find_ip_addresses_returns():
    """ixnode find_ip_addresses() completes without hanging."""
    ips = find_ip_addresses(console, timeout=30)
    assert isinstance(ips, list)


def test_find_ip_addresses_extracts_ip():
    """find_ip_addresses() extracts the IP from the URL banner."""
    ips = find_ip_addresses(console, timeout=30)
    assert len(ips) > 0, f"expected at least one IP, got {ips!r}"
    # The mock returns https://192.168.1.108
    assert "192.168.1.108" in ips, f"expected 192.168.1.108 in {ips!r}"


def test_ctrl_d_exits_from_menu():
    """CTRL+D sent after detecting the menu causes clean process exit."""
    child = spawn_mock(menu=True)
    try:
        child.expect("Enter an option from 1-", timeout=10)
        child.sendline(CTRL_D)
        child.expect(pexpect.EOF, timeout=5)
    finally:
        child.close(force=True)
    assert child.exitstatus == 0


def test_plugin_active_ctrl_d_still_exits():
    """CTRL+D exits cleanly even when a plugin is open ('1' and Enter opened it)."""
    child = spawn_mock(menu=True)
    try:
        child.expect("Enter an option from 1-", timeout=10)
        child.send("1\r")
        child.sendline(CTRL_D)
        child.expect(pexpect.EOF, timeout=5)
    finally:
        child.close(force=True)


TESTS = (
    test_wait_for_boot,
    test_wait_for_boot_at_the_menu,
    test_find_ip_addresses_returns,
    test_find_ip_addresses_extracts_ip,
    test_ctrl_d_exits_from_menu,
    test_plugin_active_ctrl_d_still_exits,
)


if __name__ == "__main__":
    sys.exit(run_tests(TESTS))
