"""
Unit tests for truenas_tui/tui/system_info.py.
"""

from unittest.mock import MagicMock, patch

from truenas_tui.tui.system_info import draw_system_info, fmt_bytes, fmt_load


def test_uptime_has_no_microseconds():
    stdscr = MagicMock()
    with patch("truenas_tui.tui.system_info.pair", return_value=0):
        draw_system_info(stdscr, {"uptime": "1 day, 2:03:04.576720"}, 0, 20, 0, 100)
    assert "1 day, 2:03:04" in [c.args[2] for c in stdscr.addstr.call_args_list]


def test_fmt_bytes_gib():
    # 1 GiB = 1073741824 bytes
    assert fmt_bytes(1073741824) == "1.0 GiB"


def test_fmt_bytes_64_gib():
    assert fmt_bytes(64 * 1024**3) == "64.0 GiB"


def test_fmt_bytes_partial():
    # 512 MiB = 0.5 GiB
    assert fmt_bytes(512 * 1024**2) == "0.5 GiB"


def test_fmt_load_three_values():
    result = fmt_load([0.1, 0.5, 1.2])
    assert "0.10" in result
    assert "0.50" in result
    assert "1.20" in result


def test_fmt_load_single_value():
    result = fmt_load([0.25])
    assert "0.25" in result


def test_fmt_load_empty():
    # Should not raise with empty list (slices to empty)
    result = fmt_load([])
    assert result == ""
