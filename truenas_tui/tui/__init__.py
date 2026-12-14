from collections.abc import Callable
import curses
import os
import signal
import textwrap
from types import FrameType

from . import colors

__all__ = (
    "CTRL_D",
    "ENTER_KEYS",
    "ESCAPE_DELAY",
    "IGNORED_KEY",
    "HardExit",
    "clip",
    "colors",
    "edit_buffer",
    "format_error",
    "get_key",
    "hline",
    "list_key",
    "put",
    "read_key",
    "scroll_top",
    "set_cursor",
    "set_signal_handler",
    "update_size",
    "wrap_lines",
)

CTRL_D = 4
ENTER_KEYS = (ord("\n"), ord("\r"), curses.KEY_ENTER)
# The time in milliseconds that curses waits for the next character of an escape
# sequence. The default of 1000 makes the Esc key slow to close a dialog.
ESCAPE_DELAY = 25
# read_key returns this for input that does nothing, such as an unknown escape
# sequence. getch never returns it.
IGNORED_KEY = -2


class HardExit(BaseException):
    """
    Raised when Ctrl+D is pressed anywhere in the TUI.

    Using BaseException (not Exception) means it propagates through all
    plugin/dialog call stacks without being caught by broad
    `except Exception:` handlers, and curses.wrapper's finally: block
    still restores the terminal before it surfaces in main().
    """


def format_error(exc: Exception) -> str:
    """
    Return the message of exc for a dialog, with no blank lines, or the name of its
    class when it has no message. ValidationErrors has a line for each error.
    """
    lines = []
    for line in str(exc).splitlines():
        if line.strip():
            lines.append(line.strip())
    return "\n".join(lines) or type(exc).__name__


def set_cursor(visibility: int) -> None:
    """
    Hide (0) or show (1) the cursor. Some terminals cannot, such as vt220 on the
    serial console, so ignore the error there.
    """
    try:
        curses.curs_set(visibility)
    except curses.error:
        pass


def set_signal_handler(
    signum: int, handler: Callable[[int, FrameType | None], object]
) -> None:
    """Call handler for the signal. A getch() that waits for a key continues after it."""
    signal.signal(signum, handler)
    # Without this, getch() stops at the signal and returns -1.
    signal.siginterrupt(signum, False)


def get_key(win: curses.window, wide: bool = False) -> int | str:
    """
    Read a key with getch(). With wide=True, read it with get_wch() and return a
    character that is not ASCII as a str, which getch() returns one byte at a time.
    """
    if not wide:
        return win.getch()
    try:
        key = win.get_wch()
    except curses.error:
        return -1  # No key, as from getch().
    if isinstance(key, str) and key.isascii():
        return ord(key)
    return key


def put(win: curses.window, y: int, x: int, text: str, *attr: int) -> None:
    """Write text with win.addstr and ignore the error when the text does not fit."""
    try:
        win.addstr(y, x, text, *attr)
    except curses.error:
        pass


def hline(win: curses.window, y: int, x: int, n: int, attr: int = 0) -> None:
    """Draw a line of n characters with win.hline and ignore the error when it does not fit."""
    if n > 0:
        try:
            win.hline(y, x, curses.ACS_HLINE | attr, n)
        except curses.error:
            pass


def clip(text: str, width: int) -> str:
    """Cut text to width, and end it with ... when it is longer than width."""
    if len(text) <= width:
        return text
    if width <= 3:
        return text[: max(0, width)]
    return text[: width - 3] + "..."


def wrap_lines(text: str, width: int) -> list[str]:
    """Wrap each line of text that is longer than width."""
    lines: list[str] = []
    for line in text.splitlines():
        if len(line) > width:
            lines.extend(textwrap.wrap(line, max(1, width)))
        else:
            lines.append(line)
    return lines


def update_size() -> bool:
    """
    Give curses the size of the terminal when it changed, and return True when it
    changed. curses then also queues KEY_RESIZE.
    """
    try:
        size = os.get_terminal_size()
        # A serial console has the size 0x0. curses then keeps the size from terminfo.
        if size.lines <= 0 or size.columns <= 0:
            return False
        if not curses.is_term_resized(size.lines, size.columns):
            return False
        curses.resizeterm(size.lines, size.columns)
    except (OSError, curses.error):
        return False
    return True


