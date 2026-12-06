"""
Unit tests for truenas_tui/tui/system_info.py.
"""

from truenas_tui.tui.system_info import _fmt_bytes, _fmt_load


def test_fmt_bytes_gib():
    # 1 GiB = 1073741824 bytes
    assert _fmt_bytes(1073741824) == "1.0 GiB"


def test_fmt_bytes_64_gib():
    assert _fmt_bytes(64 * 1024**3) == "64.0 GiB"


def test_fmt_bytes_partial():
    # 512 MiB = 0.5 GiB
    assert _fmt_bytes(512 * 1024**2) == "0.5 GiB"


def test_fmt_load_three_values():
    result = _fmt_load([0.1, 0.5, 1.2])
    assert "0.10" in result
    assert "0.50" in result
    assert "1.20" in result


def test_fmt_load_single_value():
    result = _fmt_load([0.25])
    assert "0.25" in result


def test_fmt_load_empty():
    # Should not raise with empty list (slices to empty)
    result = _fmt_load([])
    assert result == ""
