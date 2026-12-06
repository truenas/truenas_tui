"""
Two-pane main TUI view.

Layout (legacy --menu mode)::

  ┌─ TrueNAS 25.10.0 - bobnas (192.168.1.108)  User: admin [READONLY_ADMIN] ─┐
  │ Menu                         │ Description / active plugin               │
  │ ─────────────────────────── │ ──────────────────────────────────────── │
  │ >  1. Network interfaces     │                                           │
  │    2. Network settings       │  <right pane – plugin desc or sysinfo>    │
  │    ...                       │                                           │
  │    9. Shutdown               │                                           │
  ├──────────────────────────────────────────────────────────────────────────┤
  │ Enter an option from 1-9:  ↑↓ Navigate  Enter Select  ^D/q Quit         │
  └──────────────────────────────────────────────────────────────────────────┘

Layout (default mode)::

  ┌─ TrueNAS 25.10.0 - bobnas (192.168.1.108)  User: admin [READONLY_ADMIN] ─┐
  │ Menu                         │ Description / active plugin               │
  │ ─────────────────────────── │ ──────────────────────────────────────── │
  │ >    Network interfaces      │                                           │
  │      Network settings        │  <right pane – plugin desc or sysinfo>    │
  │      ...                     │                                           │
  ├──────────────────────────────────────────────────────────────────────────┤
  │ ↑↓ Navigate   Enter Select   r Refresh   Esc Info   ^D/q Quit           │
  └──────────────────────────────────────────────────────────────────────────┘

Right-pane modes:
  Info mode  (startup, or Esc from menu) – system.info table, auto-refreshes
             every 10 s.  Any navigation key switches to description mode.
  Desc mode  – shows the selected plugin's description.

Keyboard shortcuts:
  Legacy mode only:
    a number, then Enter – activate the menu item with that number, as in midcli
  Default mode only:
    s       – open the TUI settings form
  Both modes:
    ↑ / ↓   – move selection
    Enter   – activate selected item
    r       – refresh system info
    Esc     – return to system info view
    Ctrl+D / q – quit
"""

import curses
import os
import select
import signal
import time
from types import FrameType

from truenas_tui.console import KernelMessages, ui_urls
from truenas_tui.localization import TRANSLATE
from truenas_tui.plugins.base import BasePlugin
from truenas_tui.plugins.tui_settings.view import TuiSettingsPlugin
from truenas_tui.session import Session

from . import HardExit, colors, format_error, set_cursor
from .colors import pair
from .dialogs import message_dialog

_INFO_REFRESH_SECS = 10
# Redraw this long after the first kernel message of a burst, so that a flood of
# messages causes at most one redraw in this time.
_KMSG_REDRAW_SECS = 2
_MENU_MIN = 24
_MENU_MAX_FRAC = 0.45  # never wider than 45 % of the terminal


def _fmt_bytes(n: int) -> str:
    return f"{n / (1024**3):.1f} GiB"


