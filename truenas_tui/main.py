"""
truenas-tui entry point.

Usage::

    truenas-tui [--config /path/to/config.conf] [--menu]

The package also installs the midcli command names. `cli` is the same as
`truenas-tui`. `cli_console` always starts in --menu mode.

If --config is not specified the default path is used:
    ~/.config/truenas_tui.conf

If that file does not exist (or the [truenas] section has no 'server' key)
the client will attempt a local AF_UNIX connection to the middleware socket.

--menu enables the legacy midcli-compatible numbered menu mode (type a number
and Enter, footer "Enter an option from 1-N:").  Without --menu the cleaner
default mode is used (arrow keys + Enter, no number labels).
"""

import argparse
import contextlib
import curses
import os
import signal
import sys
import time

from truenas_api_client.exc import ClientException

from . import console
from .config import Config, ConfigError
from .plugins.base import BasePlugin
from .plugins.legacy_linux_shell.view import LinuxShellPlugin
from .plugins.legacy_password.view import PasswordPlugin, SetupAdministratorPlugin
from .plugins.legacy_reboot.view import RebootPlugin
from .plugins.legacy_reset_config.view import ResetConfigPlugin
from .plugins.legacy_shutdown.view import ShutdownPlugin
from .plugins.my_account.view import MyAccountPlugin
from .plugins.network.view import NetworkPlugin
from .plugins.network_interface.view import NetworkInterfacePlugin
from .plugins.network_settings.view import NetworkSettingsPlugin
from .plugins.onetime_password.view import OnetimePasswordPlugin
from .plugins.power_control.view import PowerControlPlugin
from .plugins.static_routes.view import StaticRoutesPlugin
from .session import Session
from .tui import HardExit, set_signal_handler
from .tui.colors import init_colors
from .tui.main_view import MainView

__all__ = (
    "DEFAULT_MENU",
    "LEGACY_MENU",
    "connect",
    "has_local_administrator",
    "main",
    "main_console",
    "menu_plugins",
    "parse_args",
    "prepare_terminal",
    "print_ui_urls",
    "tui_main",
)


# In --menu mode, the number of an item is its position in LEGACY_MENU, which has
# the order of midcli --menu. TuiSettingsPlugin is in neither menu. In the default
# mode, the 's' key opens it.
DEFAULT_MENU: tuple[type[BasePlugin], ...] = (
    NetworkPlugin,
    MyAccountPlugin,
    PowerControlPlugin,
)
LEGACY_MENU: tuple[type[BasePlugin], ...] = (
    NetworkInterfacePlugin,
    NetworkSettingsPlugin,
    StaticRoutesPlugin,
    PasswordPlugin,
    OnetimePasswordPlugin,
    ResetConfigPlugin,
    LinuxShellPlugin,
    RebootPlugin,
    ShutdownPlugin,
)


def menu_plugins(session: Session, menu_mode: bool) -> list[BasePlugin]:
    """
    Instantiate the menu for this mode, hiding LOCAL_ONLY items on remote sessions.

    When there is no local administrator, the legacy menu offers to set one up and
    hides the one-time password, as midcli does.
    """
    menu = LEGACY_MENU if menu_mode else DEFAULT_MENU
    if menu_mode and not has_local_administrator(session):
        menu = tuple(
            SetupAdministratorPlugin if cls is PasswordPlugin else cls
            for cls in menu
            if cls is not OnetimePasswordPlugin
        )
    plugins: list[BasePlugin] = []
    for cls in menu:
        if not (cls.LOCAL_ONLY and session.config.server):
            plugins.append(cls())
    return plugins


def has_local_administrator(session: Session) -> bool:
    try:
        return bool(session.call("user.has_local_administrator_set_up"))
    except Exception:
        return True  # PasswordPlugin also assumes an administrator when the call fails.


