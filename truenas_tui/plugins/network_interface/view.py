"""
Network Interface plugin.

Shows a list of network interfaces with their current IP addresses.
Selecting one opens a form to edit settings (DHCP, aliases, MTU, type-specific
fields).  Supports creating and deleting interfaces.  After editing, the user
can Apply (interface.commit) and then Persist (interface.checkin) or let the
changes roll back automatically.

API:
  interface.query                          → list interfaces
  interface.create <data>                  → create a new interface
  interface.update <id> <data>             → update an interface
  interface.delete <id>                    → delete an interface
  interface.commit                         → apply pending changes (starts rollback timer)
  interface.checkin                        → persist applied changes permanently
  interface.checkin_waiting                → seconds left before rollback (or None)
  interface.has_pending_changes            → bool
  interface.network_config_to_be_removed   → the fields a commit takes away
  network.configuration.config             → the live values of those fields
  interface.bridge_members_choices <name>  → dict of valid bridge member names
  interface.lag_ports_choices <name>       → dict of valid LAG port names
  interface.vlan_parent_interface_choices  → dict of valid VLAN parent names
  failover.licensed                        → bool (HA system)
"""

import curses
import math
import time
from typing import Any

from truenas_tui.plugins.base import BasePlugin
from truenas_tui.plugins.network_interface.fields import (
    IFACE_TYPES,
    build_edit_fields,
    collect_payload,
    iface_summary,
    is_failover_licensed,
)
from truenas_tui.session import Session
from truenas_tui.tui import (
    ENTER_KEYS,
    clip,
    colors,
    list_key,
    put,
    read_key,
    scroll_top,
    set_cursor,
)
from truenas_tui.tui.colors import pair
from truenas_tui.tui.dialogs import confirm_dialog, error_dialog, message_dialog
from truenas_tui.tui.forms import ChoiceField, Form, FormField, run_until_saved

__all__ = ("NetworkInterfacePlugin",)


