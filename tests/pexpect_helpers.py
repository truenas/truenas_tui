"""
Helpers for the tests that run the TUI in a pseudo-terminal with pexpect.

Set TEST_TERM to run the TUI with a different terminal type, such as vt220 for the
serial console or linux for the local console.
"""

import curses
import ipaddress
import os
import sys
import time

import pexpect

__all__ = (
    "BOOT_PATTERNS",
    "CTRL_D",
    "ESC",
    "PKG_ROOT",
    "SCRIPT",
    "TIMEOUT",
    "find_ip_addresses",
    "find_ip_addresses_once",
    "run_tests",
    "spawn",
    "spawn_console",
    "spawn_mock",
    "terminal_key",
    "wait_for_boot",
)

PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(PKG_ROOT, "tests", "run_mock_tui.py")
CTRL_D = "\x04"
ESC = "\x1b"
TIMEOUT = 12
BOOT_PATTERNS = ("The web user interface is at", "Enter an option from 1-")


def spawn(*args, cols=80, rows=24, timeout=TIMEOUT, cwd=None, term=None, env=None):
    """
    Run the Python interpreter with args in a pseudo-terminal. env changes the
    environment, and a value of None removes a variable.
    """
    environ = {**os.environ, "TERM": term or os.environ.get("TEST_TERM", "xterm")}
    for name, value in (env or {}).items():
        if value is None:
            environ.pop(name, None)
        else:
            environ[name] = value
    return pexpect.spawn(
        sys.executable,
        list(args),
        timeout=timeout,
        dimensions=(rows, cols),
        cwd=cwd,
        env=environ,
    )


def spawn_mock(local=False, menu=False, cols=80, rows=24, term=None, env=None):
    """Run the TUI against the mock session."""
    args = [SCRIPT]
    if local:
        args.append("--local")
    if menu:
        args.append("--menu")
    return spawn(*args, cols=cols, rows=rows, term=term, env=env)


def spawn_console(*args, cwd=None):
    """Run python with args, and start it again each time it exits, as getty does."""
    loop = f"import subprocess, sys\nwhile True:\n    subprocess.call([sys.executable, *{list(args)!r}])"
    return spawn("-c", loop, cwd=cwd)


def terminal_key(capability):
    """
    Return what the test terminal sends for a key, such as kcud1 for Down. When
    terminfo has no entry for the terminal, the TUI uses FALLBACK_TERM.
    """
    # QA runs this module without the package, so import it only here.
    from truenas_tui.main import FALLBACK_TERM

    with open(os.devnull, "w") as f:
        try:
            curses.setupterm(os.environ.get("TEST_TERM", "xterm"), f.fileno())
        except curses.error:
            curses.setupterm(FALLBACK_TERM, f.fileno())
    return curses.tigetstr(capability)


# QA dependency. These copy ixnode/expect.py on the test_engineering branch of
# api-ci-testbed, which QA uses. Keep them the same. Only the virsh spawn is changed.


def wait_for_boot(start, timeout, initial_delay_secs=20):
    """Wait for the specified virtual machine to boot an present the menu."""
    child = start()
    # We may want to sleep past the initial GRUB menu
    if initial_delay_secs:
        time.sleep(initial_delay_secs)

    # We send a return just in case we were late to the party
    child.sendline()
    index = child.expect(list(BOOT_PATTERNS), timeout=timeout)
    if index in [0, 1]:
        return True
    raise TimeoutError("Failed to detect the system was booted")


def find_ip_addresses_once(start, itimeout=5, timeout=30):
    ips = set()
    child = start()
    try:
        child.sendline(CTRL_D)
        while timeout > 0:
            index = child.expect(list(BOOT_PATTERNS), timeout=itimeout)
            timeout -= itimeout
            if index in [0, 1]:
                if index == 1:
                    child.sendline(CTRL_D)
                else:
                    try:
                        while child.expect(
                            ["http://", "https://"], timeout=itimeout
                        ) in [
                            0,
                            1,
                        ]:
                            index = child.expect([":"], timeout=1)
                            timeout -= itimeout + 1
                            if index == 0:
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
        child.close()


def find_ip_addresses(start, itimeout=5, timeout=100, retries=3):
    """
    Return a list of IP addresses as advertised on the console.

    Once a HA system is configured this will no longer function
    on the STANDBY node.
    """
    for i in range(retries, 0, -1):
        try:
            return find_ip_addresses_once(start, itimeout, timeout)
        except Exception as e:
            if i != 1:
                continue
            raise e from None
    return None  # to Stop linter to complain even if this is not reached.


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
