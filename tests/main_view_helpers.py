"""
Helpers for the tests of truenas_tui/tui/main_view.py.
"""

from unittest.mock import MagicMock, patch

from truenas_tui.tui.main_view import MainView

__all__ = ("make_plugin", "make_session", "make_view", "run_with_patches")


def make_session(
    username="admin",
    hostname="testnas",
    version="25.10.0",
    role_label="FULL_ADMIN",
    server="192.168.1.108",
):
    session = MagicMock()
    session.username = username
    session.hostname = hostname
    session.version = version
    session.role_label = role_label
    session.config.server = server
    sysinfo = {
        "version": version,
        "hostname": hostname,
        "loadavg": [0.1, 0.2, 0.3],
        "physmem": 1073741824,
        "ecc_memory": False,
        "model": "Test CPU",
        "cores": 4,
        "physical_cores": 2,
        "uptime": "1 day",
        "timezone": "UTC",
        "system_product": None,
        "system_serial": None,
        "system_manufacturer": None,
    }
    session.system_info = sysinfo
    # Ensure call() always returns a proper dict so system_info stays valid
    # after reassignment inside the tick/refresh handlers.
    session.call.return_value = sysinfo
    session.roles = {"FULL_ADMIN"}
    return session


def make_plugin(label="Test Plugin", description="A test plugin", can_write=True):
    plugin = MagicMock()
    plugin.get_label.return_value = label
    plugin.get_description.return_value = description
    plugin.can_write.return_value = can_write
    return plugin


def make_view(stdscr, session, plugins, *, patches=True, menu_mode=False):
    """Create a MainView with signal.signal patched."""
    with patch("signal.signal"):
        view = MainView(stdscr, session, plugins, menu_mode=menu_mode)
    return view


def run_with_patches(view, stdscr, extra_patches=None):
    """Run the MainView loop with standard curses patches applied."""
    patchlist = [
        patch("curses.curs_set"),
        patch("curses.color_pair", return_value=0),
        patch("curses.doupdate"),
        patch("curses.endwin"),
        patch("curses.flushinp"),
        patch("truenas_tui.tui.main_view.pair", return_value=0),
    ]
    if extra_patches:
        patchlist.extend(extra_patches)

    for p in patchlist:
        p.__enter__()
    try:
        view.run()
    finally:
        for i, p in enumerate(patchlist):
            p.__exit__(None, None, None)
