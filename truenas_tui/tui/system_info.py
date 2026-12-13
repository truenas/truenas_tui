"""
The system information table in the right pane of the main view.
"""

import curses
import textwrap
from typing import Any

from . import colors, put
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

    title = " System Information "
    put(stdscr, top, left + 1, title[:content_w], pair(colors.TITLE) | curses.A_BOLD)

    rows = [
        ("Version", si.get("version", "")),
        ("Hostname", si.get("hostname", "")),
        ("", ""),
        ("Product", si.get("system_product") or ""),
        ("Serial", si.get("system_serial") or ""),
        ("Manufacturer", si.get("system_manufacturer") or ""),
        ("", ""),
        (
            "CPU",
            f"{si.get('model', '')}  "
            f"({si.get('physical_cores', '')} cores / "
            f"{si.get('cores', '')} threads)",
        ),
        (
            "Memory",
            (fmt_bytes(si["physmem"]) + ("  ECC" if si.get("ecc_memory") else ""))
            if si.get("physmem")
            else "",
        ),
        ("", ""),
        ("Uptime", si.get("uptime", "").split(".")[0]),  # Remove the microseconds.
        (
            "Load Average",
            fmt_load(si["loadavg"]) if si.get("loadavg") else "",
        ),
        ("Timezone", si.get("timezone", "")),
    ]

    label_w = max(len(label) for label, _ in rows) + 1

    value_w = max(1, content_w - label_w - 1)
    row_y = top + 1
    for number, (label, value) in enumerate(rows):
        if row_y > bottom:
            break
        if not label:
            row_y += 1
            continue
        put(stdscr, row_y, col, f"{label:<{label_w}}", curses.A_BOLD)
        # A value that does not fit goes on the rows below it, because the core
        # counts and a long serial number are off the end of a narrow pane. The
        # rows that follow keep a line each, and so does the hint, because a
        # row that is not there reads as a value the system does not have.
        spare = bottom - row_y - (len(rows) - number - 1)
        parts = textwrap.wrap(value, value_w) or [""]
        for part in parts[: max(1, spare)]:
            if row_y > bottom:
                break
            put(stdscr, row_y, col + label_w + 1, part)
            row_y += 1

    hint = f"Refreshes every {INFO_REFRESH_SECS}s"
    if row_y <= bottom:
        put(stdscr, bottom, col, hint[:content_w])
