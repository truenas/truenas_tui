"""
Helpers for the console, where systemd starts truenas_tui as `cli --menu` on a getty.
"""

import contextlib
import os
import pwd
import signal
import sys

from truenas_tui.session import Session

__all__ = (
    "MAX_RECORDS",
    "SAFE_SHELLS",
    "KernelMessages",
    "is_main_console",
    "spawn_shell",
    "switch_to_login",
    "ui_urls",
    "watch_kernel_messages",
)


SAFE_SHELLS = frozenset(
    {
        "/usr/bin/sh",
        "/bin/sh",
        "/usr/bin/bash",
        "/bin/bash",
        "/usr/bin/dash",
        "/bin/dash",
        "/usr/bin/zsh",
        "/bin/zsh",
    }
)

# Read at most this many records at a time, so that a flood of messages cannot keep
# us reading. The rest stay in the kernel ring buffer for the next read.
MAX_RECORDS = 10000


def ui_urls(session: Session) -> list[str]:
    """
    Return the web UI URLs. Try failover.get_ips first. When that call
    is denied or unavailable, construct https:// URLs from the active INET
    interface addresses. When interface.query also fails, raise its error.
    """
    urls: list[str] = []
    if session.config.server:
        # The address in the config is the address that reaches the server.
        return [f"https://{session.config.server}"]
    try:
        # failover.get_ips is the public form of the private method
        # system.general.get_ui_urls. It also works on a system that is not HA.
        urls = session.call("failover.get_ips") or []
    except Exception:
        pass
    if not urls:
        for iface in session.call("interface.query"):
            for alias in (iface.get("state") or {}).get("aliases", []):
                if alias.get("type") == "INET":
                    urls.append(f"https://{alias['address']}")
    return urls


def is_main_console() -> bool:
    """Return True for the copy that systemd starts on a console getty, as midcli does."""
    return os.getppid() == 1 or os.environ.get("_IS_MAIN_CLI") == "1"


def spawn_shell() -> None:
    """
    Run the login shell of the user in their home directory. Use zsh when the shell is
    not a known shell.
    """
    try:
        user = pwd.getpwuid(os.getuid())
    except Exception:
        shell = ""
    else:
        shell = user.pw_shell
        with contextlib.suppress(OSError):
            os.chdir(user.pw_dir)  # getty starts the menu in /.
    if shell not in SAFE_SHELLS:
        shell = "/usr/bin/zsh"
    os.system(shell)


def switch_to_login() -> None:
    """Replace this process with a login prompt on the same terminal."""
    try:
        terminal = os.path.relpath(os.ttyname(sys.stdout.fileno()), "/dev")
    except OSError:
        os.execv("/bin/login", ["/bin/login"])
    os.execv("/sbin/agetty", ["/sbin/agetty", "--noclear", "--keep-baud", terminal])


class KernelMessages:
    """
    New records in /dev/kmsg. The kernel also prints some of them on the console,
    over the curses screen.
    """

    def __init__(self) -> None:
        self.fd = os.open("/dev/kmsg", os.O_RDONLY | os.O_NONBLOCK)
        os.lseek(self.fd, 0, os.SEEK_END)  # Skip the messages from before we started.
        try:
            with open("/proc/sys/kernel/printk") as f:
                self._console_level = int(f.read().split()[0])
        except (OSError, ValueError, IndexError):
            self._console_level = 8  # Assume that every message is on the console.

    def drain(self) -> bool:
        """Read the waiting records. Return True if the console shows one of them."""
        printed = False
        for _ in range(MAX_RECORDS):
            try:
                record = os.read(self.fd, 8192)
            except BlockingIOError:
                break
            except BrokenPipeError:
                printed = True  # The kernel overwrote records before we read them.
                continue
            # A record starts with "<facility * 8 + level>,<sequence>,...".
            level = int(record.split(b",", 1)[0]) & 7
            printed = printed or level < self._console_level
        return printed


def watch_kernel_messages() -> KernelMessages | None:
    """
    On tty1 or another kernel console, stop the systemd status messages and return the
    kernel messages to watch. Return None on other terminals.
    """
    if sys.platform != "linux":
        return None
    try:
        terminal = os.path.basename(os.ttyname(sys.stdout.fileno()))
        # With no console= on the kernel command line, the list has tty0, not tty1.
        if terminal != "tty1":
            with open("/sys/class/tty/console/active") as f:
                if terminal not in f.read().split():
                    return None
        # SIGRTMIN+21 tells systemd to stop showing status messages on the console.
        os.kill(1, signal.SIGRTMIN + 21)
        return KernelMessages()
    except OSError:
        return None
