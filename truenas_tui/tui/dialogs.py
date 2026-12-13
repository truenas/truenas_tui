"""
Generic curses dialog helpers.

All dialogs are modal overlays drawn in the centre of the screen.
They save/restore the underlying screen content automatically.
"""

from collections.abc import Sequence
import curses
import math
import textwrap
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
    "input_dialog",
    "message_dialog",
    "new_password_dialog",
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
    """Create a centered window overlay."""
    sh, sw = stdscr.getmaxyx()
    y = max(0, (sh - height) // 2)
    x = max(0, (sw - width) // 2)
    height = min(height, sh)
    width = min(width, sw)
    win = curses.newwin(height, width, y, x)
    # Without keypad mode an arrow key reads as Esc, and Esc closes the dialog.
    win.keypad(True)
    return win


def restore_screen(stdscr: curses.window) -> None:
    """Draw the screen under a dialog again."""
    stdscr.touchwin()
    stdscr.refresh()


def draw_title(stdscr: curses.window, title: str) -> None:
    """Draw title in the centre of the first line, and a rule on the second line."""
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
    sh, sw = stdscr.getmaxyx()
    # Wrap the long lines, and drop the lines that do not fit on the screen.
    lines: list[str] = []
    for line in message.splitlines():
        lines.extend(textwrap.wrap(line, max(1, sw - 4)) or [""])
    del lines[max(1, sh - 5) :]
    longest = max(map(len, lines), default=0)
    width = min(max(16, longest + 4, len(title) + 4), sw - 2)
    height = len(lines) + 5  # title border + lines + blank + button row + border

    win = center_win(stdscr, height, width)
    draw_box(win, title)

    inner_w = width - 2
    for i, line in enumerate(lines):
        put(win, 1 + i, 1, line[:inner_w])

    set_cursor(0)
    win.timeout(1000 if timeout_secs else -1)  # tick once a second for the countdown
    # A key that is not a dismiss key ends the wait of getch(), so the time that is
    # left comes from the clock rather than from the number of ticks. Without that,
    # a key that repeats faster than once a second keeps the dialog on the screen.
    end = time.monotonic() + timeout_secs
    while True:
        remaining = max(0, math.ceil(end - time.monotonic()))
        button = f"[ OK ({remaining}s) ]" if timeout_secs else "[ OK ]"
        put(win, height - 2, 1, " " * inner_w)
        put(
            win,
            height - 2,
            max(1, (width - len(button)) // 2),
            button,
            pair(colors.MENU_SELECTED),
        )
        win.refresh()

        key = win.getch()
        if key == CTRL_D:
            raise HardExit()
        if key in DISMISS_KEYS:
            break
        if timeout_secs and time.monotonic() >= end:
            break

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
    sh, sw = stdscr.getmaxyx()
    # Wrap the long lines, as message_dialog does. A reason that the operator
    # types has no length limit, and the tail of it is where the detail is.
    lines: list[str] = []
    for line in message.splitlines():
        lines.extend(textwrap.wrap(line, max(1, sw - 4)) or [""])
    del lines[max(1, sh - 5) :]
    btn_row = f"[ {yes_label} ]   [ {no_label} ]"
    longest = max(map(len, lines), default=0)
    width = max(len(btn_row) + 4, longest + 4, len(title) + 4)
    width = min(width, sw - 2)
    height = len(lines) + 5

    win = center_win(stdscr, height, width)
    draw_box(win, title)

    inner_w = width - 2
    for i, line in enumerate(lines):
        put(win, 1 + i, 1, line[:inner_w])

    choice = 1  # 0 = Yes, 1 = No
    set_cursor(0)

    while True:
        yes_attr = pair(colors.MENU_SELECTED) if choice == 0 else curses.A_NORMAL
        no_attr = pair(colors.MENU_SELECTED) if choice == 1 else curses.A_NORMAL
        yes_btn = f"[ {yes_label} ]"
        no_btn = f"[ {no_label} ]"
        combined = f"{yes_btn}   {no_btn}"
        bx = max(1, (width - len(combined)) // 2)
        put(win, height - 2, bx, yes_btn, yes_attr)
        put(win, height - 2, bx + len(yes_btn) + 3, no_btn, no_attr)
        win.refresh()

        key = win.getch()
        if key == CTRL_D:
            raise HardExit()
        # Yes is drawn to the left of No, so each arrow picks the button on its
        # own side rather than moving to the other one. A toggle would make a
        # stray or repeated arrow answer by the parity of the presses.
        if key == curses.KEY_LEFT:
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
    Returns the entered string or None if cancelled (Esc/Ctrl+D).
    When secret=True the dialog shows an asterisk for each character.
    """
    inner_w = min(60, stdscr.getmaxyx()[1] - 6)
    width = inner_w + 4
    height = 7
    prompt_lines = prompt.splitlines()
    height += len(prompt_lines) - 1

    win = center_win(stdscr, height, width)
    draw_box(win, title)

    for i, line in enumerate(prompt_lines):
        put(win, 1 + i, 2, line[:inner_w])

    field_y = 1 + len(prompt_lines) + 1
    put(win, field_y, 1, " " * inner_w, pair(colors.MENU_SELECTED))

    hint = "Enter: confirm  Esc: cancel"
    put(win, height - 2, 2, hint[:inner_w])

    set_cursor(1)

    buf = list(default)
    cursor = len(buf)
    scroll = 0

    while True:
        display = ("*" * len(buf)) if secret else "".join(buf)
        visible = display[scroll : scroll + inner_w]
        try:
            win.addstr(
                field_y,
                1,
                visible.ljust(inner_w),
                pair(colors.MENU_SELECTED),
            )
            cx = 1 + (cursor - scroll)
            win.move(field_y, cx)
        except curses.error:
            pass
        win.refresh()

        key = read_key(win)

        if key == 27:  # Esc
            result = None
            break
        elif key == CTRL_D:
            raise HardExit()
        elif key in ENTER_KEYS:
            result = "".join(buf)
            break
        elif isinstance(key, str):
            if key.isprintable():
                buf.insert(cursor, key)
                cursor += 1
        elif (moved := edit_buffer(buf, cursor, key)) is not None:
            cursor = moved
        elif 32 <= key < 127:
            buf.insert(cursor, chr(key))
            cursor += 1

        if cursor - scroll >= inner_w:
            scroll = cursor - inner_w + 1
        elif cursor < scroll:
            scroll = cursor

    restore_screen(stdscr)
    return result


def new_password_dialog(stdscr: curses.window, title: str, username: str) -> str | None:
    """
    Ask for a new password and its confirmation.

    Returns the password, or None when the user cancelled, left it empty,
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
    Returns the chosen index or None if cancelled.
    """
    if not options:
        return None

    sh, sw = stdscr.getmaxyx()
    max_opt_w = max(map(len, options), default=0)

    hint = "Up/Down Navigate  Enter Select  Esc Cancel"
    width = min(max(max_opt_w + 4, len(title) + 4, len(hint) + 4), sw - 4)
    visible_rows = min(len(options), sh - 6)
    height = visible_rows + 4
    win = center_win(stdscr, height, width)
    draw_box(win, title)
    put(win, height - 2, 2, hint[: width - 3])

    set_cursor(0)

    current = selected
    top = 0

    while True:
        top = scroll_top(top, current, visible_rows)
        inner_w = width - 2
        for i in range(visible_rows):
            idx = top + i
            if idx >= len(options):
                break
            label = options[idx][: inner_w - 2]
            attr = pair(colors.MENU_SELECTED) if idx == current else curses.A_NORMAL
            put(win, 1 + i, 1, f" {label:<{inner_w - 2}} ", attr)
        win.refresh()

        key = win.getch()
        current = list_key(key, current, len(options))
        if key in ENTER_KEYS:
            result = current
            break
        elif key in (27, ord("q")):  # Esc
            result = None
            break
        elif ord("1") <= key <= ord("9"):
            idx = key - ord("1")
            if idx < len(options):
                result = idx
                break

    restore_screen(stdscr)
    set_cursor(1)
    return result
