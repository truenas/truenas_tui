"""
My Account plugin (default mode).

Displays auth.me account information and provides:
  - Change own password (user.set_password)
  - Generate a one-time password (auth.generate_onetime_password)
  - Set up / renew two-factor authentication (user.renew_2fa_secret)
  - Disable two-factor authentication (user.unset_2fa_secret)

API:
  auth.me                              → current user details
  user.set_password {username,
                     new_password,
                     old_password?}    → null
  auth.generate_onetime_password
    {username}                         → otp string
  user.renew_2fa_secret
    username, {otp_digits, interval}   → updated user dict with provisioning_uri
  user.unset_2fa_secret username       → null
"""

import curses
import os.path
import shutil
import subprocess
import textwrap
from typing import Any
from urllib.parse import parse_qs, urlparse

from truenas_tui.plugins.base import BasePlugin
from truenas_tui.plugins.onetime_password.view import show_onetime_password
from truenas_tui.session import Session
from truenas_tui.tui import CTRL_D, ENTER_KEYS, HardExit, colors, hline, list_key, put
from truenas_tui.tui.colors import pair
from truenas_tui.tui.dialogs import (
    confirm_dialog,
    error_dialog,
    input_dialog,
    message_dialog,
    new_password_dialog,
)

# The role that auth.generate_onetime_password and user.unset_2fa_secret ask
# for. The other two methods this screen calls need none.
ACCOUNT_WRITE = "ACCOUNT_WRITE"

__all__ = (
    "MyAccountPlugin",
    "extract_secret",
    "find_qr_tool",
    "qr_argv",
    "render_qr",
)


def find_qr_tool() -> str | None:
    """Return path to a terminal QR code tool, or None if unavailable."""
    for name in ("qr", "qrcode-terminal"):
        path = shutil.which(name)
        if path:
            return path
    return None


def qr_argv(tool_path: str) -> list[str]:
    """
    Return the command for a QR code tool.

    `qr` writes a PNG to stdout and needs --ascii to write text. The other tool
    writes text already and has no such option, which makes it refuse one.
    """
    if os.path.basename(tool_path) == "qr":
        return [tool_path, "--ascii"]
    return [tool_path]


