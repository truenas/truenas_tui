"""
Shutdown plugin.

Same flow as RebootPlugin with the shutdown strings and system.shutdown.
"""

from truenas_tui.plugins.legacy_reboot.view import RebootPlugin

__all__ = ("ShutdownPlugin",)


class ShutdownPlugin(RebootPlugin):
    LABEL = "Shutdown"
    DESCRIPTION = (
        "Shut down the TrueNAS system.\n"
        "\n"
        "On TrueNAS hardware, you must enter a reason for the\n"
        "shutdown before the system powers off.\n"
        "\n"
        "All active sessions and shares will be interrupted."
    )
    _METHOD = "system.shutdown"
    TEXTS = (
        "Please enter the reason for the system shutdown\n(leave blank to cancel):",
        "Confirm Shutdown",
        "Shut down the system?",
        "Shutting Down",
        "Shutdown initiated. The system is powering off.",
    )
