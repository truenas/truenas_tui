"""
Local Administrator Password plugin.

Behaviour matches midcli:
  - If user.has_local_administrator_set_up is True:
      • Show list of local administrators to choose from
      • Change selected user's password via user.update
      • Disable 2FA via auth.twofactor.update
  - Otherwise (fresh install / no admin):
      • Prompt to set up 'truenas_admin' or 'root'
      • Use user.setup_local_administrator
"""

import curses

from truenas_tui.plugins.base import BasePlugin
from truenas_tui.session import Session
from truenas_tui.tui.dialogs import (
    confirm_dialog,
    error_dialog,
    message_dialog,
    new_password_dialog,
    select_dialog,
)

__all__ = ("PasswordPlugin", "SetupAdministratorPlugin")


class PasswordPlugin(BasePlugin):
    REQUIRED_WRITE_ROLES = frozenset({"ACCOUNT_WRITE"})
    LABEL = "Change local administrator password"
    DESCRIPTION = (
        "Change the password for a local administrator account.\n"
        "\n"
        "If no local administrator has been configured yet, this\n"
        "option lets you set up an initial admin or root account.\n"
        "\n"
        "Note: changing a password disables two-factor\n"
        "authentication for all users."
    )

    def run(self, stdscr: curses.window, session: Session) -> None:
        try:
            has_admin = session.call("user.has_local_administrator_set_up")
        except Exception:
            has_admin = True
        if has_admin:
            self.change_password(stdscr, session)
        else:
            self.setup_administrator(stdscr, session)

    def change_password(self, stdscr: curses.window, session: Session) -> None:
        try:
            # The public form of privilege.local_administrators. It also finds a user
            # who has FULL_ADMIN from a privilege that is not built in.
            admins = session.call(
                "user.query",
                [
                    ["local", "=", True],
                    ["roles", "rin", "FULL_ADMIN"],
                    ["locked", "=", False],
                    ["password_disabled", "=", False],
                ],
            )
        except Exception as e:
            error_dialog(stdscr, e)
            return

        if not admins:
            message_dialog(stdscr, "Error", "No local administrators found.")
            return

        options = []
        for a in admins:
            options.append(a["username"])
        idx = select_dialog(stdscr, "Select Administrator", options)
        if idx is None:
            return

        user = admins[idx]
        username = user["username"]
        password = new_password_dialog(stdscr, "Change Password", username)
        if password is None:
            return

        try:
            session.call("user.update", user["id"], {"password": password})
        except Exception as e:
            error_dialog(stdscr, e)
            return

        # The password is changed by now, so every answer below reports that.
        if not confirm_dialog(
            stdscr,
            "Disable Two-Factor Authentication",
            f"Password for {username} changed.\n"
            "\n"
            "Also turn two-factor authentication off for every user?\n"
            "The menu cannot turn it on again.",
        ):
            message_dialog(
                stdscr,
                "Success",
                f"Password for {username} changed successfully.\n"
                "Two-factor authentication is unchanged.",
            )
            return

        # Middleware refuses this in STIG mode, or without SYSTEM_SECURITY_WRITE.
        try:
            session.call("auth.twofactor.update", {"enabled": False})
        except Exception as e:
            error_dialog(
                stdscr,
                e,
                f"Password for {username} changed, but two-factor authentication\n"
                "is still enabled:\n",
            )
            return

        message_dialog(
            stdscr,
            "Success",
            f"Password for {username} changed successfully.\n"
            "Two-factor authentication has been disabled for all users.",
        )

    def setup_administrator(self, stdscr: curses.window, session: Session) -> None:
        options = [
            "Administrative user (truenas_admin)  [recommended]",
            "Root user (not recommended)",
        ]
        idx = select_dialog(stdscr, "Web UI Authentication Method", options)
        if idx is None:
            return

        username = "truenas_admin" if idx == 0 else "root"
        password = new_password_dialog(stdscr, "Set Up Administrator", username)
        if password is None:
            return

        try:
            session.call("user.setup_local_administrator", username, password)
            message_dialog(
                stdscr,
                "Success",
                "Local administrator {u} set up successfully.".format(u=username),
            )
        except Exception as e:
            error_dialog(stdscr, e)


class SetupAdministratorPlugin(PasswordPlugin):
    """The menu item that midcli shows when there is no local administrator."""

    LABEL = "Set up local administrator"
    DESCRIPTION = (
        "Set the password of the first local administrator account.\n"
        "\n"
        "Choose admin for the account that the web interface uses,\n"
        "or root for the account that the console uses.\n"
        "\n"
        "This option leaves two-factor authentication alone."
    )
