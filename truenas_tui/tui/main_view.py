"""
Two-pane main TUI view.

Layout (legacy --menu mode, in description mode after ↓)::

   TrueNAS 27.0.0 - truenas (local)                      User: admin [FULL_ADMIN]
   Web UI: https://192.168.1.108
    1. Configure network interfaces         │ Configure network settings
  > 2. Configure network settings           │ Configure global network settings:
    3. Configure static routes              │
    4. Change local administrator password  │   - Hostname and domain
    5. Create one-time password for "admin" │   - Default IPv4 and IPv6 gateways
    6. Reset configuration to defaults      │   - DNS nameservers (up to three)
    7. Open Linux Shell                     │
    8. Reboot                               │ Changes take effect immediately
    9. Shutdown                             │ after saving.
                                            │ Access: Read/Write
   Enter an option from 1-9:     Up/Down Navigate   r Refresh   Esc Info   ^D Quit

Layout (default mode, in info mode)::

   TrueNAS 27.0.0 - truenas (local)                      User: admin [FULL_ADMIN]
   Web UI: https://192.168.1.108
  >    Network             │ System Information
       My account          │ Version       27.0.0
       Reboot/Shutdown     │ Hostname      truenas
                           │
                           │ Product       TRUENAS-R20
                           │ Serial        A123456
                           │ Manufacturer  iXsystems
   Up/Down/Enter Navigate/Select   r Refresh   s Settings   ^D/q Quit

Right-pane modes:
  Info mode  (startup, or Esc) – system.info table, refreshes every 10 s.
             The startup_view preference "menu" starts in description mode.
             The arrow keys switch to description mode.
  Desc mode  – the description of the selected item and the access of the user.

Keyboard shortcuts:
  Legacy mode only:
    a number, then Enter – open the menu item with that number
    Enter   – draw the screen again until the arrow keys are used or an item
              is opened. After that, open the selected item.
    Ctrl+D  – quit
  Default mode only:
    Enter   – open the selected item
    s       – open the TUI settings form
    Ctrl+D / q – quit
  Both modes:
    ↑ / ↓   – move selection
    r       – refresh the system info and the web UI URLs, and draw the screen again
    Esc     – return to the system info view
"""

import curses
import os
import select
import signal
import sys
import textwrap
import time
from types import FrameType

from truenas_tui.console import KernelMessages, ui_urls
from truenas_tui.plugins.base import BasePlugin
from truenas_tui.plugins.tui_settings.view import TuiSettingsPlugin
from truenas_tui.session import Session

from . import (
    CTRL_D,
    ENTER_KEYS,
    HardExit,
    colors,
    put,
    read_key,
    set_cursor,
    set_signal_handler,
)
from .colors import pair
from .dialogs import error_dialog
from .system_info import INFO_REFRESH_SECS, draw_system_info

__all__ = (
    "KMSG_REDRAW_SECS",
    "MENU_MAX_FRAC",
    "MENU_MIN",
    "MainView",
    "wrap_description",
)


# Redraw this long after the first kernel message of a burst, so that a flood of
# messages causes at most one redraw in this time.
KMSG_REDRAW_SECS = 2
MENU_MIN = 24
MENU_MAX_FRAC = 0.55  # The labels of the legacy menu fit in 80 columns.


def wrap_description(text: str, width: int) -> list[str]:
    """Join the lines of each paragraph of text, and wrap the paragraphs to width."""
    paragraphs: list[str] = []
    for line in text.splitlines():
        # A blank line, an indented line or a bullet point starts a new paragraph.
        if paragraphs and paragraphs[-1] and line and not line.startswith((" ", "-")):
            paragraphs[-1] += " " + line
        else:
            paragraphs.append(line)
    lines: list[str] = []
    for paragraph in paragraphs:
        # Continue a bullet point under its text.
        indent = " " * (len(paragraph) - len(paragraph.lstrip(" -")))
        wrapped = textwrap.wrap(paragraph, max(width, 10), subsequent_indent=indent)
        lines.extend(wrapped or [""])
    return lines


