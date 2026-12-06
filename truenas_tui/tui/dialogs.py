"""
Generic curses dialog helpers.

All dialogs are modal overlays drawn in the centre of the screen.
They save/restore the underlying screen content automatically.
"""

from collections.abc import Sequence
import curses

from truenas_tui.localization import TRANSLATE

from . import (
    CTRL_D,
    ENTER_KEYS,
    HardExit,
    colors,
    edit_buffer,
    format_error,
    put,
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
    "save_screen",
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
    # Clamp to screen
    height = min(height, sh)
    width = min(width, sw)
    win = curses.newwin(height, width, y, x)
    return win


def save_screen(stdscr: curses.window) -> curses.window | None:
    """Snapshot the screen state for later restoration.

    dupwin() is not available on all Python/curses builds (notably Python 3.13
    on some platforms).  Falls back to None; callers must handle None.
    """
    try:
        # typeshed does not declare dupwin, so the call is only checked at runtime.
        saved: curses.window = stdscr.dupwin()  # type: ignore[attr-defined]
    except AttributeError:
        return None
    return saved


def restore_screen(stdscr: curses.window, saved: curses.window | None) -> None:
    """Restore the screen state captured by save_screen()."""
    if saved is not None:
        stdscr.overlay(saved)
    else:
        stdscr.touchwin()
    stdscr.refresh()


def draw_title(stdscr: curses.window, title: str) -> None:
    """Draw title in the centre of the first line, and a rule on the second line."""
    sw = stdscr.getmaxyx()[1]
    text = f"  {title}  "
    attr = pair(colors.HEADER) | curses.A_BOLD
    put(stdscr, 0, max(0, (sw - len(text)) // 2), text, attr)
    put(stdscr, 1, 0, "─" * sw, pair(colors.BORDER))


def message_dialog(
    stdscr: curses.window, title: str, message: str, timeout_secs: int = 0
) -> None:
    """Show a message box.  Returns when the user presses Enter/Space/Esc/q.

    timeout_secs: if > 0 the dialog auto-dismisses after that many seconds.
    Used for sensitive output (e.g. one-time passwords) that should not linger.
    """
    lines = message.splitlines()
    longest = 0
    for ln in lines:
        if len(ln) > longest:
            longest = len(ln)
    width = max(16, longest + 4, len(title) + 4)
    width = min(width, stdscr.getmaxyx()[1] - 2)
    height = len(lines) + 5  # title border + lines + blank + button row + border

    saved = save_screen(stdscr)
    win = center_win(stdscr, height, width)
    draw_box(win, title)

    inner_w = width - 2
    for i, line in enumerate(lines):
        put(win, 1 + i, 1, line[:inner_w])

    set_cursor(0)
    win.timeout(1000 if timeout_secs else -1)  # tick once a second for the countdown
    remaining = timeout_secs
    while True:
        button = f"[ OK ({remaining}s) ]" if timeout_secs else "[ OK ]"
        put(win, height - 2, 1, " " * inner_w)
        put(
            win,
            height - 2,
            max(1, (width - len(button)) // 2),
            button,
            pair(colors.MENU_SELECTED) | curses.A_BOLD,
        )
        win.refresh()

        key = win.getch()
        if key == CTRL_D:
            raise HardExit()
        if key in DISMISS_KEYS:
            break
        if key == -1:  # timeout tick
            remaining -= 1
            if remaining <= 0:
                break

    restore_screen(stdscr, saved)
    set_cursor(1)


def error_dialog(stdscr: curses.window, error: Exception, prefix: str = "") -> None:
    """Show prefix and the first line of error in a message dialog."""
    message_dialog(stdscr, TRANSLATE("Error"), prefix + format_error(error))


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
    Left/Right arrows or y/n switch selection; Enter confirms.
    """
    lines = message.splitlines()
    btn_row = f"[ {yes_label} ]   [ {no_label} ]"
    longest = 0
    for ln in lines:
        if len(ln) > longest:
            longest = len(ln)
    width = max(len(btn_row) + 4, longest + 4, len(title) + 4)
    width = min(width, stdscr.getmaxyx()[1] - 2)
    height = len(lines) + 5

    saved = save_screen(stdscr)
    win = center_win(stdscr, height, width)
    draw_box(win, title)

    inner_w = width - 2
    for i, line in enumerate(lines):
        put(win, 1 + i, 1, line[:inner_w])

    choice = 0  # 0 = Yes, 1 = No
    set_cursor(0)

    while True:
        yes_attr = (
            pair(colors.MENU_SELECTED) | curses.A_BOLD
            if choice == 0
            else curses.A_NORMAL
        )
        no_attr = (
            pair(colors.MENU_SELECTED) | curses.A_BOLD
            if choice == 1
            else curses.A_NORMAL
        )
        yes_btn = f"[ {TRANSLATE(yes_label)} ]"
        no_btn = f"[ {TRANSLATE(no_label)} ]"
        combined = f"{yes_btn}   {no_btn}"
        bx = max(1, (width - len(combined)) // 2)
        put(win, height - 2, bx, yes_btn, yes_attr)
        put(win, height - 2, bx + len(yes_btn) + 3, no_btn, no_attr)
        win.refresh()

        key = win.getch()
        if key == CTRL_D:
            raise HardExit()
        if key in (curses.KEY_LEFT, curses.KEY_RIGHT, ord("\t")):
            choice = 1 - choice
        elif key in (ord("y"), ord("Y")):
            choice = 0
            break
        elif key in (ord("n"), ord("N"), 27):
            choice = 1
            break
        elif key in ENTER_KEYS:
            break

    restore_screen(stdscr, saved)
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

    When secret=True only printable ASCII (0x20–0x7e) is accepted, preventing
    latin-1 high-bytes from being silently embedded in passwords.
    """
    inner_w = min(60, stdscr.getmaxyx()[1] - 6)
    width = inner_w + 4
    height = 7
    prompt_lines = prompt.splitlines()
    height += len(prompt_lines) - 1

    saved = save_screen(stdscr)
    win = center_win(stdscr, height, width)
    draw_box(win, title)

    for i, line in enumerate(prompt_lines):
        put(win, 1 + i, 2, line[:inner_w])

    field_y = 1 + len(prompt_lines) + 1
    put(win, field_y, 1, " " * inner_w, pair(colors.MENU_SELECTED))

    hint = TRANSLATE("Enter: confirm  Esc: cancel")
    put(win, height - 2, 2, hint[:inner_w], pair(colors.DIM))

    set_cursor(1)
    win.keypad(True)

    buf = list(default)
    cursor = len(buf)
    scroll = 0

    while True:
        # Draw field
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

        key = win.getch()

        if key == 27:  # Esc – cancel
            result = None
            break
        elif key == CTRL_D:
            raise HardExit()
        elif key in ENTER_KEYS:
            result = "".join(buf)
            break
        elif (moved := edit_buffer(buf, cursor, key)) is not None:
            cursor = moved
        elif secret and 32 <= key <= 126:
            # Secret fields: ASCII printable only (0x20–0x7e)
            buf.insert(cursor, chr(key))
            cursor += 1
        elif not secret and 32 <= key < 256:
            buf.insert(cursor, chr(key))
            cursor += 1

        # Update scroll
        if cursor - scroll >= inner_w:
            scroll = cursor - inner_w + 1
        elif cursor < scroll:
            scroll = cursor

    restore_screen(stdscr, saved)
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
        TRANSLATE("New password for {u}:").format(u=username),
        secret=True,
    )
    if not pw1:
        return None
    if len(pw1) < MIN_PASSWORD_LEN:
        message_dialog(
            stdscr,
            TRANSLATE("Error"),
            TRANSLATE("Password must be at least {n} characters.").format(
                n=MIN_PASSWORD_LEN
            ),
        )
        return None
    pw2 = input_dialog(
        stdscr,
        title,
        TRANSLATE("Retype password for {u}:").format(u=username),
        secret=True,
    )
    if pw2 is None:
        return None
    if pw1 != pw2:
        message_dialog(stdscr, TRANSLATE("Error"), TRANSLATE("Passwords do not match."))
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
    max_opt_w = 0
    for o in options:
        if len(o) > max_opt_w:
            max_opt_w = len(o)

    saved = save_screen(stdscr)

    width = min(max(max_opt_w + 4, len(title) + 4, 30), sw - 4)
    visible_rows = min(len(options), sh - 6)
    height = visible_rows + 4
    win = center_win(stdscr, height, width)
    draw_box(win, title)

    hint = TRANSLATE("↑↓ Navigate  Enter Select  Esc Cancel")
    put(win, height - 2, 2, hint[: width - 3], pair(colors.DIM))

    set_cursor(0)
    win.keypad(True)

    current = selected
    scroll_top = 0

    while True:
        # Keep current visible
        if current < scroll_top:
            scroll_top = current
        elif current >= scroll_top + visible_rows:
            scroll_top = current - visible_rows + 1

        inner_w = width - 2
        for i in range(visible_rows):
            idx = scroll_top + i
            if idx >= len(options):
                break
            label = options[idx][: inner_w - 2]
            attr = (
                pair(colors.MENU_SELECTED) | curses.A_BOLD
                if idx == current
                else curses.A_NORMAL
            )
            put(win, 1 + i, 1, f" {label:<{inner_w - 2}} ", attr)
        win.refresh()

        key = win.getch()
        if key == CTRL_D:
            raise HardExit()
        if key == curses.KEY_UP:
            current = max(0, current - 1)
        elif key == curses.KEY_DOWN:
            current = min(len(options) - 1, current + 1)
        elif key in ENTER_KEYS:
            result = current
            break
        elif key in (27, ord("q")):  # Esc / q
            result = None
            break
        elif ord("1") <= key <= ord("9"):
            idx = key - ord("1")
            if idx < len(options):
                result = idx
                break

    restore_screen(stdscr, saved)
    set_cursor(1)
    return result
