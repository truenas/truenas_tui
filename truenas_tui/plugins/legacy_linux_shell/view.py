import curses

from truenas_tui.console import spawn_shell
from truenas_tui.plugins.base import BasePlugin
from truenas_tui.session import Session

__all__ = ("LinuxShellPlugin",)


class LinuxShellPlugin(BasePlugin):
    LOCAL_ONLY = True
    LABEL = "Open Linux Shell"
    DESCRIPTION = (
        "Open a Linux shell (bash/zsh).\n"
        "\n"
        "Suspends the TUI and opens your login shell.\n"
        'Type "exit" or press Ctrl+D to return to the TUI.'
    )

    def run(self, stdscr: curses.window, session: Session) -> None:
        curses.endwin()
        spawn_shell()
        stdscr.refresh()
