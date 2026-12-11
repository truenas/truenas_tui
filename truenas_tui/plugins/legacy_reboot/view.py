"""
Reboot plugin.

Prompts for a reboot reason, confirms, then calls system.reboot.
ShutdownPlugin reuses the same flow with its own strings and method.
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

__all__ = ("RebootPlugin",)


class RebootPlugin(BasePlugin):
    REQUIRED_WRITE_ROLES = frozenset({"FULL_ADMIN"})
    LABEL = "Reboot"
    DESCRIPTION = (
        "Reboot the TrueNAS system.\n"
        "\n"
        "You will be prompted to enter a reason for the reboot\n"
        "before the system restarts.\n"
        "\n"
        "All active sessions and shares will be interrupted."
    )
    _METHOD = "system.reboot"
    # The reason prompt, the confirm title and body, and the done title and body.
    TEXTS = (
        "Please enter the reason for the system reboot\n(leave blank to cancel):",
        "Confirm Reboot",
        "Reboot the system?\n\nReason: {r}",
        "Rebooting",
        "Reboot initiated. The system is shutting down.",
    )

    def run(self, stdscr: curses.window, session: Session) -> None:
        prompt, confirm_title, confirm_body, done_title, done_body = self.TEXTS
        label = self.LABEL

        reason = input_dialog(stdscr, label, prompt)
        if reason is None or reason.strip() == "":
            return
        reason = reason.strip()

        if not confirm_dialog(
            stdscr,
            confirm_title,
            confirm_body.format(r=reason),
            yes_label=label,
            no_label="Cancel",
        ):
            return

        try:
            session.call(self._METHOD, {"reason": reason})
            message_dialog(stdscr, done_title, done_body)
        except Exception as e:
            error_dialog(stdscr, e)
