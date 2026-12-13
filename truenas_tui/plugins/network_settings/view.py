"""
Network Settings plugin.

Edits global network configuration:
  hostname, domain, IPv4/IPv6 gateways, nameservers 1-3.

API:
  network.configuration.config   → current settings (no args)
  network.configuration.update   → save changes
"""

import curses

from truenas_tui.plugins.base import BasePlugin
from truenas_tui.session import Session
from truenas_tui.tui.dialogs import error_dialog, message_dialog
from truenas_tui.tui.forms import Form, FormField, run_until_saved

__all__ = ("FIELDS", "NetworkSettingsPlugin")


FIELDS = (
    ("hostname", "Hostname"),
    ("domain", "Domain"),
    ("ipv4gateway", "IPv4 Gateway"),
    ("ipv6gateway", "IPv6 Gateway"),
    ("nameserver1", "Nameserver 1"),
    ("nameserver2", "Nameserver 2"),
    ("nameserver3", "Nameserver 3"),
)


class NetworkSettingsPlugin(BasePlugin):
    REQUIRED_WRITE_ROLES = frozenset({"NETWORK_GENERAL_WRITE"})
    LABEL = "Configure network settings"
    DESCRIPTION = (
        "Configure global network settings:\n"
        "\n"
        "  - Hostname and domain\n"
        "  - Default IPv4 and IPv6 gateways\n"
        "  - DNS nameservers (up to three)\n"
        "\n"
        "Changes take effect immediately after saving."
    )

    def run(self, stdscr: curses.window, session: Session) -> None:
        try:
            cfg = session.call("network.configuration.config")
        except Exception as e:
            error_dialog(stdscr, e)
            return

        # The database holds nothing for a gateway or a nameserver that DHCP set,
        # and middleware reports what is in use under "state", so an empty row
        # says nothing without it.
        state = cfg.get("state") or {}
        fields = []
        for key, label in FIELDS:
            value = cfg.get(key, "")
            live = state.get(key, "")
            fields.append(
                FormField(
                    key=key,
                    label=label,
                    value=value,
                    help_text=(
                        f"Now {live}, which DHCP set and the database does not hold"
                        if live and not value
                        else ""
                    ),
                )
            )

        form = Form(stdscr, "Network Configuration", fields)
        if run_until_saved(
            form, lambda result: session.call("network.configuration.update", result)
        ):
            message_dialog(
                stdscr,
                "Success",
                "Network settings updated successfully.",
            )
