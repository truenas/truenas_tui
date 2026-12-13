"""
Network Settings plugin.

Edits global network configuration:
  hostname, domain, IPv4/IPv6 gateways, nameservers 1-3.

API:
  network.configuration.config   → current settings (no args)
  network.configuration.update   → save changes
"""

import curses
from typing import Any

from truenas_tui.plugins.base import BasePlugin
from truenas_tui.session import Session
from truenas_tui.tui.dialogs import confirm_dialog, error_dialog, message_dialog
from truenas_tui.tui.forms import Form, FormField

__all__ = ("FIELDS", "NetworkSettingsPlugin", "removed_gateways")


def removed_gateways(cfg: dict[str, Any], result: dict[str, Any]) -> list[str]:
    """Name each gateway that the form empties, with the address it has now."""
    gone = []
    for key, label in (("ipv4gateway", "IPv4"), ("ipv6gateway", "IPv6")):
        if cfg.get(key) and key in result and not str(result[key]).strip():
            gone.append(f"The {label} gateway is {cfg[key]}.")
    return gone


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
        while True:
            result = form.run()
            if result is None:
                return
            # Middleware removes the default route as soon as the gateway is
            # empty, and this plugin has no rollback to undo it with.
            gone = removed_gateways(cfg, result)
            if gone and not confirm_dialog(
                stdscr,
                "Remove the default route",
                "\n".join(gone) + "\n\n"
                "Removing it takes the default route away now,\n"
                "and nothing puts it back.",
                yes_label="Remove",
                no_label="Keep",
            ):
                continue
            try:
                session.call("network.configuration.update", result)
            except Exception as e:
                error_dialog(stdscr, e)
                continue
            message_dialog(
                stdscr,
                "Success",
                "Network settings updated successfully.",
            )
            return
