from collections.abc import Callable
import curses
import signal
from types import FrameType

__all__ = (
    "CTRL_D",
    "ENTER_KEYS",
    "HardExit",
    "edit_buffer",
    "format_error",
    "list_key",
    "put",
    "read_key",
    "set_cursor",
    "set_signal_handler",
)

CTRL_D = 4
ENTER_KEYS = (ord("\n"), ord("\r"), curses.KEY_ENTER)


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
    Return a user-facing error string from an exception.

    Uses only the first non-empty line of the message so tracebacks and
    internal detail do not reach dialog boxes, capped at 200 characters.
    """
    msg = ""
    for line in str(exc).splitlines():
        if line.strip():
            msg = line.strip()
            break
    if len(msg) > 200:
        msg = msg[:197] + "..."
    return msg or type(exc).__name__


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
    # Without this, getch() returns -1 at the signal, and a dialog closes.
    signal.siginterrupt(signum, False)


def read_key(win: curses.window) -> int | str:
    """
    Read a key as getch() does, but return a character that is not ASCII as a str.

    getch() returns such a character one byte at a time.
    """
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


def list_key(key: int, selected: int, count: int) -> int:
    """Handle Ctrl+D, Up and Down in a list of count items and return the selection."""
    if key == CTRL_D:
        raise HardExit()
    if key == curses.KEY_UP:
        return max(0, selected - 1)
    if key == curses.KEY_DOWN:
        return min(max(0, count - 1), selected + 1)
    return selected