class NetworkInterfacePlugin(BasePlugin):
    REQUIRED_WRITE_ROLES = frozenset({"NETWORK_INTERFACE_WRITE"})
    LABEL = "Configure network interfaces"
    DESCRIPTION = (
        "View and edit network interface configuration.\n"
        "\n"
        "  - Enable/disable DHCP and IPv6 auto-configuration\n"
        "  - Add or remove static IP aliases\n"
        "  - Set MTU, VLAN tag, bridge members, LAG ports, and more\n"
        "  - Apply changes (with automatic rollback safety)\n"
        "  - Persist changes once the network is confirmed working\n"
        "\n"
        "Press Enter to select an interface to edit.\n"
        "Press [n] to create a new interface, [d] to delete.\n"
        "After editing, use [a] to Apply and [p] to Persist."
    )

    def run(self, stdscr: curses.window, session: Session) -> None:
        selected = 0
        top = 0  # The first interface on the screen
        ifaces = None  # None → reload the list and status before drawing
        deadline: float | None = None  # When the applied changes roll back.
        pending = False
        stdscr.keypad(True)
        set_cursor(0)

        while True:
            if ifaces is None:
                try:
                    ifaces = session.call("interface.query")
                except Exception as e:
                    error_dialog(stdscr, e)
                    return
                waiting, pending = self.get_status(session)
                # At least 1 second, so that a rollback that is about to start does
                # not make us load again and again.
                deadline = (
                    None if waiting is None else time.monotonic() + max(waiting, 1)
                )
                selected = min(selected, max(0, len(ifaces) - 1))
            if deadline is not None and time.monotonic() >= deadline:
                ifaces = None  # Load the interfaces as the rollback left them.
                continue

            status = self.status_text(deadline, pending)
            top = self.draw_list(stdscr, ifaces, selected, top, status)
            # Wake up each second to draw the countdown again.
            delay = 1000 if deadline is not None else -1
            stdscr.timeout(delay)
            key = read_key(stdscr, delay)
            stdscr.timeout(-1)

            selected = list_key(key, selected, len(ifaces))
            if key in (27, ord("q")):
                return
            elif key in ENTER_KEYS and ifaces:
                self.edit_interface(stdscr, session, ifaces[selected])
                ifaces = None
            elif key == ord("n"):
                self.create_interface(stdscr, session)
                ifaces = None
            elif key == ord("d") and ifaces:
                self.delete_interface(stdscr, session, ifaces[selected])
                ifaces = None
            elif key == ord("a"):
                self.apply_changes(stdscr, session)
                ifaces = None
            elif key == ord("p"):
                self.persist_changes(stdscr, session)
                ifaces = None

    def get_status(self, session: Session) -> tuple[float | None, bool]:
        """Seconds before the applied changes roll back or None, and if changes wait to be applied."""
        try:
            waiting = session.call("interface.checkin_waiting")
            if waiting is not None:
                return waiting, False
            return None, bool(session.call("interface.has_pending_changes"))
        except Exception:
            return None, False

    def status_text(self, deadline: float | None, pending: bool) -> str:
        if deadline is not None:
            left = math.ceil(deadline - time.monotonic())
            return (
                f"Changes applied. Press [p] to persist or they roll back in {left}s."
            )
        if pending:
            return "Pending changes. Press [a] to apply."
        return ""

    def draw_list(
        self,
        stdscr: curses.window,
        ifaces: list[dict[str, Any]],
        selected: int,
        top: int,
        status: str,
    ) -> int:
        """Draw the list, and return the first interface on the screen."""
        stdscr.erase()
        sh, sw = stdscr.getmaxyx()

        title = "Network Interfaces"
        put(stdscr, 0, 0, f" {title} ".center(sw), pair(colors.HEADER))

        if status:
            put(stdscr, 1, 2, status[: sw - 3], pair(colors.WARNING) | curses.A_BOLD)

        first_row = 3 if status else 2
        rows = max(1, sh - 2 - first_row)
        top = scroll_top(top, selected, rows, len(ifaces))
        width = max(0, sw - 4)
        for i, iface in enumerate(ifaces[top : top + rows]):
            summary = clip(iface_summary(iface), width)
            attr = (
                pair(colors.MENU_SELECTED) if top + i == selected else curses.A_NORMAL
            )
            put(stdscr, first_row + i, 2, f"{summary:<{width}}", attr)

        hint = (
            "Up/Down Navigate  Enter Edit  n New  d Delete  a Apply  p Persist  q Back"
        )
        put(stdscr, sh - 1, 0, hint[:sw], pair(colors.HEADER))

        stdscr.refresh()
        return top

    def confirm_loss(self, stdscr: curses.window, session: Session) -> bool:
        """
        Ask about the settings that applying the changes takes away.

        A system that still runs DHCP holds a default route and nameservers that
        the database does not, and interface.commit removes them. The web UI asks
        this question with the same call, and the check is advisory, so a failure
        to make it does not stop the commit.
        """
        try:
            if not session.call("interface.has_pending_changes"):
                return True
            fields = session.call("interface.network_config_to_be_removed")
        except Exception:
            return True
        if not fields:
            return True
        try:
            state = session.call("network.configuration.config").get("state", {})
        except Exception:
            state = {}
        lines = ["Applying the changes takes these away:", ""]
        for field in fields:
            lines.append(f"  {field}  {state.get(field) or ''}")
        lines += ["", "Set them again in Network settings afterwards."]
        return confirm_dialog(
            stdscr,
            "Settings will be removed",
            "\n".join(lines),
            yes_label="Apply",
            no_label="Cancel",
        )

    def apply_changes(self, stdscr: curses.window, session: Session) -> None:
        if not self.confirm_loss(stdscr, session):
            return
        try:
            session.call("interface.commit")
            message_dialog(
                stdscr,
                "Applied",
                "Changes applied. Network will roll back in ~60 seconds\n"
                "unless you press [p] to persist them.",
            )
        except Exception as e:
            error_dialog(stdscr, e)

    def persist_changes(self, stdscr: curses.window, session: Session) -> None:
        try:
            # interface.checkin also forgets the changes that are not applied. They
            # then take effect at the next boot, with no rollback.
            if session.call("interface.checkin_waiting") is None:
                message_dialog(
                    stdscr,
                    "Nothing to Persist",
                    "No applied changes wait to be persisted.\n"
                    "Press [a] to apply pending changes first.\n"
                    "Applied changes that are not persisted in time roll back.",
                )
                return
            session.call("interface.checkin")
            message_dialog(
                stdscr,
                "Persisted",
                "Network changes persisted successfully.",
            )
        except Exception as e:
            error_dialog(stdscr, e)

    def delete_interface(
        self, stdscr: curses.window, session: Session, iface: dict[str, Any]
    ) -> None:
        iface_id = iface.get("id") or iface.get("name")
        iface_name = iface.get("name", iface_id)
        if not confirm_dialog(
            stdscr,
            "Confirm Delete",
            "Delete interface {name}?".format(name=iface_name),
        ):
            return
        try:
            session.call("interface.delete", iface_id)
            message_dialog(
                stdscr,
                "Deleted",
                "Interface {name} deleted.\nUse [a] from the list to apply changes.".format(
                    name=iface_name
                ),
            )
        except Exception as e:
            error_dialog(stdscr, e)

    def edit_interface(
        self, stdscr: curses.window, session: Session, iface: dict[str, Any]
    ) -> None:
        iface_id = iface.get("id") or iface.get("name")
        iface_name = iface.get("name", iface_id)
        failover_licensed = is_failover_licensed(session)
        fields = build_edit_fields(stdscr, session, iface, failover_licensed)
        if fields is None:
            # Error already shown inside build_edit_fields
            return

        form = Form(stdscr, f"Interface: {iface_name}", fields)

        def save(result: dict[str, Any]) -> None:
            payload = collect_payload(result, iface, failover_licensed)
            session.call("interface.update", iface_id, payload)

        if run_until_saved(form, save):
            message_dialog(
                stdscr,
                "Saved",
                "Interface {name} updated.\nUse [a] from the list to apply changes.".format(
                    name=iface_name
                ),
            )

    def create_interface(self, stdscr: curses.window, session: Session) -> None:
        # The first form asks for the type, the name and the description.
        step1_fields = [
            ChoiceField(
                key="type",
                label="Interface Type",
                choices=IFACE_TYPES,
                value=0,
            ),
            FormField(key="name", label="Name", value=""),
            FormField(key="description", label="Description", value=""),
        ]
        form1 = Form(stdscr, "New Interface - Step 1", step1_fields)
        r1 = form1.run()
        if r1 is None:
            return

        iface_type = r1["type"]
        iface_name = r1["name"].strip()
        description = r1["description"].strip()

        if not iface_name:
            message_dialog(stdscr, "Error", "Interface name is required.")
            return

        # build_edit_fields gives the defaults for the other settings.
        new_iface = {"name": iface_name, "type": iface_type, "description": description}
        failover_licensed = is_failover_licensed(session)
        fields = build_edit_fields(stdscr, session, new_iface, failover_licensed)
        if fields is None:
            return

        created = {"name": iface_name}

        def save(result: dict[str, Any]) -> None:
            name = result["name"].strip()
            if not name:
                raise ValueError("Interface name is required.")
            payload = collect_payload(result, new_iface, failover_licensed)
            payload["type"] = iface_type
            payload["name"] = name
            session.call("interface.create", payload)
            created["name"] = name

        if run_until_saved(Form(stdscr, "New Interface - Step 2", fields), save):
            message_dialog(
                stdscr,
                "Created",
                "Interface {name} created.\nUse [a] from the list to apply changes.".format(
                    name=created["name"]
                ),
            )
