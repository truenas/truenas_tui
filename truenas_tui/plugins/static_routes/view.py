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
from typing import Any

from truenas_tui.localization import TRANSLATE
from truenas_tui.plugins.base import BasePlugin
from truenas_tui.session import Session
from truenas_tui.tui import HardExit, colors, format_error, set_cursor
from truenas_tui.tui.colors import pair
from truenas_tui.tui.dialogs import confirm_dialog, message_dialog
from truenas_tui.tui.forms import Form, FormField

__all__ = ("StaticRoutesPlugin",)


class StaticRoutesPlugin(BasePlugin):
    REQUIRED_WRITE_ROLES = frozenset({"NETWORK_INTERFACE_WRITE"})
    LABEL = "Configure static routes"
    DESCRIPTION = (
        "Manage static network routes.\n"
        "\n"
        "  • View existing static routes\n"
        "  • Add new routes (destination, gateway, description)\n"
        "  • Edit or delete existing routes\n"
        "\n"
        "Keys: Enter = Edit,  a = Add,  d = Delete,  q = Back"
    )

    def run(self, stdscr: curses.window, session: Session) -> None:
        selected = 0
        routes = None  # None → load the routes, at the start and after a change
        stdscr.keypad(True)
        set_cursor(0)

        while True:
            if routes is None:
                try:
                    routes = session.call("staticroute.query")
                except Exception as e:
                    message_dialog(stdscr, TRANSLATE("Error"), format_error(e))
                    return

            self.draw_list(stdscr, routes, selected)
            key = stdscr.getch()

            if key == 4:
                raise HardExit()
            elif key in (27, ord("q")):
                return
            elif key == curses.KEY_UP:
                selected = max(0, selected - 1)
            elif key == curses.KEY_DOWN:
                selected = min(max(len(routes) - 1, 0), selected + 1)
            elif key in (ord("\n"), ord("\r"), curses.KEY_ENTER) and routes:
                self.edit_route(stdscr, session, routes[selected])
                routes = None
            elif key == ord("a"):
                self.add_route(stdscr, session)
                routes = None
            elif key == ord("d") and routes:
                self.delete_route(stdscr, session, routes[selected])
                selected = max(0, selected - 1)
                routes = None

    def draw_list(
        self, stdscr: curses.window, routes: list[dict[str, Any]], selected: int
    ) -> None:
        stdscr.erase()
        sh, sw = stdscr.getmaxyx()
        title = TRANSLATE("Static Routes")
        stdscr.addstr(
            0, 0, f" {title} ".center(sw), pair(colors.HEADER) | curses.A_BOLD
        )

        if not routes:
            try:
                stdscr.addstr(2, 4, TRANSLATE("No static routes configured."))
            except curses.error:
                pass
        else:
            # Header row
            hdr = f"  {'Destination':<22}  {'Gateway':<20}  Description"
            try:
                stdscr.addstr(1, 0, hdr[:sw], curses.A_BOLD)
            except curses.error:
                pass
            for i, route in enumerate(routes):
                row = 2 + i
                if row >= sh - 2:
                    break
                dest = (route.get("destination") or "")[:22]
                gw = (route.get("gateway") or "")[:20]
                desc = route.get("description") or ""
                line = f"  {dest:<22}  {gw:<20}  {desc}"
                attr = (
                    pair(colors.MENU_SELECTED) | curses.A_BOLD
                    if i == selected
                    else curses.A_NORMAL
                )
                try:
                    stdscr.addstr(row, 0, line[: sw - 1].ljust(sw - 1), attr)
                except curses.error:
                    pass

        hint = TRANSLATE("[↑↓] Navigate  [Enter] Edit  [a] Add  [d] Delete  [q] Back")
        try:
            stdscr.addstr(sh - 1, 0, hint[:sw], pair(colors.HEADER))
        except curses.error:
            pass
        stdscr.refresh()

    def route_form(
        self, stdscr: curses.window, title: str, route: dict[str, Any]
    ) -> dict[str, Any] | None:
        fields = [
            FormField(
                key="destination",
                label=TRANSLATE("Destination (CIDR)"),
                value=route.get("destination", ""),
            ),
            FormField(
                key="gateway",
                label=TRANSLATE("Gateway"),
                value=route.get("gateway", ""),
            ),
            FormField(
                key="description",
                label=TRANSLATE("Description"),
                value=route.get("description", ""),
            ),
        ]
        return Form(stdscr, title, fields).run()

    def add_route(self, stdscr: curses.window, session: Session) -> None:
        result = self.route_form(stdscr, TRANSLATE("Add Static Route"), {})
        if result is None:
            return
        try:
            session.call("staticroute.create", result)
        except Exception as e:
            message_dialog(stdscr, TRANSLATE("Error"), format_error(e))

    def edit_route(
        self, stdscr: curses.window, session: Session, route: dict[str, Any]
    ) -> None:
        result = self.route_form(stdscr, TRANSLATE("Edit Static Route"), route)
        if result is None:
            return
        try:
            session.call("staticroute.update", route["id"], result)
        except Exception as e:
            message_dialog(stdscr, TRANSLATE("Error"), format_error(e))

    def delete_route(
        self, stdscr: curses.window, session: Session, route: dict[str, Any]
    ) -> None:
        dest = route.get("destination", "?")
        if confirm_dialog(
            stdscr,
            TRANSLATE("Delete Route"),
            TRANSLATE("Delete static route {dest}?").format(dest=dest),
        ):
            try:
                session.call("staticroute.delete", route["id"])
            except Exception as e:
                message_dialog(stdscr, TRANSLATE("Error"), format_error(e))
