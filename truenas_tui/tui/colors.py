"""Curses color pair definitions and multi-theme support."""

import curses

__all__ = (
    "BORDER",
    "DIM",
    "ERROR",
    "HEADER",
    "HIGH_CONTRAST_REVERSE",
    "MENU_NORMAL",
    "MENU_SELECTED",
    "SUCCESS",
    "TITLE",
    "WARNING",
    "active_theme",
    "has_colors",
    "init_colors",
    "pair",
)


HEADER = 1
MENU_NORMAL = 2
MENU_SELECTED = 3
BORDER = 4
WARNING = 5
ERROR = 6
SUCCESS = 7
DIM = 8
TITLE = 9

active_theme: str = "default"
has_colors = False

# Pairs that get A_REVERSE injected in high_contrast mode
HIGH_CONTRAST_REVERSE = frozenset({HEADER, MENU_SELECTED, ERROR})


def init_colors(theme: str = "default") -> None:
    """Initialise curses color pairs. Safe to call multiple times (live reload)."""
    global active_theme, has_colors

    try:
        curses.start_color()
        curses.use_default_colors()
    except curses.error:
        # The terminal has no colours, such as vt220 on the serial console. The
        # high contrast theme needs no colours. It uses reverse video.
        has_colors = False
        active_theme = "high_contrast"
        return
    has_colors = True

    W = curses.COLOR_WHITE
    CY = curses.COLOR_CYAN
    BK = curses.COLOR_BLACK
    R = curses.COLOR_RED
    G = curses.COLOR_GREEN
    Y = curses.COLOR_YELLOW

    high_contrast = []
    for pair_id in range(HEADER, TITLE + 1):
        high_contrast.append((pair_id, -1, -1))
    palettes = {
        # The terminal colours, which are white on black on the console, with a
        # teal highlight. Only errors have their own colour.
        "default": [
            (HEADER, BK, CY),
            (MENU_NORMAL, -1, -1),
            (MENU_SELECTED, BK, CY),
            (BORDER, -1, -1),
            (WARNING, -1, -1),
            (ERROR, W, R),
            (SUCCESS, -1, -1),
            (TITLE, -1, -1),
        ],
        "dark": [
            (HEADER, G, BK),
            (MENU_NORMAL, -1, -1),
            (MENU_SELECTED, BK, G),
            (BORDER, G, -1),
            (WARNING, Y, -1),
            (ERROR, W, R),
            (SUCCESS, G, -1),
            (TITLE, G, -1),
        ],
        # All pairs use terminal defaults; pair() injects A_REVERSE for
        # HEADER, MENU_SELECTED, ERROR via HIGH_CONTRAST_REVERSE.
        "high_contrast": high_contrast,
    }
    active_theme = theme if theme in palettes else "default"
    for pair_id, fg, bg in palettes[active_theme]:
        curses.init_pair(pair_id, fg, bg)


def pair(color_id: int) -> int:
    """Return the curses attribute for color_id, including theme-specific adjustments."""
    if color_id == DIM:
        # Black or dim text is hard to read on the black background of the console.
        return 0
    attr = curses.color_pair(color_id) if has_colors else 0
    if active_theme == "high_contrast" and color_id in HIGH_CONTRAST_REVERSE:
        attr |= curses.A_REVERSE
    return attr
