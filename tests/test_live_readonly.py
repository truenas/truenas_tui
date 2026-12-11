#!/usr/bin/env python3
"""
Live read-only integration test against a real TrueNAS server.

Runs the exact same pexpect logic as ixnode/expect.py's
wait_for_boot() and find_ip_addresses() against the real TUI.

SAFE: only read operations — never activates any plugin.

Usage:
    python3 tests/test_live_readonly.py --config /path/to/config.conf
"""

import argparse
import sys

from pexpect_helpers import (
    PKG_ROOT,
    find_ip_addresses,
    run_tests,
    spawn_console,
    wait_for_boot,
)


def start(config_path):
    """Return a function that runs the TUI against the server in config_path."""
    return lambda: spawn_console(
        "-m", "truenas_tui.main", "--config", config_path, cwd=PKG_ROOT
    )


def test_wait_for_boot(config_path):
    """ixnode wait_for_boot() detects our TUI as a booted system."""
    result = wait_for_boot(start(config_path), timeout=20, initial_delay_secs=0)
    assert result is True


def test_find_ip_addresses(config_path):
    """ixnode find_ip_addresses() runs against our TUI without hanging."""
    # The addresses depend on the server, so only check that the function returns.
    ips = find_ip_addresses(start(config_path), itimeout=5, timeout=30)
    assert isinstance(ips, list)


TESTS = (
    test_wait_for_boot,
    test_find_ip_addresses,
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    args = parser.parse_args()

    return run_tests(TESTS, args.config)


if __name__ == "__main__":
    sys.exit(main())
