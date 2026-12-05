"""Curses color pair definitions and multi-theme support."""

import curses

HEADER = 1
MENU_NORMAL = 2
MENU_SELECTED = 3
BORDER = 4
WARNING = 5
ERROR = 6
SUCCESS = 7
DIM = 8
TITLE = 9

_active_theme: str = "default"
_has_colors = False

# Pairs that get A_REVERSE injected in high_contrast mode
_HIGH_CONTRAST_REVERSE = frozenset({HEADER, MENU_SELECTED, ERROR})


def init_colors(theme: str = "default") -> None:
    """Initialise curses color pairs. Safe to call multiple times (live reload)."""
    global _active_theme, _has_colors

    try:
        curses.start_color()
        curses.use_default_colors()
    except curses.error:
        # The terminal has no colours, such as vt220 on the serial console. The
        # high contrast theme needs no colours. It uses reverse video.
        _has_colors = False
        _active_theme = "high_contrast"
        return
    _has_colors = True

    W = curses.COLOR_WHITE
    BL = curses.COLOR_BLUE
    CY = curses.COLOR_CYAN
    BK = curses.COLOR_BLACK
    R = curses.COLOR_RED
    G = curses.COLOR_GREEN
    Y = curses.COLOR_YELLOW

    high_contrast = []
    for pair_id in range(HEADER, TITLE + 1):
        high_contrast.append((pair_id, -1, -1))
    palettes = {
        "default": [
            (HEADER, W, BL),
            (MENU_NORMAL, -1, -1),
            (MENU_SELECTED, BK, CY),
            (BORDER, BL, -1),
            (WARNING, R, -1),
            (ERROR, W, R),
            (SUCCESS, G, -1),
            (DIM, BK, -1),
            (TITLE, W, -1),
        ],
        "dark": [
            (HEADER, G, BK),
            (MENU_NORMAL, -1, -1),
            (MENU_SELECTED, BK, G),
            (BORDER, G, -1),
            (WARNING, Y, -1),
            (ERROR, W, R),
            (SUCCESS, G, -1),
            (DIM, BK, -1),
            (TITLE, G, -1),
        ],
        # All pairs use terminal defaults; pair() injects A_REVERSE for
        # HEADER, MENU_SELECTED, ERROR via _HIGH_CONTRAST_REVERSE.
        "high_contrast": high_contrast,
    }
    _active_theme = theme if theme in palettes else "default"
    for pair_id, fg, bg in palettes[_active_theme]:
        curses.init_pair(pair_id, fg, bg)


def pair(color_id: int) -> int:
    """Return the curses attribute for color_id, including theme-specific adjustments."""
    attr = curses.color_pair(color_id) if _has_colors else 0
    if _active_theme == "high_contrast" and color_id in _HIGH_CONTRAST_REVERSE:
        attr |= curses.A_REVERSE
    return attr
