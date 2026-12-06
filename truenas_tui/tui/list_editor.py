"""
Full-screen editor for the items of a ListField.
"""

import curses
from typing import TYPE_CHECKING

from truenas_tui.localization import TRANSLATE

from . import HardExit, colors, set_cursor
from .colors import pair
from .dialogs import confirm_dialog, input_dialog, message_dialog

if TYPE_CHECKING:
    from .forms import ListField

__all__ = ("ENTER", "run_list_editor")


ENTER = (ord("\n"), ord("\r"))


def run_list_editor(
    stdscr: curses.window, f: "ListField", items: list[str]
) -> list[str]:
    """Edit a copy of items until Esc is pressed, then return the copy."""
    items = list(items)
    current = 0
    scroll_top = 0
    set_cursor(0)
    stdscr.keypad(True)

    while True:
        stdscr.erase()
        sh, sw = stdscr.getmaxyx()
        visible_rows = max(1, sh - 7)

        # Title
        title_str = f"  {f.label}  "
        try:
            stdscr.addstr(
                0,
                max(0, (sw - len(title_str)) // 2),
                title_str,
                pair(colors.HEADER) | curses.A_BOLD,
            )
            stdscr.addstr(1, 0, "─" * sw, pair(colors.BORDER))
        except curses.error:
            pass

        # Clamp current and update scroll
        if items:
            current = max(0, min(current, len(items) - 1))
            if current < scroll_top:
                scroll_top = current
            elif current >= scroll_top + visible_rows:
                scroll_top = current - visible_rows + 1
        else:
            scroll_top = 0

        start_y = 3
        if not items:
            try:
                stdscr.addstr(start_y, 2, "(empty list)", pair(colors.DIM))
            except curses.error:
                pass
        else:
            for i in range(visible_rows):
                idx = scroll_top + i
                if idx >= len(items):
                    break
                y = start_y + i
                if y >= sh - 4:
                    break
                attr = (
                    pair(colors.MENU_SELECTED) | curses.A_BOLD
                    if idx == current
                    else curses.A_NORMAL
                )
                try:
                    stdscr.addstr(y, 2, f"{items[idx]:<{max(1, sw - 5)}}", attr)
                except curses.error:
                    pass

        # Footer hint
        footer = TRANSLATE("[↑↓] Select  [Enter] Edit  [a] Add  [d] Delete  [Esc] Done")
        try:
            stdscr.addstr(sh - 2, 2, footer[: sw - 3], pair(colors.DIM))
        except curses.error:
            pass

        stdscr.refresh()
        key = stdscr.getch()

        if key == 4:  # Ctrl+D
            set_cursor(1)
            raise HardExit()
        elif key == 27:  # Esc – done
            break
        elif key == curses.KEY_UP and items:
            current = max(0, current - 1)
        elif key == curses.KEY_DOWN and items:
            current = min(len(items) - 1, current + 1)
        elif key in (ord("a"), ord("A")):  # Add
            val = input_dialog(stdscr, f"Add {f.item_label}", f"Enter {f.item_label}:")
            if val is not None:
                err = f.item_validator(val) if f.item_validator else None
                if err:
                    message_dialog(stdscr, "Error", err)
                else:
                    items.append(val)
                    current = len(items) - 1
        elif key in (ord("d"), ord("D")) and items:  # Delete
            if confirm_dialog(stdscr, "Confirm Delete", f'Delete "{items[current]}"?'):
                del items[current]
                current = max(0, min(current, len(items) - 1))
        elif key in ENTER and items:  # Edit
            val = input_dialog(
                stdscr,
                f"Edit {f.item_label}",
                f"Edit {f.item_label}:",
                default=items[current],
            )
            if val is not None:
                err = f.item_validator(val) if f.item_validator else None
                if err:
                    message_dialog(stdscr, "Error", err)
                else:
                    items[current] = val

    set_cursor(1)
    return items