class MainView:
    def __init__(
        self,
        stdscr: curses.window,
        session: Session,
        plugins: list[BasePlugin],
        menu_mode: bool = False,
        kernel_messages: KernelMessages | None = None,
    ) -> None:
        self.stdscr = stdscr
        self.session = session
        self.plugins = plugins
        self.selected = 0
        self._menu_mode = menu_mode
        self._info_mode = session.tui_prefs.startup_view == "sysinfo"
        self._info_next_refresh = time.monotonic() + INFO_REFRESH_SECS
        self._resize_pending = False
        self._reload_pending = False
        self._typed = ""  # The digits of a menu number, in --menu mode.
        # The user moved to an item with the arrow keys or opened an item.
        self._navigated = False
        self._urls: list[str] = []
        self._kernel_messages = kernel_messages
        self._kmsg_redraw_at: float | None = None
        self._wakeup_fd = -1
        self._empty_reads = 0

        # Not set_signal_handler, because a resize must stop a getch() that waits for a
        # key. A plugin or a dialog then draws itself at the new size at once.
        signal.signal(signal.SIGWINCH, self.handle_resize)
        # Middleware sends SIGUSR1 to /usr/bin/cli after DNS and web UI changes.
        set_signal_handler(signal.SIGUSR1, self.handle_reload)

    def run(self) -> None:
        set_cursor(0)
        self.stdscr.keypad(True)
        # A signal writes a byte to this pipe, so that wait_for_key wakes up.
        read_fd, write_fd = os.pipe()
        os.set_blocking(read_fd, False)
        os.set_blocking(write_fd, False)
        old_wakeup_fd = signal.set_wakeup_fd(write_fd, warn_on_full_buffer=False)
        self._wakeup_fd = read_fd
        self.refresh_urls()
        try:
            self.loop()
        finally:
            signal.set_wakeup_fd(old_wakeup_fd)
            os.close(read_fd)
            os.close(write_fd)

    def loop(self) -> None:
        while True:
            self.draw()
            key = self.wait_for_key()

            if key == CTRL_D:
                raise HardExit()
            elif key in (ord("q"), ord("Q")) and not self._menu_mode:
                # In --menu mode q does not quit. On the console, a quit
                # gives a blank screen until getty starts the menu again.
                break
            elif key == 27:  # Esc
                self._typed = ""
                self._info_mode = True
                self._info_next_refresh = time.monotonic() + INFO_REFRESH_SECS
            elif key == curses.KEY_UP:
                self._info_mode = False
                self._navigated = True
                self.selected = max(0, self.selected - 1)
            elif key == curses.KEY_DOWN:
                self._info_mode = False
                self._navigated = True
                self.selected = min(len(self.plugins) - 1, self.selected + 1)
            elif (
                key in ENTER_KEYS
                and self._menu_mode
                and not self._typed
                and not self._navigated
            ):
                # The QA expect script sends a bare Enter and waits for the screen. It
                # does not use the arrow keys or open an item, so send the whole screen
                # again.
                self.stdscr.clearok(True)
            elif key in ENTER_KEYS:
                self._info_mode = False
                if self._typed:
                    # A typed number selects that item. A number that is not in the
                    # menu does nothing.
                    idx = int(self._typed) - 1
                    self._typed = ""
                    if 0 <= idx < len(self.plugins):
                        self.selected = idx
                        self.run_plugin(self.plugins[idx])
                elif self.plugins:
                    self.run_plugin(self.plugins[self.selected])
            elif key in (ord("r"), ord("R")):
                self.refresh_info()
                self.refresh_urls()
                self.stdscr.clearok(True)
            elif (
                self._menu_mode and isinstance(key, int) and ord("0") <= key <= ord("9")
            ):
                if len(self._typed) < len(str(len(self.plugins))):
                    self._typed += chr(key)
            elif self._menu_mode and key in (curses.KEY_BACKSPACE, 127, 8):
                self._typed = self._typed[:-1]
            elif key in (ord("s"), ord("S")) and not self._menu_mode:
                self.run_plugin(TuiSettingsPlugin())

    def wait_for_key(self) -> int | str:
        """
        Return the next key, or -1 when there is no key. Sleep in poll(), or in
        select() on macOS, until a key, a signal, a kernel message or a timer needs
        attention, so that an idle menu wakes only for the timers.
        """
        self.stdscr.timeout(0)
        key = read_key(self.stdscr, 0)  # A key that curses has already read.
        if key != -1:
            return key

        fds = [0, self._wakeup_fd]
        kmsg = self._kernel_messages
        if kmsg is not None and self._kmsg_redraw_at is None:
            fds.append(kmsg.fd)
        deadlines = [self._info_next_refresh]
        if self._kmsg_redraw_at is not None:
            deadlines.append(self._kmsg_redraw_at)
        timeout = max(0.0, min(deadlines) - time.monotonic())

        if sys.platform == "darwin":
            # The BUGS section of poll(2) on macOS says that poll() does not support
            # devices, and a terminal is a device.
            readable, _, _ = select.select(fds, [], [], timeout)  # noqa: TID251
        else:
            poller = select.poll()
            for fd in fds:
                poller.register(fd, select.POLLIN)
            # Take each event and not only POLLIN, so that POLLHUP from a closed
            # terminal also counts. poll() takes the timeout in milliseconds.
            readable = [fd for fd, _ in poller.poll(timeout * 1000)]
        if self._wakeup_fd in readable:
            os.read(self._wakeup_fd, 512)
        if kmsg is not None and kmsg.fd in readable:
            # Stop watching until the redraw, and read the whole burst then.
            self._kmsg_redraw_at = time.monotonic() + KMSG_REDRAW_SECS

        self.handle_events()
        key = read_key(self.stdscr, 0)
        if key == -1 and 0 in readable:
            # The terminal is readable but gives no key, so it is closed. Exit, so
            # that we do not wake up again and again.
            self._empty_reads += 1
            if self._empty_reads >= 3:
                raise HardExit()
        else:
            self._empty_reads = 0
        return key

    def handle_events(self) -> None:
        """Act on the signals, kernel messages and timers that woke up wait_for_key."""
        if self._resize_pending:
            self._resize_pending = False
            self.stdscr.clearok(True)
        if self._reload_pending:
            self._reload_pending = False
            self.refresh_info()
            self.refresh_urls()
        now = time.monotonic()
        if self._kmsg_redraw_at is not None and now >= self._kmsg_redraw_at:
            self._kmsg_redraw_at = None
            if self._kernel_messages is not None and self._kernel_messages.drain():
                self.stdscr.clearok(True)  # The next refresh draws the whole screen.
        # Middleware sends no signal for a hostname change, an interface change or a
        # rollback, so read the header data again on this timer.
        if now >= self._info_next_refresh:
            self.refresh_info()
            self.refresh_urls()

    def refresh_info(self) -> None:
        try:
            self.session.system_info = self.session.call("system.info")
        except Exception:
            pass
        self._info_next_refresh = time.monotonic() + INFO_REFRESH_SECS

    def refresh_urls(self) -> None:
        try:
            self._urls = ui_urls(self.session)
        except Exception:
            pass  # Keep the URLs while middleware does not respond.

    def run_plugin(self, plugin: BasePlugin) -> None:
        self._navigated = True
        set_cursor(1)
        self.stdscr.timeout(-1)  # The plugins wait for a key.
        try:
            plugin.run(self.stdscr, self.session)
        except Exception as e:
            error_dialog(self.stdscr, e)
        finally:
            set_cursor(0)
            curses.flushinp()  # Drop the keys that a held key queued meanwhile.
            self.stdscr.clear()
        # The plugin can change the hostname or the addresses in the header.
        self.refresh_info()
        self.refresh_urls()

    def draw(self) -> None:
        try:
            sh, sw = self.stdscr.getmaxyx()
            self.stdscr.erase()
            self.draw_header(sh, sw)
            self.draw_panes(sh, sw)
            self.draw_footer(sh, sw)
            self.stdscr.noutrefresh()
            curses.doupdate()
        except curses.error:
            pass

    def draw_header(self, sh: int, sw: int) -> None:
        s = self.session
        hostname = s.hostname
        version = s.version.removeprefix("TrueNAS-SCALE-").removeprefix("TrueNAS-")
        server = s.config.server or "local"
        username = s.username
        role = s.role_label

        left = f" TrueNAS {version} - {hostname} ({server})"
        right = f"User: {username} [{role}] "
        if len(left) + len(right) + 1 > sw:
            # The role tells a user who cannot make changes what they can do, so
            # take the room out of the host name, which the pane also shows.
            room = sw - (len(left) - len(hostname)) - len(right) - 1
            left = f" TrueNAS {version} - {hostname[: max(0, room)]} ({server})"
        gap = max(1, sw - len(left) - len(right))
        header = f"{left}{' ' * gap}{right}"

        put(self.stdscr, 0, 0, header[:sw], pair(colors.HEADER))

        # The web UI URLs stay on the screen. Do not use the text
        # that the expect scripts look for. They read the URLs that main.py prints
        # before curses starts.
        if self._urls:
            urls = f" Web UI: {'   '.join(self._urls)}"
        else:
            urls = " Web UI: No address. Check the network configuration."
        put(self.stdscr, 1, 0, urls[:sw], curses.A_BOLD)

    def divider_x(self, sw: int) -> int:
        max_label = MENU_MIN
        for p in self.plugins:
            label_w = 5 + len(p.get_label(self.session))
            if label_w > max_label:
                max_label = label_w
        return min(max(max_label + 1, MENU_MIN), int(sw * MENU_MAX_FRAC))

    def draw_panes(self, sh: int, sw: int) -> None:
        footer_rows = 1
        pane_top = 2  # The header and the web UI URLs.
        pane_bottom = sh - footer_rows - 1

        if pane_bottom <= pane_top:
            return

        divider_x = self.divider_x(sw)
        for row in range(pane_top, pane_bottom + 1):
            try:
                self.stdscr.addch(row, divider_x, curses.ACS_VLINE, pair(colors.BORDER))
            except curses.error:
                pass

        self.draw_menu(pane_top, pane_bottom, divider_x)
        if self._info_mode:
            draw_system_info(
                self.stdscr,
                self.session.system_info,
                pane_top,
                pane_bottom,
                divider_x,
                sw,
            )
        else:
            self.draw_content(pane_top, pane_bottom, divider_x, sw)

    def draw_menu(self, top: int, bottom: int, width: int) -> None:
        visible_rows = bottom - top
        scroll = max(0, self.selected - visible_rows + 1)

        for i, plugin in enumerate(self.plugins):
            row = top + (i - scroll)
            if row < top or row > bottom:
                continue

            label = plugin.get_label(self.session)
            prefix = f" {i + 1:>2}. " if self._menu_mode else "     "
            line = (prefix + label)[: width - 1].ljust(width - 1)

            attr = (
                pair(colors.MENU_SELECTED)
                if i == self.selected
                else pair(colors.MENU_NORMAL)
            )
            put(self.stdscr, row, 0, line, attr)
            if i == self.selected:
                put(self.stdscr, row, 0, ">", attr)

    def draw_content(self, top: int, bottom: int, left: int, sw: int) -> None:
        if not self.plugins:
            return
        plugin = self.plugins[self.selected]
        content_w = sw - left - 2
        col = left + 2
        lines = wrap_description(plugin.get_description(), content_w)

        title = f" {plugin.get_label(self.session)} "
        put(
            self.stdscr,
            top,
            left + 1,
            title[:content_w],
            pair(colors.TITLE) | curses.A_BOLD,
        )

        for i, line in enumerate(lines):
            row = top + 1 + i
            if row >= bottom:  # The access line is on the bottom row.
                break
            put(self.stdscr, row, col, line[:content_w])

        if plugin.can_write(self.session.roles):
            access_text = "Access: Read/Write"
            access_attr = pair(colors.SUCCESS) | curses.A_BOLD
        else:
            access_text = "Access: Read-only"
            access_attr = pair(colors.WARNING) | curses.A_BOLD
        put(self.stdscr, bottom, col, access_text[:content_w], access_attr)

    def draw_footer(self, sh: int, sw: int) -> None:
        if self._menu_mode:
            prompt = f" Enter an option from 1-{len(self.plugins)}: {self._typed}"
            if self._info_mode:
                keys = "Up/Down Navigate   r Refresh   ^D Quit"
            else:
                keys = "Up/Down Navigate   r Refresh   Esc Info   ^D Quit"
            gap = sw - len(prompt) - len(keys)
            if gap < 1:
                gap = 1
            footer = f"{prompt}{' ' * gap}{keys} "
        else:
            if self._info_mode:
                keys = " Up/Down/Enter Navigate/Select   r Refresh   s Settings   ^D/q Quit"
            else:
                keys = " Up/Down Navigate   Enter Select   r Refresh   s Settings   Esc Info   ^D/q Quit"
            footer = keys.ljust(sw)

        put(self.stdscr, sh - 1, 0, footer[:sw], pair(colors.HEADER))

    def handle_resize(self, signum: int, frame: FrameType | None) -> None:
        self._resize_pending = True

    def handle_reload(self, signum: int, frame: FrameType | None) -> None:
        self._reload_pending = True
