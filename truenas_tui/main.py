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
import signal
import sys
import time

from truenas_api_client.exc import ClientException

from . import console
from .config import Config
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
from .tui import HardExit
from .tui.colors import init_colors
from .tui.main_view import MainView

# Menu contents and order.  In --menu mode an item's number is its position
# in LEGACY_MENU, which mirrors midcli --menu.  TuiSettingsPlugin is in
# neither menu; default mode reaches it with the 's' hotkey.
DEFAULT_MENU: list[type[BasePlugin]] = [
    NetworkPlugin,
    MyAccountPlugin,
    PowerControlPlugin,
]
LEGACY_MENU: list[type[BasePlugin]] = [
    NetworkInterfacePlugin,
    NetworkSettingsPlugin,
    StaticRoutesPlugin,
    PasswordPlugin,
    OnetimePasswordPlugin,
    ResetConfigPlugin,
    LinuxShellPlugin,
    RebootPlugin,
    ShutdownPlugin,
]


def menu_plugins(session: Session, menu_mode: bool) -> list[BasePlugin]:
    """
    Instantiate the menu for this mode, hiding LOCAL_ONLY items on remote sessions.

    When there is no local administrator, the legacy menu offers to set one up and
    hides the one-time password, as midcli does.
    """
    menu = LEGACY_MENU if menu_mode else DEFAULT_MENU
    if menu_mode and not _has_local_administrator(session):
        menu = [
            SetupAdministratorPlugin if cls is PasswordPlugin else cls
            for cls in menu
            if cls is not OnetimePasswordPlugin
        ]
    plugins: list[BasePlugin] = []
    for cls in menu:
        if not (cls.LOCAL_ONLY and session.config.server):
            plugins.append(cls())
    return plugins


def _has_local_administrator(session: Session) -> bool:
    try:
        return bool(session.call("user.has_local_administrator_set_up"))
    except Exception:
        return True  # PasswordPlugin also assumes an administrator when the call fails.


def _print_ui_urls(session: Session) -> None:
    """
    Print web UI URLs to stdout BEFORE entering curses.

    This output is required by ixnode/expect.py's _find_ip_addresses()
    which scans the console byte stream for "The web user interface is at:"
    followed by http/https URLs to extract the server IP.  Without this
    plain-text banner the expect script cannot detect the server address.

    Tries system.general.get_ui_urls first; falls back to constructing
    https:// URLs from active INET interface addresses if that call is
    denied or unavailable.
    """
    urls: list[str] = []
    if session.config.server:
        # Remote connection: system.general.get_ui_urls is a private method
        # unavailable on the public WebSocket API.  Construct from config.
        urls = [f"https://{session.config.server}"]
    else:
        # Local AF_UNIX: private API is allowed, try get_ui_urls first.
        try:
            urls = session.call("system.general.get_ui_urls") or []
        except Exception:
            pass
        if not urls:
            # Fallback: derive URLs from active interface IP addresses.
            try:
                ifaces = session.call("interface.query")
                for iface in ifaces:
                    for alias in (iface.get("state") or {}).get("aliases", []):
                        if alias.get("type") == "INET":
                            urls.append(f"https://{alias['address']}")
            except Exception:
                pass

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


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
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


def _tui_main(
    stdscr: curses.window,
    session: Session,
    menu_mode: bool = False,
    kernel_messages: console.KernelMessages | None = None,
) -> None:
    """Called by curses.wrapper after the terminal is initialised."""
    init_colors(session.tui_prefs.theme)
    plugins = menu_plugins(session, menu_mode)
    MainView(stdscr, session, plugins, menu_mode, kernel_messages).run()


def _connect(session: Session) -> None:
    """Connect. While middleware starts, try again 5 times, 2 seconds apart, as midcli does."""
    for _ in range(5):
        try:
            session.connect()
            return
        except TimeoutError:
            pass
        except ClientException as e:
            if e.error != "Failed connection handshake":
                raise
        time.sleep(2)
    session.connect()


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    # Middleware sends SIGUSR1 to /usr/bin/cli. The default action stops the process.
    signal.signal(signal.SIGUSR1, lambda signum, frame: None)
    main_console = console.is_main_console()
    config = Config(args.config)
    session = Session(config)

    try:
        _connect(session)
    except Exception as e:
        if main_console:
            # When middleware does not work, this shell is the only way in from the
            # console. When the shell exits, getty starts us again.
            print(f"Failed to connect to TrueNAS: {e}. Press Enter to open shell.")
            with contextlib.suppress(EOFError):
                input()
            console.spawn_shell()
            return
        if not isinstance(e, FileNotFoundError):
            print(f"Failed to connect to TrueNAS: {e}", file=sys.stderr)
        elif config.server is None:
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
            print(
                f"Failed to connect to {config.server}: connection refused.",
                file=sys.stderr,
            )
        sys.exit(1)

    if main_console:
        try:
            console_menu = session.call("system.advanced.config")["consolemenu"]
        except Exception:
            console_menu = True  # Show the menu when we cannot read the setting.
        if not console_menu:
            _print_ui_urls(session)
            session.close()
            console.switch_to_login()

    kernel_messages = console.watch_kernel_messages()
    _print_ui_urls(session)

    try:
        curses.wrapper(_tui_main, session, args.menu, kernel_messages)
    except HardExit:
        pass  # Ctrl+D hard exit – clean termination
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
