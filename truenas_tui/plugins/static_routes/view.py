"""
Static Routes plugin.

Shows a list of static routes. Supports add, edit, and delete.

API:
  staticroute.query                          → list routes
  staticroute.create {destination, gateway, description}
  staticroute.update <id> {destination, gateway, description}
  staticroute.delete <id>
"""

import curses
import ipaddress
from typing import Any

from truenas_tui.plugins.base import BasePlugin
from truenas_tui.session import Session
from truenas_tui.tui import ENTER_KEYS, colors, list_key, put, scroll_top, set_cursor
from truenas_tui.tui.colors import pair
from truenas_tui.tui.dialogs import confirm_dialog, error_dialog
from truenas_tui.tui.forms import Form, FormField, run_until_saved

__all__ = (
    "StaticRoutesPlugin",
    "check_destination",
    "is_default_route",
    "short_address",
)


def is_default_route(destination: str) -> bool:
    """Say whether a destination covers every address."""
    try:
        return ipaddress.ip_network(destination, strict=False).prefixlen == 0
    except ValueError:
        return False


def check_destination(result: dict[str, Any]) -> None:
    """
    Refuse a destination that is the default route.

    Middleware stores such a route, and the kernel refuses to install it while
    there is a default route already, so the list shows a route that is not
    there. Deleting the row then deletes the real default route, because
    do_delete asks the kernel directly rather than syncing.
    """
    if is_default_route(result.get("destination", "")):
        raise ValueError(
            "A destination with a prefix length of 0 is the default route.\n"
            "Set the gateway in Network settings instead."
        )


def short_address(value: str) -> str:
    """
    Return the short form of an address or a network.

    Middleware stores both in the long form, which takes 39 characters for an
    IPv6 address and leaves no room for the prefix length in the list.
    """
    try:
        return ipaddress.ip_address(value).compressed
    except ValueError:
        pass
    try:
        return ipaddress.ip_network(value, strict=False).compressed
    except ValueError:
        return value


class StaticRoutesPlugin(BasePlugin):
    REQUIRED_WRITE_ROLES = frozenset({"NETWORK_INTERFACE_WRITE"})
    LABEL = "Configure static routes"
    DESCRIPTION = (
        "Manage static network routes.\n"
        "\n"
        "  - View existing static routes\n"
        "  - Add new routes (destination, gateway, description)\n"
        "  - Edit or delete existing routes\n"
        "\n"
        "Keys: Enter = Edit,  a = Add,  d = Delete,  q = Back"
    )

    def run(self, stdscr: curses.window, session: Session) -> None:
        selected = 0
        top = 0  # The first route on the screen
        routes = None  # None → load the routes, at the start and after a change
        stdscr.keypad(True)
        set_cursor(0)

        while True:
            if routes is None:
                try:
                    routes = session.call("staticroute.query")
                except Exception as e:
                    error_dialog(stdscr, e)
                    return
                # Another client can remove routes while this list is open.
                selected = min(selected, max(0, len(routes) - 1))

            top = self.draw_list(stdscr, routes, selected, top)
            key = stdscr.getch()

            selected = list_key(key, selected, len(routes))
            if key in (27, ord("q")):
                return
            elif key in ENTER_KEYS and routes:
                self.edit_route(stdscr, session, routes[selected])
                routes = None
            elif key == ord("a"):
                self.add_route(stdscr, session)
                routes = None
            elif key == ord("d") and routes:
                self.delete_route(stdscr, session, routes[selected])
                routes = None

    def draw_list(
        self,
        stdscr: curses.window,
        routes: list[dict[str, Any]],
        selected: int,
        top: int,
    ) -> int:
        """Draw the list, and return the first route on the screen."""
        stdscr.erase()
        sh, sw = stdscr.getmaxyx()
        title = "Static Routes"
        stdscr.addstr(0, 0, f" {title} ".center(sw), pair(colors.HEADER))

        if not routes:
            put(stdscr, 2, 4, "No static routes configured.")
        else:
            # The address and the prefix length are the identity of the row, and
            # a cut address reads as a different address rather than as a cut
            # one, so the two columns take the width they need and the
            # description takes what is left.
            dests = [short_address(r.get("destination") or "") for r in routes]
            gws = [short_address(r.get("gateway") or "") for r in routes]
            dest_w = max([22, *(len(d) for d in dests)])
            gw_w = max([20, *(len(g) for g in gws)])
            hdr = f"  {'Destination':<{dest_w}}  {'Gateway':<{gw_w}}  Description"
            put(stdscr, 1, 0, hdr[:sw], curses.A_BOLD)
            rows = max(1, sh - 4)
            top = scroll_top(top, selected, rows)
            for i, route in enumerate(routes[top : top + rows]):
                dest = dests[top + i]
                gw = gws[top + i]
                desc = route.get("description") or ""
                line = f"  {dest:<{dest_w}}  {gw:<{gw_w}}  {desc}"
                attr = (
                    pair(colors.MENU_SELECTED)
                    if top + i == selected
                    else curses.A_NORMAL
                )
                put(stdscr, 2 + i, 0, line[: sw - 1].ljust(sw - 1), attr)

        hint = "Up/Down Navigate  Enter Edit  a Add  d Delete  q Back"
        put(stdscr, sh - 1, 0, hint[:sw], pair(colors.HEADER))
        stdscr.refresh()
        return top

    def route_form(
        self, stdscr: curses.window, title: str, route: dict[str, Any]
    ) -> Form:
        fields = [
            FormField(
                key="destination",
                label="Destination (CIDR)",
                value=route.get("destination", ""),
            ),
            FormField(
                key="gateway",
                label="Gateway",
                value=route.get("gateway", ""),
            ),
            FormField(
                key="description",
                label="Description",
                value=route.get("description", ""),
            ),
        ]
        return Form(stdscr, title, fields)

    def add_route(self, stdscr: curses.window, session: Session) -> None:
        form = self.route_form(stdscr, "Add Static Route", {})

        def save(result: dict[str, Any]) -> None:
            check_destination(result)
            session.call("staticroute.create", result)

        run_until_saved(form, save)

    def edit_route(
        self, stdscr: curses.window, session: Session, route: dict[str, Any]
    ) -> None:
        form = self.route_form(stdscr, "Edit Static Route", route)

        def save(result: dict[str, Any]) -> None:
            check_destination(result)
            session.call("staticroute.update", route["id"], result)

        run_until_saved(form, save)

    def delete_route(
        self, stdscr: curses.window, session: Session, route: dict[str, Any]
    ) -> None:
        dest = route.get("destination", "?")
        message = "Delete static route {dest}?".format(dest=dest)
        if is_default_route(dest):
            # Middleware deletes this one from the kernel without a sync, so a
            # row that the kernel never installed still takes the real default
            # route away.
            message = (
                "Static route {dest} is the default route.\n"
                "Deleting it can take the default route of the system away.\n"
                "Set the gateway again in Network settings after you delete it.\n"
                "\n"
                "Delete static route {dest}?".format(dest=dest)
            )
        if confirm_dialog(stdscr, "Delete Route", message):
            try:
                session.call("staticroute.delete", route["id"])
            except Exception as e:
                error_dialog(stdscr, e)
