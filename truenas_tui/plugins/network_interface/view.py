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
  interface.bridge_members_choices <name>  → dict of valid bridge member names
  interface.lag_ports_choices <name>       → dict of valid LAG port names
  interface.vlan_parent_interface_choices  → dict of valid VLAN parent names
  failover.licensed                        → bool (HA system)
"""

import curses
from typing import Any

from truenas_tui.localization import TRANSLATE
from truenas_tui.plugins.base import BasePlugin
from truenas_tui.plugins.network_interface.fields import (
    IFACE_TYPES,
    build_edit_fields,
    collect_payload,
    iface_summary,
)
from truenas_tui.session import Session
from truenas_tui.tui import HardExit, colors, format_error, set_cursor
from truenas_tui.tui.colors import pair
from truenas_tui.tui.dialogs import confirm_dialog, message_dialog
from truenas_tui.tui.forms import ChoiceField, Form, FormField

__all__ = ("NetworkInterfacePlugin",)


class NetworkInterfacePlugin(BasePlugin):
    REQUIRED_WRITE_ROLES = frozenset({"NETWORK_INTERFACE_WRITE"})
    LABEL = "Configure network interfaces"
    DESCRIPTION = (
        "View and edit network interface configuration.\n"
        "\n"
        "  • Enable/disable DHCP and IPv6 auto-configuration\n"
        "  • Add or remove static IP aliases\n"
        "  • Set MTU, VLAN tag, bridge members, LAG ports, and more\n"
        "  • Apply changes (with automatic rollback safety)\n"
        "  • Persist changes once the network is confirmed working\n"
        "\n"
        "Press Enter to select an interface to edit.\n"
        "Press [n] to create a new interface, [d] to delete.\n"
        "After editing, use [a] to Apply and [p] to Persist."
    )

    def run(self, stdscr: curses.window, session: Session) -> None:
        selected = 0
        ifaces = None  # None → reload the list and status before drawing
        status = ""
        stdscr.keypad(True)
        set_cursor(0)

        while True:
            if ifaces is None:
                try:
                    ifaces = session.call("interface.query")
                except Exception as e:
                    message_dialog(stdscr, TRANSLATE("Error"), format_error(e))
                    return
                status = self.get_status(session)
                selected = min(selected, max(0, len(ifaces) - 1))

            self.draw_list(stdscr, ifaces, selected, status)
            key = stdscr.getch()

            if key == 4:
                raise HardExit()
            elif key in (27, ord("q")):
                return
            elif key == curses.KEY_UP:
                selected = max(0, selected - 1)
            elif key == curses.KEY_DOWN:
                selected = min(max(0, len(ifaces) - 1), selected + 1)
            elif key in (ord("\n"), ord("\r"), curses.KEY_ENTER) and ifaces:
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

    def get_status(self, session: Session) -> str:
        try:
            waiting = session.call("interface.checkin_waiting")
            if waiting is not None:
                return TRANSLATE(
                    "Changes applied. Press [p] to persist or they roll back in {n}s."
                ).format(n=int(waiting))
            if session.call("interface.has_pending_changes"):
                return TRANSLATE("Pending changes. Press [a] to apply.")
        except Exception:
            pass
        return ""

    def draw_list(
        self,
        stdscr: curses.window,
        ifaces: list[dict[str, Any]],
        selected: int,
        status: str,
    ) -> None:
        stdscr.erase()
        sh, sw = stdscr.getmaxyx()

        title = TRANSLATE("Network Interfaces")
        stdscr.addstr(
            0, 0, f" {title} ".center(sw), pair(colors.HEADER) | curses.A_BOLD
        )

        if status:
            try:
                stdscr.addstr(
                    1, 2, status[: sw - 3], pair(colors.WARNING) | curses.A_BOLD
                )
            except curses.error:
                pass

        list_top = 2 if status else 1
        for i, iface in enumerate(ifaces):
            row = list_top + i + 1
            if row >= sh - 2:
                break
            summary = iface_summary(iface)[: sw - 3]
            attr = (
                pair(colors.MENU_SELECTED) | curses.A_BOLD
                if i == selected
                else curses.A_NORMAL
            )
            try:
                stdscr.addstr(row, 2, f"{summary:<{sw - 4}}", attr)
            except curses.error:
                pass

        hint = TRANSLATE(
            "[↑↓] Navigate  [Enter] Edit  [n] New  [d] Delete  [a] Apply  [p] Persist  [q] Back"
        )
        try:
            stdscr.addstr(sh - 1, 0, hint[:sw], pair(colors.HEADER))
        except curses.error:
            pass

        stdscr.refresh()

    def apply_changes(self, stdscr: curses.window, session: Session) -> None:
        try:
            session.call("interface.commit")
            message_dialog(
                stdscr,
                TRANSLATE("Applied"),
                TRANSLATE(
                    "Changes applied. Network will roll back in ~60 seconds\n"
                    "unless you press [p] to persist them."
                ),
            )
        except Exception as e:
            message_dialog(stdscr, TRANSLATE("Error"), format_error(e))

    def persist_changes(self, stdscr: curses.window, session: Session) -> None:
        try:
            session.call("interface.checkin")
            message_dialog(
                stdscr,
                TRANSLATE("Persisted"),
                TRANSLATE("Network changes persisted successfully."),
            )
        except Exception as e:
            message_dialog(stdscr, TRANSLATE("Error"), format_error(e))

    def delete_interface(
        self, stdscr: curses.window, session: Session, iface: dict[str, Any]
    ) -> None:
        iface_id = iface.get("id") or iface.get("name")
        iface_name = iface.get("name", iface_id)
        if not confirm_dialog(
            stdscr,
            TRANSLATE("Confirm Delete"),
            TRANSLATE("Delete interface {name}?").format(name=iface_name),
        ):
            return
        try:
            session.call("interface.delete", iface_id)
            message_dialog(
                stdscr,
                TRANSLATE("Deleted"),
                TRANSLATE(
                    "Interface {name} deleted.\nUse [a] from the list to apply changes."
                ).format(name=iface_name),
            )
        except Exception as e:
            message_dialog(stdscr, TRANSLATE("Error"), format_error(e))

    def edit_interface(
        self, stdscr: curses.window, session: Session, iface: dict[str, Any]
    ) -> None:
        iface_id = iface.get("id") or iface.get("name")
        iface_name = iface.get("name", iface_id)

        try:
            failover_licensed = session.call("failover.licensed")
        except Exception:
            failover_licensed = False

        fields = build_edit_fields(stdscr, session, iface, failover_licensed)
        if fields is None:
            # Error already shown inside build_edit_fields
            return

        form = Form(stdscr, f"{TRANSLATE('Interface')}: {iface_name}", fields)
        result = form.run()
        if result is None:
            return

        payload = collect_payload(result, iface, failover_licensed)
        if isinstance(payload, str):
            message_dialog(stdscr, TRANSLATE("Error"), payload)
            return

        try:
            session.call("interface.update", iface_id, payload)
            message_dialog(
                stdscr,
                TRANSLATE("Saved"),
                TRANSLATE(
                    "Interface {name} updated.\nUse [a] from the list to apply changes."
                ).format(name=iface_name),
            )
        except Exception as e:
            message_dialog(stdscr, TRANSLATE("Error"), format_error(e))

    def create_interface(self, stdscr: curses.window, session: Session) -> None:
        # Step 1 – pick type, name, description
        step1_fields = [
            ChoiceField(
                key="type",
                label=TRANSLATE("Interface Type"),
                choices=IFACE_TYPES,
                value=0,
            ),
            FormField(key="name", label=TRANSLATE("Name"), value=""),
            FormField(key="description", label=TRANSLATE("Description"), value=""),
        ]
        form1 = Form(stdscr, TRANSLATE("New Interface – Step 1"), step1_fields)
        r1 = form1.run()
        if r1 is None:
            return

        iface_type = r1["type"]
        iface_name = r1["name"].strip()
        description = r1["description"].strip()

        if not iface_name:
            message_dialog(
                stdscr, TRANSLATE("Error"), TRANSLATE("Interface name is required.")
            )
            return

        # Build a stub iface dict so build_edit_fields can re-use the same logic
        stub_iface: dict[str, Any] = {
            "name": iface_name,
            "type": iface_type,
            "description": description,
            "ipv4_dhcp": False,
            "ipv6_auto": False,
            "aliases": [],
            "failover_critical": False,
            "failover_group": 1,
            "failover_aliases": [],
            "failover_virtual_aliases": [],
            "bridge_members": [],
            "lag_protocol": "LACP",
            "lag_ports": [],
            "xmit_hash_policy": "LAYER2+3",
            "lacpdu_rate": "SLOW",
            "vlan_parent_interface": "",
            "vlan_tag": 1,
            "vlan_pcp": 0,
            "mtu": 0,
        }

        try:
            failover_licensed = session.call("failover.licensed")
        except Exception:
            failover_licensed = False

        fields = build_edit_fields(
            stdscr, session, stub_iface, failover_licensed, name_readonly=False
        )
        if fields is None:
            return

        form2 = Form(stdscr, TRANSLATE("New Interface – Step 2"), fields)
        result = form2.run()
        if result is None:
            return

        payload = collect_payload(result, stub_iface, failover_licensed)
        if isinstance(payload, str):
            message_dialog(stdscr, TRANSLATE("Error"), payload)
            return

        # Add top-level create-only fields
        payload["type"] = iface_type
        payload["name"] = iface_name
        payload["description"] = description

        try:
            session.call("interface.create", payload)
            message_dialog(
                stdscr,
                TRANSLATE("Created"),
                TRANSLATE(
                    "Interface {name} created.\nUse [a] from the list to apply changes."
                ).format(name=iface_name),
            )
        except Exception as e:
            message_dialog(stdscr, TRANSLATE("Error"), format_error(e))