def _fmt_load(loadavg: list[float]) -> str:
    parts = []
    for v in loadavg[:3]:
        parts.append(f"{v:.2f}")
    return "  ".join(parts)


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
        self._info_next_refresh = time.monotonic() + _INFO_REFRESH_SECS
        self._resize_pending = False
        self._reload_pending = False
        self._typed = ""  # The digits of a menu number, in --menu mode.
        self._urls: list[str] = []
        self._kernel_messages = kernel_messages
        self._kmsg_redraw_at: float | None = None
        self._wakeup_fd = -1
        self._empty_reads = 0

        signal.signal(signal.SIGWINCH, self._handle_resize)
        # Middleware sends SIGUSR1 to /usr/bin/cli after network and UI changes.
        signal.signal(signal.SIGUSR1, self._handle_reload)

    def run(self) -> None:
        set_cursor(0)
        self.stdscr.keypad(True)
        # A signal writes a byte to this pipe, so that select() in _wait_for_key wakes up.
        read_fd, write_fd = os.pipe()
        os.set_blocking(read_fd, False)
        os.set_blocking(write_fd, False)
        old_wakeup_fd = signal.set_wakeup_fd(write_fd, warn_on_full_buffer=False)
        self._wakeup_fd = read_fd
        self._refresh_urls()
        try:
            self._loop()
        finally:
            signal.set_wakeup_fd(old_wakeup_fd)
            os.close(read_fd)
            os.close(write_fd)

    def _loop(self) -> None:
        while True:
            self._draw()
            key = self._wait_for_key()

            if key == 4:  # Ctrl+D – hard exit
                raise HardExit()
            elif key in (ord("q"), ord("Q")):  # quit
                break
            elif key == 27:  # Esc – back to info view
                self._typed = ""
                self._info_mode = True
                self._info_next_refresh = time.monotonic() + _INFO_REFRESH_SECS
            elif key == curses.KEY_UP:
                self._info_mode = False
                self.selected = max(0, self.selected - 1)
            elif key == curses.KEY_DOWN:
                self._info_mode = False
                self.selected = min(len(self.plugins) - 1, self.selected + 1)
            elif key in (ord("\n"), ord("\r"), curses.KEY_ENTER):
                self._info_mode = False
                if self._typed:
                    # A typed number selects that item, as in midcli. midcli also
                    # ignores a number that is not in the menu.
                    idx = int(self._typed) - 1
                    self._typed = ""
                    if 0 <= idx < len(self.plugins):
                        self.selected = idx
                        self._run_plugin(self.plugins[idx])
                elif self.plugins:
                    self._run_plugin(self.plugins[self.selected])
            elif key in (ord("r"), ord("R")):
                self._refresh_info()
                self._refresh_urls()
            elif self._menu_mode and ord("0") <= key <= ord("9"):
                if len(self._typed) < len(str(len(self.plugins))):
                    self._typed += chr(key)
            elif self._menu_mode and key in (curses.KEY_BACKSPACE, 127, 8):
                self._typed = self._typed[:-1]
            elif key in (ord("s"), ord("S")) and not self._menu_mode:
                self._run_plugin(TuiSettingsPlugin())

    def _wait_for_key(self) -> int:
        """
        Return the next key, or -1 when there is no key. Sleep in select() until a
        key, a signal, a kernel message or a timer needs attention, so that an idle
        menu uses no CPU.
        """
        self.stdscr.timeout(0)
        key = self.stdscr.getch()  # A key that curses has already read.
        if key != -1:
            return key

        fds = [0, self._wakeup_fd]
        kmsg = self._kernel_messages
        if kmsg is not None and self._kmsg_redraw_at is None:
            fds.append(kmsg.fd)
        deadlines = []
        if self._info_mode:
            deadlines.append(self._info_next_refresh)
        if self._kmsg_redraw_at is not None:
            deadlines.append(self._kmsg_redraw_at)
        timeout = max(0.0, min(deadlines) - time.monotonic()) if deadlines else None

        readable, _, _ = select.select(fds, [], [], timeout)
        if self._wakeup_fd in readable:
            os.read(self._wakeup_fd, 512)
        if kmsg is not None and kmsg.fd in readable:
            # Stop watching until the redraw, and read the whole burst then.
            self._kmsg_redraw_at = time.monotonic() + _KMSG_REDRAW_SECS

        self._handle_events()
        key = self.stdscr.getch()
        if key == -1 and 0 in readable:
            # The terminal is readable but gives no key, so it is closed. Exit, so
            # that we do not wake up again and again.
            self._empty_reads += 1
            if self._empty_reads >= 3:
                raise HardExit()
        else:
            self._empty_reads = 0
        return key

    def _handle_events(self) -> None:
        """Act on the signals, kernel messages and timers that select() woke up for."""
        if self._resize_pending:
            self._resize_pending = False
            try:
                curses.endwin()
                self.stdscr.refresh()
            except curses.error:
                pass
        if self._reload_pending:
            self._reload_pending = False
            self._refresh_info()
            self._refresh_urls()
        now = time.monotonic()
        if self._kmsg_redraw_at is not None and now >= self._kmsg_redraw_at:
            self._kmsg_redraw_at = None
            if self._kernel_messages is not None and self._kernel_messages.drain():
                self.stdscr.clearok(True)  # The next refresh draws the whole screen.
        if self._info_mode and now >= self._info_next_refresh:
            self._refresh_info()

    def _refresh_info(self) -> None:
        try:
            self.session.system_info = self.session.call("system.info")
        except Exception:
            pass
        self._info_next_refresh = time.monotonic() + _INFO_REFRESH_SECS

    def _refresh_urls(self) -> None:
        self._urls = ui_urls(self.session)

    def _run_plugin(self, plugin: BasePlugin) -> None:
        set_cursor(1)
        self.stdscr.timeout(1000)  # The plugins expect a key or -1 every second.
        try:
            plugin.run(self.stdscr, self.session)
        except Exception as e:
            message_dialog(self.stdscr, "Error", format_error(e))
        finally:
            set_cursor(0)
            curses.flushinp()  # Drop the keys that a held key queued meanwhile.
            self.stdscr.clear()

    def _draw(self) -> None:
        try:
            sh, sw = self.stdscr.getmaxyx()
            self.stdscr.erase()
            self._draw_header(sh, sw)
            self._draw_panes(sh, sw)
            self._draw_footer(sh, sw)
            self.stdscr.noutrefresh()
            curses.doupdate()
        except curses.error:
            pass

    def _draw_header(self, sh: int, sw: int) -> None:
        s = self.session
        hostname = s.hostname
        version = s.version
        server = s.config.server or "local"
        username = s.username
        role = s.role_label

        left = f" TrueNAS {version} – {hostname} ({server})"
        right = f"User: {username} [{role}] "
        gap = sw - len(left) - len(right)
        if gap < 1:
            gap = 1
        header = f"{left}{' ' * gap}{right}"

        try:
            self.stdscr.addstr(0, 0, header[:sw], pair(colors.HEADER) | curses.A_BOLD)
        except curses.error:
            pass

        if username == "root":
            warn = " *** " + TRANSLATE("WARNING: You are logged in as root!") + " ***"
            try:
                self.stdscr.addstr(
                    1, 0, warn[:sw].center(sw), pair(colors.WARNING) | curses.A_BOLD
                )
            except curses.error:
                pass

        # The web UI URLs stay on the screen, as in midcli. Do not use the text
        # that the expect scripts look for. They read the URLs that main.py prints
        # before curses starts.
        if self._urls:
            urls = f" {TRANSLATE('Web UI')}: {'   '.join(self._urls)}"
        else:
            urls = f" {TRANSLATE('Web UI')}: {TRANSLATE('No address. Check the network configuration.')}"
        try:
            self.stdscr.addstr(self._header_rows() - 1, 0, urls[:sw], curses.A_BOLD)
        except curses.error:
            pass

    def _header_rows(self) -> int:
        """The header, the root warning when there is one, and the web UI URLs."""
        return 3 if self.session.username == "root" else 2

    def _divider_x(self, sw: int) -> int:
        max_label = _MENU_MIN
        for p in self.plugins:
            label_w = 5 + len(p.get_label(self.session))
            if label_w > max_label:
                max_label = label_w
        return min(max(max_label + 1, _MENU_MIN), int(sw * _MENU_MAX_FRAC))

    def _draw_panes(self, sh: int, sw: int) -> None:
        header_rows = self._header_rows()
        footer_rows = 1
        pane_top = header_rows
        pane_bottom = sh - footer_rows - 1

        if pane_bottom <= pane_top:
            return

        divider_x = self._divider_x(sw)
        for row in range(pane_top, pane_bottom + 1):
            try:
                self.stdscr.addch(row, divider_x, curses.ACS_VLINE, pair(colors.BORDER))
            except curses.error:
                pass

        self._draw_menu(pane_top, pane_bottom, divider_x)
        if self._info_mode:
            self._draw_info(pane_top, pane_bottom, divider_x, sw)
        else:
            self._draw_content(pane_top, pane_bottom, divider_x, sw)

    def _draw_menu(self, top: int, bottom: int, width: int) -> None:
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
                pair(colors.MENU_SELECTED) | curses.A_BOLD
                if i == self.selected
                else pair(colors.MENU_NORMAL)
            )
            try:
                self.stdscr.addstr(row, 0, line, attr)
                if i == self.selected:
                    self.stdscr.addstr(row, 0, ">", attr | curses.A_BOLD)
            except curses.error:
                pass

    def _draw_content(self, top: int, bottom: int, left: int, sw: int) -> None:
        if not self.plugins:
            return
        plugin = self.plugins[self.selected]
        desc = plugin.get_description()
        lines = desc.splitlines()
        content_w = sw - left - 2
        col = left + 2

        title = f" {plugin.get_label(self.session)} "
        try:
            self.stdscr.addstr(
                top, left + 1, title[:content_w], pair(colors.TITLE) | curses.A_BOLD
            )
        except curses.error:
            pass

        for i, line in enumerate(lines):
            row = top + 1 + i
            if row > bottom:
                break
            try:
                self.stdscr.addstr(row, col, line[:content_w])
            except curses.error:
                pass

        # Privilege indicator at the bottom of the pane
        if plugin.can_write(self.session.roles):
            access_text = TRANSLATE("Access: Read/Write")
            access_attr = pair(colors.SUCCESS) | curses.A_BOLD
        else:
            access_text = TRANSLATE("Access: Read-only")
            access_attr = pair(colors.WARNING) | curses.A_BOLD
        try:
            self.stdscr.addstr(bottom, col, access_text[:content_w], access_attr)
        except curses.error:
            pass

    def _draw_info(self, top: int, bottom: int, left: int, sw: int) -> None:
        """Draw system.info as a table in the right content pane."""
        si = self.session.system_info
        content_w = sw - left - 2
        col = left + 2

        title = f" {TRANSLATE('System Information')} "
        try:
            self.stdscr.addstr(
                top, left + 1, title[:content_w], pair(colors.TITLE) | curses.A_BOLD
            )
        except curses.error:
            pass

        rows = [
            (TRANSLATE("Version"), si.get("version", "")),
            (TRANSLATE("Hostname"), si.get("hostname", "")),
            ("", ""),
            (TRANSLATE("Product"), si.get("system_product") or ""),
            (TRANSLATE("Serial"), si.get("system_serial") or ""),
            (TRANSLATE("Manufacturer"), si.get("system_manufacturer") or ""),
            ("", ""),
            (
                TRANSLATE("CPU"),
                f"{si.get('model', '')}  "
                f"({si.get('physical_cores', '')} cores / "
                f"{si.get('cores', '')} threads)",
            ),
            (
                TRANSLATE("Memory"),
                (_fmt_bytes(si["physmem"]) + ("  ECC" if si.get("ecc_memory") else ""))
                if si.get("physmem")
                else "",
            ),
            ("", ""),
            (TRANSLATE("Uptime"), si.get("uptime", "")),
            (
                TRANSLATE("Load Average"),
                _fmt_load(si["loadavg"]) if si.get("loadavg") else "",
            ),
            (TRANSLATE("Timezone"), si.get("timezone", "")),
        ]

        label_w = 0
        for r in rows:
            if len(r[0]) > label_w:
                label_w = len(r[0])
        label_w += 1

        row_y = top + 1
        for label, value in rows:
            if row_y > bottom:
                break
            if not label:
                row_y += 1
                continue
            try:
                self.stdscr.addstr(row_y, col, f"{label:<{label_w}}", curses.A_BOLD)
                self.stdscr.addstr(
                    row_y, col + label_w + 1, value[: content_w - label_w - 1]
                )
            except curses.error:
                pass
            row_y += 1

        # Refresh hint at bottom of pane
        hint = TRANSLATE("Auto-refreshes every {n}s  [r] force refresh").format(
            n=_INFO_REFRESH_SECS
        )
        if row_y + 1 <= bottom:
            try:
                self.stdscr.addstr(bottom, col, hint[:content_w], pair(colors.DIM))
            except curses.error:
                pass

    def _draw_footer(self, sh: int, sw: int) -> None:
        if self._menu_mode:
            prompt = f" Enter an option from 1-{len(self.plugins)}: {self._typed}"
            if self._info_mode:
                keys = "↑↓/Enter Navigate/Select   r Refresh   ^D/q Quit"
            else:
                keys = "↑↓ Navigate   Enter Select   r Refresh   Esc Info   ^D/q Quit"
            gap = sw - len(prompt) - len(keys)
            if gap < 1:
                gap = 1
            footer = f"{prompt}{' ' * gap}{keys} "
        else:
            if self._info_mode:
                keys = " ↑↓/Enter Navigate/Select   r Refresh   s Settings   ^D/q Quit"
            else:
                keys = " ↑↓ Navigate   Enter Select   r Refresh   s Settings   Esc Info   ^D/q Quit"
            footer = keys.ljust(sw)

        try:
            self.stdscr.addstr(sh - 1, 0, footer[:sw], pair(colors.HEADER))
        except curses.error:
            pass

    def _handle_resize(self, signum: int, frame: FrameType | None) -> None:
        self._resize_pending = True

    def _handle_reload(self, signum: int, frame: FrameType | None) -> None:
        self._reload_pending = True
