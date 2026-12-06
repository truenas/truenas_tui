"""
The system information table in the right pane of the main view.
"""

import curses
from typing import Any

from truenas_tui.localization import TRANSLATE

from . import colors
from .colors import pair

__all__ = ("INFO_REFRESH_SECS", "draw_system_info", "fmt_bytes", "fmt_load")


INFO_REFRESH_SECS = 10


def fmt_bytes(n: int) -> str:
    return f"{n / (1024**3):.1f} GiB"


def fmt_load(loadavg: list[float]) -> str:
    return "  ".join(f"{v:.2f}" for v in loadavg[:3])


def draw_system_info(
    stdscr: curses.window, si: dict[str, Any], top: int, bottom: int, left: int, sw: int
) -> None:
    """Draw system.info as a table in the right content pane."""
    content_w = sw - left - 2
    col = left + 2

    title = f" {TRANSLATE('System Information')} "
    try:
        stdscr.addstr(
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
            (fmt_bytes(si["physmem"]) + ("  ECC" if si.get("ecc_memory") else ""))
            if si.get("physmem")
            else "",
        ),
        ("", ""),
        (TRANSLATE("Uptime"), si.get("uptime", "")),
        (
            TRANSLATE("Load Average"),
            fmt_load(si["loadavg"]) if si.get("loadavg") else "",
        ),
        (TRANSLATE("Timezone"), si.get("timezone", "")),
    ]

    label_w = max(len(label) for label, _ in rows) + 1

    row_y = top + 1
    for label, value in rows:
        if row_y > bottom:
            break
        if not label:
            row_y += 1
            continue
        try:
            stdscr.addstr(row_y, col, f"{label:<{label_w}}", curses.A_BOLD)
            stdscr.addstr(row_y, col + label_w + 1, value[: content_w - label_w - 1])
        except curses.error:
            pass
        row_y += 1

    # Refresh hint at bottom of pane
    hint = TRANSLATE("Auto-refreshes every {n}s  [r] force refresh").format(
        n=INFO_REFRESH_SECS
    )
    if row_y + 1 <= bottom:
        try:
            stdscr.addstr(bottom, col, hint[:content_w], pair(colors.DIM))
        except curses.error:
            pass