def read_key(win: curses.window, delay: int = -1, wide: bool = False) -> int | str:
    """
    Return the next key from win as get_key does. delay is the time in milliseconds
    that win waits for a key, as set with win.timeout().

    After a resize, read_key returns KEY_RESIZE. An escape sequence that terminfo does
    not know, such as Home in PuTTY, does nothing and does not act as Esc. Its
    characters must arrive less than ESCAPE_DELAY milliseconds apart.

    Use wide=True where the user types text. Elsewhere, read bytes. On a window with a
    time limit, get_wch() gives -1 both for no key and for a character that is not
    complete or not valid, and MainView takes -1 with input as a closed terminal. On a
    window without a time limit, get_wch() waits until the character is complete, so
    a byte such as 0xff stops each key after it.
    """
    # The SIGWINCH handler of MainView replaces the handler of curses. The new size
    # goes to curses here, between two draws, because the signal handler can run
    # while a view draws. A resize also stops the wait for a key with -1.
    update_size()
    key = get_key(win, wide)
    if key == -1 and update_size():
        key = get_key(win, wide)
    if key != 27:
        return key
    # For an unknown sequence, curses gives Esc and keeps the other characters. On a
    # serial line the other characters can arrive later, so wait a little for them.
    # Also wait for the first one, because curses gives Esc when its own escape delay
    # is over, and the rest of the sequence can still be on the way then.
    win.timeout(ESCAPE_DELAY)
    try:
        follow = get_key(win, wide)
        if follow == ord("["):
            ch = get_key(win, wide)
            if ch == ord("["):
                # F1 to F5 in the linux terminfo entry, such as ESC [ [ A.
                get_key(win, wide)
                return IGNORED_KEY
            # A CSI sequence ends with a character from @ to ~.
            while ch != -1 and not (isinstance(ch, int) and 0x40 <= ch <= 0x7E):
                ch = get_key(win, wide)
            return IGNORED_KEY
        if follow == ord("O"):
            # An SS3 sequence ends with one character. Parameters, such as the 2 in
            # ESC O 2 P, can come before it.
            ch = get_key(win, wide)
            while isinstance(ch, int) and 0x30 <= ch <= 0x3F:
                ch = get_key(win, wide)
            return IGNORED_KEY
        # Esc and then a key that the user typed quickly, which is not lost.
        if isinstance(follow, str):
            curses.unget_wch(follow)
        elif follow != -1:
            curses.ungetch(follow)
        return 27
    finally:
        win.timeout(delay)


def edit_buffer(buf: list[str], cursor: int, key: int) -> int | None:
    """
    Apply an editing key that moves the cursor or deletes text in buf, and return the
    new cursor position. Return None when key is not an editing key.
    """
    if key in (curses.KEY_BACKSPACE, 127, 8):
        if cursor > 0:
            del buf[cursor - 1]
            cursor -= 1
    elif key == curses.KEY_DC:
        if cursor < len(buf):
            del buf[cursor]
    elif key == curses.KEY_LEFT:
        cursor = max(0, cursor - 1)
    elif key == curses.KEY_RIGHT:
        cursor = min(len(buf), cursor + 1)
    elif key in (curses.KEY_HOME, 1):  # Ctrl+A
        cursor = 0
    elif key in (curses.KEY_END, 5):  # Ctrl+E
        cursor = len(buf)
    elif key == 21:  # Ctrl+U clears the text.
        buf.clear()
        cursor = 0
    else:
        return None
    return cursor


def scroll_top(top: int, selected: int, rows: int, count: int) -> int:
    """
    Return the first item to draw in a list that shows rows of its count items, so
    that the selected item shows. top is the first item that the list showed before.
    """
    top = max(min(top, selected), selected - rows + 1, 0)
    # After the screen grows, the list shows more rows. Move it up, so that no row
    # stays empty while an item above the screen is hidden.
    return min(top, max(0, count - rows))


def list_key(key: int | str, selected: int, count: int) -> int:
    """Handle Ctrl+D, Up and Down in a list of count items and return the selection."""
    if key == CTRL_D:
        raise HardExit()
    if key == curses.KEY_UP:
        return max(0, selected - 1)
    if key == curses.KEY_DOWN:
        return min(max(0, count - 1), selected + 1)
    return selected
