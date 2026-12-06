"""
Helpers for the tests that run the TUI in a pseudo-terminal with pexpect.

wait_for_boot() and find_ip_addresses() copy the functions in ixnode/expect.py of
api-ci-testbed, so that the tests use the same patterns as CI. Set TEST_TERM to run
the TUI with a different terminal type, such as vt220 for the serial console.
"""

import ipaddress
import os
import sys

import pexpect

__all__ = (
    "BOOT_PATTERNS",
    "CTRL_D",
    "ESC",
    "PKG_ROOT",
    "SCRIPT",
    "TIMEOUT",
    "find_ip_addresses",
    "run_tests",
    "spawn",
    "spawn_mock",
    "wait_for_boot",
)

PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(PKG_ROOT, "tests", "run_mock_tui.py")
CTRL_D = "\x04"
ESC = "\x1b"
TIMEOUT = 12
BOOT_PATTERNS = ("The web user interface is at", "Enter an option from 1-")


def spawn(*args, cols=80, rows=24, timeout=TIMEOUT, cwd=None):
    """Run the Python interpreter with args in a pseudo-terminal."""
    return pexpect.spawn(
        sys.executable,
        list(args),
        timeout=timeout,
        dimensions=(rows, cols),
        cwd=cwd,
        env={**os.environ, "TERM": os.environ.get("TEST_TERM", "xterm")},
    )


def spawn_mock(local=False, menu=False, cols=80, rows=24):
    """Run the TUI against the mock session."""
    args = [SCRIPT]
    if local:
        args.append("--local")
    if menu:
        args.append("--menu")
    return spawn(*args, cols=cols, rows=rows)


def wait_for_boot(start, timeout=10):
    """Copy of ixnode wait_for_boot(). start() returns a new pexpect child."""
    child = start()
    child.sendline()
    index = child.expect(list(BOOT_PATTERNS), timeout=timeout)
    if index in [0, 1]:
        child.close(force=True)
        return True
    child.close(force=True)
    raise TimeoutError("boot not detected")


def find_ip_addresses(start, itimeout=5, timeout=30):
    """Copy of ixnode find_ip_addresses(). start() returns a new pexpect child."""
    ips = set()
    child = start()
    try:
        child.sendline()
        while timeout > 0:
            index = child.expect(list(BOOT_PATTERNS), timeout=itimeout)
            timeout -= itimeout
            if index in [0, 1]:
                if index == 1:
                    child.sendline(CTRL_D)
                else:
                    try:
                        while child.expect(["http://", "https://"], timeout=1) in [
                            0,
                            1,
                        ]:
                            i = child.expect([":"], timeout=1)
                            timeout -= 2
                            if i == 0:
                                for line in child.before.decode("utf-8").split("\n"):
                                    addr = line.strip()
                                    try:
                                        ipaddress.ip_address(addr)
                                        ips.add(addr)
                                    except ValueError:
                                        pass
                        return list(ips)
                    except pexpect.exceptions.TIMEOUT:
                        return list(ips)
    finally:
        child.close(force=True)
    return list(ips)


def run_tests(tests, *args):
    """Run the tests outside pytest, print the result of each, and return the exit code."""
    passed = failed = 0
    for test in tests:
        name = test.__name__
        try:
            test(*args)
            print(f"  PASS  {name}")
            passed += 1
        except Exception as e:
            print(f"  FAIL  {name}")
            print(f"        {e}")
            failed += 1

    print(f"\n{passed}/{passed + failed} tests passed", end="")
    if failed:
        print(f"  ({failed} FAILED)")
        return 1
    print()
    return 0
