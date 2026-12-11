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
from truenas_tui.tui.forms import Form, FormField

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
        "  • Hostname and domain\n"
        "  • Default IPv4 and IPv6 gateways\n"
        "  • DNS nameservers (up to three)\n"
        "\n"
        "Changes take effect immediately after saving."
    )

    def run(self, stdscr: curses.window, session: Session) -> None:
        try:
            cfg = session.call("network.configuration.config")
        except Exception as e:
            error_dialog(stdscr, e)
            return

        fields = []
        for key, label in FIELDS:
            fields.append(FormField(key=key, label=label, value=cfg.get(key, "")))

        form = Form(stdscr, "Network Configuration", fields)
        result = form.run()

        if result is None:
            return

        try:
            session.call("network.configuration.update", result)
            message_dialog(
                stdscr,
                "Success",
                "Network settings updated successfully.",
            )
        except Exception as e:
            error_dialog(stdscr, e)
