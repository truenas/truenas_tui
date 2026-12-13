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


def test_the_core_counts_show_in_the_narrow_pane_of_the_legacy_menu():
    """The legacy divider leaves 23 columns, and the CPU row promises the counts."""
    stdscr = MagicMock()
    si = {
        "model": "Intel(R) Xeon(R) E-2136",
        "physical_cores": 6,
        "cores": 12,
    }
    with patch("truenas_tui.tui.system_info.pair", return_value=0):
        draw_system_info(stdscr, si, 2, 22, 41, 80)
    shown = "".join(c.args[2] for c in stdscr.addstr.call_args_list)
    assert "6 cores" in shown
    assert "12 threads" in shown


def test_a_value_that_does_not_fit_stays_inside_the_pane():
    stdscr = MagicMock()
    with patch("truenas_tui.tui.system_info.pair", return_value=0):
        draw_system_info(stdscr, {"timezone": "A" * 200}, 2, 22, 41, 80)
    widths = [len(c.args[2]) for c in stdscr.addstr.call_args_list]
    assert max(widths) <= 80 - 41 - 2


def test_the_memory_row_says_ECC_only_for_memory_that_is_ECC():
    """A machine without ECC memory must not be told that it has it."""
    for ecc, expected in ((False, False), (True, True)):
        stdscr = MagicMock()
        si = {"physmem": 64 * 1024**3, "ecc_memory": ecc}
        with patch("truenas_tui.tui.system_info.pair", return_value=0):
            draw_system_info(stdscr, si, 2, 22, 0, 80)
        shown = "".join(c.args[2] for c in stdscr.addstr.call_args_list)
        assert ("ECC" in shown) is expected
        assert "64.0 GiB" in shown
