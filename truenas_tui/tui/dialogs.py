"""
Generic curses dialog helpers.

All dialogs are modal overlays drawn in the center of the screen.
They save/restore the underlying screen content automatically.
"""

from collections.abc import Sequence
import curses
import math
import time

from . import (
    CTRL_D,
    ENTER_KEYS,
    HardExit,
    colors,
    edit_buffer,
    format_error,
    hline,
    list_key,
    put,
    read_key,
    scroll_top,
    set_cursor,
    wrap_lines,
)
from .colors import pair

__all__ = (
    "DISMISS_KEYS",
    "MIN_PASSWORD_LEN",
    "center_win",
    "confirm_dialog",
    "draw_box",
    "draw_title",
    "error_dialog",
    "fit_text",
    "input_dialog",
    "message_dialog",
    "new_password_dialog",
    "open_dialog",
    "restore_screen",
    "select_dialog",
)


MIN_PASSWORD_LEN = 8

DISMISS_KEYS = (*ENTER_KEYS, ord(" "), 27, ord("q"), ord("Q"))


def draw_box(win: curses.window, title: str = "") -> None:
    win.box()
    if title:
        h, w = win.getmaxyx()
        label = f" {title} "
        x = max(1, (w - len(label)) // 2)
        put(win, 0, x, label, pair(colors.TITLE) | curses.A_BOLD)


def center_win(stdscr: curses.window, height: int, width: int) -> curses.window:
    """Create a window in the center of the screen, and make it fit on the screen."""
    sh, sw = stdscr.getmaxyx()
    height = max(1, min(height, sh))
    width = max(1, min(width, sw))
    win = curses.newwin(
        height, width, max(0, (sh - height) // 2), max(0, (sw - width) // 2)
    )
    # Without keypad mode an arrow key reads as Esc, and Esc closes the dialog.
    win.keypad(True)
    return win


def fit_text(stdscr: curses.window, text: str, min_width: int) -> tuple[list[str], int]:
    """Wrap text to fit on the screen, and return the lines and the dialog width."""
    max_width = stdscr.getmaxyx()[1] - 2
    lines = wrap_lines(text, max_width - 4)
    width = max([min_width, *(len(line) + 4 for line in lines)])
    return lines, max(1, min(width, max_width))


def open_dialog(
    stdscr: curses.window, title: str, lines: list[str], width: int, extra_rows: int
) -> curses.window:
    """
    Open a dialog in the center of the screen with the lines of text at the top.
    extra_rows is the number of rows without text. Draw the screen under the dialog
    again first, so that the old dialog disappears after a resize. The caller erases
    that screen at a resize, because the view under the dialog keeps the layout of the
    old size until the dialog closes.
    """
    stdscr.touchwin()
    stdscr.noutrefresh()
    win = center_win(stdscr, len(lines) + extra_rows, width)
    draw_box(win, title)
    h, w = win.getmaxyx()
    for i, line in enumerate(lines[: max(0, h - extra_rows)]):
        put(win, 1 + i, 2, line[: w - 4])
    return win


def restore_screen(stdscr: curses.window) -> None:
    """Draw the screen under a dialog again."""
    stdscr.touchwin()
    stdscr.refresh()


def draw_title(stdscr: curses.window, title: str) -> None:
    """Draw title in the center of the first line, and a rule on the second line."""
    sw = stdscr.getmaxyx()[1]
    text = f"  {title}  "
    attr = pair(colors.HEADER)
    put(stdscr, 0, max(0, (sw - len(text)) // 2), text, attr)
    hline(stdscr, 1, 0, sw, pair(colors.BORDER))


def message_dialog(
    stdscr: curses.window, title: str, message: str, timeout_secs: int = 0
) -> None:
    """Show a message box.  Returns when the user presses Enter/Space/Esc/q.

    timeout_secs: if > 0 the dialog auto-dismisses after that many seconds.
    Used for sensitive output (e.g. one-time passwords) that should not linger.
    """
    set_cursor(0)
    delay = 1000 if timeout_secs else -1  # Draw the countdown once a second.
    deadline = time.monotonic() + timeout_secs
    win = None
    while True:
        remaining = math.ceil(deadline - time.monotonic())
        if timeout_secs and remaining <= 0:
            break
        if win is None:
            lines, width = fit_text(stdscr, message, max(16, len(title) + 4))
            win = open_dialog(stdscr, title, lines, width, 5)
            win.timeout(delay)
        h, w = win.getmaxyx()
        button = f"[ OK ({remaining}s) ]" if timeout_secs else "[ OK ]"
        put(win, h - 2, 1, " " * (w - 2))
        put(
            win,
            h - 2,
            max(1, (w - len(button)) // 2),
            button,
            pair(colors.MENU_SELECTED),
        )
        win.refresh()

        key = read_key(win, delay)
        if key == CTRL_D:
            raise HardExit()
        if key in DISMISS_KEYS:
            break
        if key == curses.KEY_RESIZE:
            win = None
            stdscr.erase()

    restore_screen(stdscr)
    set_cursor(1)


def error_dialog(stdscr: curses.window, error: Exception, prefix: str = "") -> None:
    """Show prefix and the first line of error in a message dialog."""
    message_dialog(stdscr, "Error", prefix + format_error(error))


def confirm_dialog(
    stdscr: curses.window,
    title: str,
    message: str,
    yes_label: str = "Yes",
    no_label: str = "No",
) -> bool:
    """
    Show a Yes/No confirmation dialog.
    Returns True if user chose Yes, False otherwise.
    Left, Right, y and n change the selection. Enter confirms it.

    No is selected first, because the answer a caller acts on is the dangerous
    one and Enter takes the selection. Left picks Yes and Right picks No, which
    is the side each button is drawn on.
    """
    yes_btn = f"[ {yes_label} ]"
    no_btn = f"[ {no_label} ]"
    buttons_w = len(yes_btn) + 3 + len(no_btn)

    choice = 1  # 0 = Yes, 1 = No
    set_cursor(0)
    win = None
    while True:
        if win is None:
            min_width = max(buttons_w + 4, len(title) + 4)
            lines, width = fit_text(stdscr, message, min_width)
            win = open_dialog(stdscr, title, lines, width, 5)
        h, w = win.getmaxyx()
        yes_attr = pair(colors.MENU_SELECTED) if choice == 0 else curses.A_NORMAL
        no_attr = pair(colors.MENU_SELECTED) if choice == 1 else curses.A_NORMAL
        bx = max(1, (w - buttons_w) // 2)
        put(win, h - 2, bx, yes_btn, yes_attr)
        put(win, h - 2, bx + len(yes_btn) + 3, no_btn, no_attr)
        win.refresh()

        key = read_key(win)
        if key == CTRL_D:
            raise HardExit()
        if key == curses.KEY_RESIZE:
            win = None
            stdscr.erase()
        # Yes is drawn to the left of No, so each arrow picks the button on its
        # own side rather than moving to the other one. A toggle would make a
        # stray or repeated arrow answer by the parity of the presses.
        elif key == curses.KEY_LEFT:
            choice = 0
        elif key == curses.KEY_RIGHT:
            choice = 1
        elif key == ord("\t"):
            choice = 1 - choice
        elif key in (ord("y"), ord("Y")):
            choice = 0
            break
        elif key in (ord("n"), ord("N"), 27):
            choice = 1
            break
        elif key in ENTER_KEYS:
            break

    restore_screen(stdscr)
    set_cursor(1)
    return choice == 0


def input_dialog(
    stdscr: curses.window,
    title: str,
    prompt: str,
    default: str = "",
    secret: bool = False,
) -> str | None:
    """
    Single-line text input dialog.
    Returns the entered string or None if canceled (Esc/Ctrl+D).
    When secret=True the dialog shows an asterisk for each character.
    """
    set_cursor(1)

    buf = list(default)
    cursor = len(buf)
    scroll = 0
    win = None
    while True:
        if win is None:
            inner_w = max(1, min(60, stdscr.getmaxyx()[1] - 6))
            win = open_dialog(
                stdscr, title, wrap_lines(prompt, inner_w), inner_w + 4, 6
            )
            h, w = win.getmaxyx()
            inner_w = max(1, w - 4)
            hint = "Enter: confirm  Esc: cancel"
            put(win, h - 2, 2, hint[:inner_w])

        # The field is under the prompt, on the fourth row from the bottom. A short
        # screen can make the box so low that this row is the top border.
        field_y = max(1, h - 4)
        # The cursor can also be after the last character.
        scroll = scroll_top(scroll, cursor, inner_w, len(buf) + 1)
        display = ("*" * len(buf)) if secret else "".join(buf)
        visible = display[scroll : scroll + inner_w]
        put(win, field_y, 2, visible.ljust(inner_w), pair(colors.MENU_SELECTED))
        try:
            win.move(field_y, 2 + cursor - scroll)
        except curses.error:
            pass
        win.refresh()

        key = read_key(win, wide=True)

        if key == 27:  # Esc
            result = None
            break
        elif key == CTRL_D:
            raise HardExit()
        elif key in ENTER_KEYS:
            result = "".join(buf)
            break
        elif key == curses.KEY_RESIZE:
            win = None
            stdscr.erase()
        elif isinstance(key, str):
            if key.isprintable():
                buf.insert(cursor, key)
                cursor += 1
        elif (moved := edit_buffer(buf, cursor, key)) is not None:
            cursor = moved
        elif 32 <= key < 127:
            buf.insert(cursor, chr(key))
            cursor += 1

    restore_screen(stdscr)
    return result


def new_password_dialog(stdscr: curses.window, title: str, username: str) -> str | None:
    """
    Ask for a new password and its confirmation.

    Returns the password, or None when the user canceled, left it empty,
    it was too short, or the two entries did not match (an error dialog is
    shown for the last two).
    """
    pw1 = input_dialog(
        stdscr,
        title,
        "New password for {u}:".format(u=username),
        secret=True,
    )
    if not pw1:
        return None
    if len(pw1) < MIN_PASSWORD_LEN:
        message_dialog(
            stdscr,
            "Error",
            "Password must be at least {n} characters.".format(n=MIN_PASSWORD_LEN),
        )
        return None
    pw2 = input_dialog(
        stdscr,
        title,
        "Retype password for {u}:".format(u=username),
        secret=True,
    )
    if pw2 is None:
        return None
    if pw1 != pw2:
        message_dialog(stdscr, "Error", "Passwords do not match.")
        return None
    return pw1


def select_dialog(
    stdscr: curses.window, title: str, options: Sequence[str], selected: int = 0
) -> int | None:
    """
    Scrollable list selection dialog.
    Returns the chosen index or None if canceled.
    """
    if not options:
        return None

    hint = "Up/Down Navigate  Enter Select  Esc Cancel"
    max_opt_w = max(map(len, options), default=0)
    set_cursor(0)

    current = selected
    top = 0
    win = None
    while True:
        if win is None:
            sh, sw = stdscr.getmaxyx()
            width = min(max(max_opt_w + 4, len(title) + 4, len(hint) + 4), sw - 4)
            visible_rows = max(1, min(len(options), sh - 6))
            win = open_dialog(stdscr, title, [], width, visible_rows + 4)
            h, w = win.getmaxyx()
            put(win, h - 2, 2, hint[: w - 3])

        top = scroll_top(top, current, visible_rows, len(options))
        label_w = max(0, w - 4)
        for i, option in enumerate(options[top : top + visible_rows]):
            attr = pair(colors.MENU_SELECTED) if top + i == current else curses.A_NORMAL
            put(win, 1 + i, 1, f" {option[:label_w]:<{label_w}} ", attr)
        win.refresh()

        key = read_key(win)
        current = list_key(key, current, len(options))
        if key == curses.KEY_RESIZE:
            win = None
            stdscr.erase()
        elif key in ENTER_KEYS:
            result = current
            break
        elif key in (27, ord("q")):  # Esc
            result = None
            break
        elif isinstance(key, int) and ord("1") <= key <= ord("9"):
            idx = key - ord("1")
            if idx < len(options):
                result = idx
                break

    restore_screen(stdscr)
    set_cursor(1)
    return result