def print_ui_urls(session: Session) -> None:
    """
    Print web UI URLs to stdout BEFORE entering curses.

    This output is required by ixnode/expect.py's find_ip_addresses()
    which scans the console byte stream for "The web user interface is at:"
    followed by http/https URLs to extract the server IP.  Without this
    plain-text banner the expect script cannot detect the server address.

    The main view shows the same URLs, from console.ui_urls().
    """
    try:
        urls = console.ui_urls(session)
    except Exception:
        urls = []

    print()
    if urls:
        print("The web user interface is at:")
        for url in urls:
            print(url)
    else:
        print("The web interface could not be accessed.")
        print("Please check network configuration.")
    print()
    sys.stdout.flush()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="TrueNAS Terminal User Interface",
    )
    parser.add_argument(
        "--config",
        metavar="FILE",
        default=None,
        help="Path to config file (default: ~/.config/truenas_tui.conf)",
    )
    parser.add_argument(
        "--menu",
        action="store_true",
        help="Legacy midcli-compatible numbered menu mode",
    )
    # midcli flags. The tty1 getty service sends --pager. sshd calls a login shell
    # with -c and the command.
    parser.add_argument("--pager", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("-c", "--command", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.command is not None:
        parser.exit(1, "The command line CLI was removed. Use midclt call.\n")
    return args


def tui_main(
    stdscr: curses.window,
    session: Session,
    menu_mode: bool = False,
    kernel_messages: console.KernelMessages | None = None,
) -> None:
    """Called by curses.wrapper after the terminal is initialised."""
    # After Esc, curses waits this many milliseconds for the rest of an arrow key
    # sequence. The default of 1000 makes the Esc key slow to close a dialog.
    curses.set_escdelay(25)
    init_colors(session.tui_prefs.theme)
    plugins = menu_plugins(session, menu_mode)
    MainView(stdscr, session, plugins, menu_mode, kernel_messages).run()


def prepare_terminal() -> None:
    """Set the signal handlers and the terminal type. The mock TUI of the tests also calls this."""
    # Middleware sends SIGUSR1 to /usr/bin/cli, and the default action stops the
    # process. Ctrl+C sends SIGINT and Ctrl+\ sends SIGQUIT, also while the menu
    # waits for a shell. A shell that the menu starts gets the default actions
    # again, because exec() does not keep a handler.
    for signum in (signal.SIGUSR1, signal.SIGINT, signal.SIGQUIT):
        set_signal_handler(signum, lambda signum, frame: None)
    try:
        curses.setupterm()
    except curses.error:
        # The system has no terminfo entry for TERM, for example xterm-kitty over
        # SSH. Most terminal emulators can work as xterm-256color.
        os.environ["TERM"] = "xterm-256color"


def connect(session: Session) -> None:
    """Connect. While middleware starts, try again 5 times, 2 seconds apart, as midcli does."""
    for _ in range(5):
        try:
            session.connect()
            return
        except (TimeoutError, FileNotFoundError, ConnectionRefusedError):
            # A middleware that has not finished starting gives one of these.
            # The socket file is missing until it binds, and a bound socket
            # refuses a connection until it listens.
            pass
        except ClientException as e:
            if e.error != "Failed connection handshake":
                raise
        time.sleep(2)
    session.connect()


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    # ps and top show the name of the script, such as cli. Middleware finds the menu
    # by its command line, which does not change.
    with contextlib.suppress(OSError), open("/proc/self/comm", "w") as f:
        f.write("truenas_tui")
    if not (os.isatty(0) and os.isatty(1)):
        # sshd runs the login shell with no terminal for "ssh host command".
        sys.exit("The menu needs a terminal. Use ssh -t.")
    prepare_terminal()
    main_console = console.is_main_console()
    config: Config | None = None

    try:
        config = Config(args.config)
        session = Session(config)
        connect(session)
    except Exception as e:
        if main_console:
            # When middleware does not work, this shell is the only way in from the
            # console. When the shell exits, getty starts us again.
            if isinstance(e, ConfigError):
                reason = str(e)
            elif isinstance(e, (FileNotFoundError, ConnectionRefusedError)):
                reason = "middleware is not running"  # The words of midcli.
            elif isinstance(e, TimeoutError):
                reason = "middleware is not responding"
            else:
                reason = f"Failed to connect to TrueNAS: {e}"
            print(f"{reason}. Press Enter to open shell.")
            try:
                input()
            except EOFError:
                sys.exit(1)  # Ctrl+D exits, as in midcli.
            console.spawn_shell()
            return
        if isinstance(e, ConfigError):
            print(str(e), file=sys.stderr)
        elif (
            isinstance(e, FileNotFoundError)
            and config is not None
            and config.server is None
        ):
            print(
                "Error: cannot find the local TrueNAS middleware socket.\n"
                "\n"
                "If you are not running this on a TrueNAS system, supply a\n"
                "config file with the remote server address:\n"
                "\n"
                "    truenas-tui --config /path/to/config.conf\n"
                "\n"
                "Config file format (~/.config/truenas_tui.conf):\n"
                "\n"
                "    [truenas]\n"
                "    server       = 192.168.1.108\n"
                "    username     = admin\n"
                "    api_key_path = /path/to/api.key\n"
                "    verify_ssl   = true\n",
                file=sys.stderr,
            )
        else:
            print(f"Failed to connect to TrueNAS: {e}", file=sys.stderr)
        sys.exit(1)

    if main_console:
        try:
            console_menu = session.call("system.advanced.config")["consolemenu"]
        except Exception:
            console_menu = True  # Show the menu when we cannot read the setting.
        if not console_menu:
            print_ui_urls(session)
            session.close()
            console.switch_to_login()

    kernel_messages = console.watch_kernel_messages()
    print_ui_urls(session)

    try:
        curses.wrapper(tui_main, session, args.menu, kernel_messages)
    except HardExit:
        pass
    finally:
        session.close()


def main_console() -> None:
    """
    Entry point for `cli_console`, which users can select as their login shell.

    It always starts in --menu mode and ignores its arguments, as midcli does. When a
    user runs `ssh host command`, sshd calls the shell with `-c command`.
    """
    main(["--menu"])


if __name__ == "__main__":
    main()