def render_qr(uri: str, tool_path: str) -> str | None:
    """
    Run the QR tool and return the code it draws, or None when it draws nothing
    the menu may show.

    The URI goes in on stdin rather than on the command line, so that the TOTP
    secret stays out of the process table. The menu shows only ASCII, and the
    half block characters that python3-qrcode draws even with --ascii are not
    ASCII, so the code is usually refused here and the caller shows the URI and
    the secret instead.
    """
    try:
        result = subprocess.run(
            qr_argv(tool_path),
            input=uri,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except Exception:
        return None
    if result.returncode != 0 or not result.stdout.strip():
        return None
    if not result.stdout.isascii():
        return None
    return result.stdout


def extract_secret(uri: str) -> str:
    """Extract base32 secret from an otpauth:// URI."""
    try:
        return parse_qs(urlparse(uri).query).get("secret", [""])[0]
    except Exception:
        return ""


class MyAccountPlugin(BasePlugin):
    LABEL = "My account"
    DESCRIPTION = (
        "View your account information and manage credentials.\n\n"
        "  - View username, UID, roles, and 2FA status\n"
        "  - Change your password\n"
        "  - Generate a one-time password for single-use login\n"
        "  - Set up or renew two-factor authentication\n\n"
        "Password changes take effect immediately.\n"
        "One-time passwords expire after a single login."
    )

    def run(self, stdscr: curses.window, session: Session) -> None:
        selected = 0
        stdscr.keypad(True)
        me: dict[str, Any] | None = None
        while True:
            if me is None:
                try:
                    me = session.call("auth.me")
                except Exception as e:
                    error_dialog(stdscr, e)
                    return
                username, is_local, two_fa_configured, info_rows, actions = (
                    self.account(me, session.username)
                )
                selected = min(selected, max(0, len(actions) - 1))

            self.draw(stdscr, username, info_rows, actions, selected)
            key = stdscr.getch()

            selected = list_key(key, selected, len(actions))
            if key in (27, ord("q"), ord("Q")):  # Esc
                break
            elif key in ENTER_KEYS:
                # The actions a session may not use are left out, so the
                # position of one is not its name.
                chosen = actions[selected][0]
                if chosen == "password":
                    self.change_password(stdscr, session, username, is_local)
                elif chosen == "onetime":
                    show_onetime_password(stdscr, session, username)
                elif chosen == "setup_2fa":
                    self.setup_2fa(stdscr, session, username, two_fa_configured)
                    me = None  # Read the 2FA status and the actions again.
                elif chosen == "disable_2fa":
                    self.disable_2fa(stdscr, session, username)
                    me = None
                stdscr.clear()

    def account(
        self, me: dict[str, Any], default_username: str
    ) -> tuple[str, bool, bool, list[tuple[str, str]], list[tuple[str, str]]]:
        """Return the username, local, 2FA configured, info rows and actions of me."""
        username = me.get("pw_name", default_username)
        full_name = (me.get("pw_gecos") or "").strip()
        uid = str(me.get("pw_uid", ""))
        source = me.get("source", "LOCAL")
        is_local = me.get("local", source == "LOCAL")
        # auth.me gives null when middleware cannot read the 2FA configuration, for
        # example of a directory service user while the directory is not healthy.
        two_fa_config = me.get("two_factor_config")
        two_fa_configured = bool(
            two_fa_config and two_fa_config.get("secret_configured")
        )
        if two_fa_config is None:
            two_fa_status = "Unknown"
        else:
            two_fa_status = "Enabled" if two_fa_configured else "Disabled"
        all_roles = set(me.get("privilege", {}).get("roles", []))
        roles = sorted(all_roles)
        # auth.me gives the roles each privilege grants, without the roles those
        # include. FULL_ADMIN is the whole set, and the names it stands for do
        # not fit on the screen.
        if "FULL_ADMIN" in roles:
            roles = ["FULL_ADMIN"]
        # READONLY_ADMIN includes every *_READ role. Do not show them.
        if "READONLY_ADMIN" in roles:
            kept = []
            for r in roles:
                if not r.endswith("_READ"):
                    kept.append(r)
            roles = kept
        roles_str = ", ".join(roles) if roles else "(none)"

        info_rows: list[tuple[str, str]] = [("Username", username)]
        if full_name:
            info_rows.append(("Full name", full_name))
        info_rows.extend(
            [
                ("UID", uid),
                ("Source", source),
                ("2FA", two_fa_status),
                ("Roles", roles_str),
            ]
        )

        # Changing your own password and renewing your own secret need no role,
        # because middleware declares them authorization_required=False and
        # gates them on the user being you. The other two call methods that
        # ask for ACCOUNT_WRITE, so a session without it is not offered them.
        may_write = ACCOUNT_WRITE in all_roles or "FULL_ADMIN" in all_roles
        actions = [("password", "Change password")]
        if may_write:
            actions.append(("onetime", "Generate one-time password"))
        if not two_fa_configured:
            actions.append(("setup_2fa", "Set up two-factor authentication"))
        else:
            actions.append(("setup_2fa", "Renew two-factor secret"))
            if may_write:
                actions.append(("disable_2fa", "Disable two-factor authentication"))
        return username, is_local, two_fa_configured, info_rows, actions

    def draw(
        self,
        stdscr: curses.window,
        username: str,
        info_rows: list[tuple[str, str]],
        actions: list[tuple[str, str]],
        selected: int,
    ) -> None:
        try:
            sh, sw = stdscr.getmaxyx()
            stdscr.erase()

            title = " My Account - {u} ".format(u=username)
            put(stdscr, 0, 0, title[:sw].ljust(sw), pair(colors.HEADER))

            label_w = max(len(k) for k, _ in info_rows)
            val_x = 2 + label_w + 2
            val_w = max(1, sw - val_x - 1)
            row = 2
            for key, val in info_rows:
                if row >= sh - 5:
                    break
                lines = textwrap.wrap(val, val_w, break_long_words=False) or [""]
                for i, line in enumerate(lines):
                    if row >= sh - 5:
                        break
                    if i == 0:
                        put(stdscr, row, 2, f"{key:<{label_w}}", curses.A_BOLD)
                    put(stdscr, row, val_x, line)
                    row += 1

            row += 1
            if row < sh - 4:
                hline(stdscr, row, 0, sw - 1)
                row += 1

            if row < sh - 3:
                put(stdscr, row, 2, "Actions:", curses.A_BOLD)
                row += 1

            for i, (_, label) in enumerate(actions):
                if row >= sh - 2:
                    break
                if i == selected:
                    attr = pair(colors.MENU_SELECTED)
                else:
                    attr = pair(colors.MENU_NORMAL)
                put(stdscr, row, 2, ("  " + label)[: sw - 3], attr)
                if i == selected:
                    put(stdscr, row, 2, ">", attr)
                row += 1

            footer = " Up/Down Navigate   Enter Select   Esc/q Back   ^D Quit"
            put(stdscr, sh - 1, 0, footer[:sw].ljust(sw), pair(colors.HEADER))

            stdscr.noutrefresh()
            curses.doupdate()
        except curses.error:
            pass

    def change_password(
        self, stdscr: curses.window, session: Session, username: str, is_local: bool
    ) -> None:
        if not is_local:
            message_dialog(
                stdscr,
                "Cannot Change Password",
                "Password changes are only supported for local accounts.\n"
                "This account is managed by an external directory service.",
            )
            return

        old_pw = None
        if "FULL_ADMIN" not in session.roles:
            old_pw = input_dialog(
                stdscr,
                "Change Password",
                "Current password:",
                secret=True,
            )
            if old_pw is None:
                return

        new_pw = new_password_dialog(stdscr, "Change Password", username)
        if new_pw is None:
            return

        params = {"username": username, "new_password": new_pw}
        if old_pw is not None:
            params["old_password"] = old_pw

        try:
            session.call("user.set_password", params)
            message_dialog(
                stdscr,
                "Success",
                "Password changed successfully.",
            )
        except Exception as e:
            error_dialog(stdscr, e)

    def setup_2fa(
        self,
        stdscr: curses.window,
        session: Session,
        username: str,
        already_configured: bool,
    ) -> None:
        """Set up (or renew) TOTP 2FA for the current user."""
        if already_configured:
            confirmed = confirm_dialog(
                stdscr,
                "Renew 2FA Secret",
                "Generating a new 2FA secret will invalidate your current\n"
                "authenticator app configuration. Continue?",
            )
            if not confirmed:
                return

        try:
            result = session.call(
                "user.renew_2fa_secret",
                username,
                {"otp_digits": 6, "interval": 30},
            )
        except Exception as e:
            error_dialog(stdscr, e)
            return

        uri = (result or {}).get("twofactor_config", {}).get("provisioning_uri", "")
        if not uri:
            message_dialog(
                stdscr,
                "Error",
                "No provisioning URI returned from server.",
            )
            return

        self.show_2fa_setup(stdscr, uri)

    def disable_2fa(
        self, stdscr: curses.window, session: Session, username: str
    ) -> None:
        """Disable TOTP 2FA for the current user."""
        confirmed = confirm_dialog(
            stdscr,
            "Disable Two-Factor Authentication",
            (
                "Disable two-factor authentication for {u}?\n"
                "You will no longer need an OTP to log in."
            ).format(u=username),
        )
        if not confirmed:
            return

        try:
            session.call("user.unset_2fa_secret", username)
            message_dialog(
                stdscr,
                "Success",
                "Two-factor authentication has been disabled.",
            )
        except Exception as e:
            error_dialog(stdscr, e)

    def show_2fa_setup(self, stdscr: curses.window, uri: str) -> None:
        """
        Full-screen 2FA provisioning display. Blocks until user presses Enter. Without
        a QR code tool it shows the URI and the secret key.
        """
        secret = extract_secret(uri)
        qr_tool = find_qr_tool()
        qr_output = render_qr(uri, qr_tool) if qr_tool else None

        try:
            sh, sw = stdscr.getmaxyx()
            stdscr.erase()

            title = " Two-Factor Authentication Setup "
            put(stdscr, 0, 0, title[:sw].ljust(sw), pair(colors.HEADER))

            row = 2
            for line in [
                "IMPORTANT: Add this account to your authenticator app",
                "(Google Authenticator, Authy, etc.) before navigating away.",
                "Without it you may be locked out of this system.",
            ]:
                if row < sh - 3:
                    put(stdscr, row, 1, line[: sw - 2])
                    row += 1

            row += 1

            if qr_output:
                for line in qr_output.splitlines():
                    if row >= sh - 3:
                        break
                    put(stdscr, row, 1, line[: sw - 2])
                    row += 1
            else:
                # The URI is longer than the screen, and the user reads it to
                # enter the account by hand.
                lines_of_uri = textwrap.wrap(
                    uri, max(sw - 2, 20), break_on_hyphens=False
                )
                for line in lines_of_uri:
                    if row >= sh - 3:
                        break
                    put(stdscr, row, 1, line)
                    row += 1

            row += 1

            if secret and row < sh - 2:
                secret_line = "Secret key: {s}  (for manual entry)".format(s=secret)
                put(stdscr, row, 1, secret_line[: sw - 2], curses.A_BOLD)

            footer = " Press Enter to continue"
            put(stdscr, sh - 1, 0, footer[:sw].ljust(sw), pair(colors.HEADER))

            stdscr.noutrefresh()
            curses.doupdate()
        except curses.error:
            pass

        stdscr.keypad(True)
        while True:
            key = stdscr.getch()
            if key == CTRL_D:
                raise HardExit()
            if key in (*ENTER_KEYS, 27, ord("q"), ord("Q")):
                break
