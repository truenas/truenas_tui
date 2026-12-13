"""
Reset Configuration plugin.

Resets TrueNAS configuration to factory defaults after double confirmation.

API:
  config.reset   → resets config, then reboots the system
"""

import curses

from truenas_tui.plugins.base import BasePlugin
from truenas_tui.session import Session
from truenas_tui.tui.dialogs import (
    confirm_dialog,
    error_dialog,
    input_dialog,
    message_dialog,
)

__all__ = ("ResetConfigPlugin",)


class ResetConfigPlugin(BasePlugin):
    REQUIRED_WRITE_ROLES = frozenset({"FULL_ADMIN"})
    LABEL = "Reset configuration to defaults"
    DESCRIPTION = (
        "Erase all TrueNAS configuration and reset to factory\n"
        "defaults.\n"
        "\n"
        "WARNING: This is irreversible. The network configuration,\n"
        "the shares, the users and every other setting go back to\n"
        "the defaults, and the system reboots.\n"
        "\n"
        "A storage pool keeps its data. The system forgets the\n"
        "pools it has imported, so you import them again after\n"
        "the reboot. The key of an encrypted pool is in the\n"
        "configuration, so export the keys before you reset.\n"
        "\n"
        "You will be prompted to confirm twice before proceeding."
    )

    def run(self, stdscr: curses.window, session: Session) -> None:
        if not confirm_dialog(
            stdscr,
            "Reset Configuration",
            "This will ERASE all configuration and reset to defaults.\n"
            "Are you absolutely sure?",
            yes_label="Yes, reset",
            no_label="Cancel",
        ):
            return

        typed = input_dialog(
            stdscr,
            "Confirm Reset",
            "Type RESET to confirm (case-sensitive):",
        )
        if typed != "RESET":
            message_dialog(
                stdscr,
                "Cancelled",
                "Configuration reset cancelled.",
            )
            return

        try:
            session.call("config.reset")
            message_dialog(
                stdscr,
                "Reset",
                "Configuration reset initiated.\n"
                "The system will reboot with default settings.",
            )
        except Exception as e:
            error_dialog(stdscr, e)
