"""
Reboot plugin.

Asks for a reboot reason only on TrueNAS hardware, as the web UI does, then
confirms and calls system.reboot. ShutdownPlugin reuses the same flow with its
own strings and method.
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

__all__ = ("RebootPlugin", "is_truenas_hardware")


def is_truenas_hardware(session: Session) -> bool:
    try:
        facts = session.call("truenas.entitlements.facts")
        return bool(facts["hardware_type"] == "TRUENAS")
    except Exception:
        return False


class RebootPlugin(BasePlugin):
    REQUIRED_WRITE_ROLES = frozenset({"FULL_ADMIN"})
    LABEL = "Reboot"
    DESCRIPTION = (
        "Reboot the TrueNAS system.\n"
        "\n"
        "On TrueNAS hardware, you must enter a reason for the\n"
        "reboot before the system restarts.\n"
        "\n"
        "All active sessions and shares will be interrupted."
    )
    _METHOD = "system.reboot"
    # The reason prompt, the confirm title and question, and the done title and body.
    TEXTS = (
        "Please enter the reason for the system reboot\n(leave blank to cancel):",
        "Confirm Reboot",
        "Reboot the system?",
        "Rebooting",
        "Reboot initiated. The system is shutting down.",
    )

    def run(self, stdscr: curses.window, session: Session) -> None:
        prompt, confirm_title, question, done_title, done_body = self.TEXTS
        label = self.LABEL

        # The API needs a reason that is not empty, and the web UI sends this one.
        reason = "Unspecified"
        if is_truenas_hardware(session):
            entered = input_dialog(stdscr, label, prompt)
            if entered is None or entered.strip() == "":
                return
            reason = entered.strip()
            question += f"\n\nReason: {reason}"

        if not confirm_dialog(
            stdscr,
            confirm_title,
            question,
            yes_label=label,
            no_label="Cancel",
        ):
            return

        try:
            session.call(self._METHOD, reason)
            message_dialog(stdscr, done_title, done_body)
        except Exception as e:
            error_dialog(stdscr, e)
