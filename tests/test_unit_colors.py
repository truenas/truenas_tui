"""Unit tests for truenas_tui/tui/colors.py."""

import curses
from unittest.mock import patch

from truenas_tui.tui import colors


def test_pair_plain_in_default_theme(monkeypatch):
    monkeypatch.setattr(colors, "active_theme", "default")
    assert colors.pair(colors.HEADER) == 0


def test_dim_is_the_dim_attribute_without_a_colour_pair(monkeypatch):
    """The text must show on the dark background of the Linux console."""
    monkeypatch.setattr(colors, "active_theme", "default")
    monkeypatch.setattr(colors, "has_colors", True)
    assert colors.pair(colors.DIM) == curses.A_DIM


def test_pair_adds_reverse_in_high_contrast(monkeypatch):
    monkeypatch.setattr(colors, "active_theme", "high_contrast")
    assert colors.pair(colors.HEADER) & curses.A_REVERSE
    assert colors.pair(colors.MENU_SELECTED) & curses.A_REVERSE
    assert colors.pair(colors.ERROR) & curses.A_REVERSE
    assert not colors.pair(colors.DIM) & curses.A_REVERSE


def test_terminal_without_colours_uses_reverse_video(monkeypatch):
    """vt220 on the serial console: use_default_colors() fails."""
    monkeypatch.setattr(colors, "active_theme", "default")
    with (
        patch("curses.start_color"),
        patch("curses.use_default_colors", side_effect=curses.error("ERR")),
        patch("curses.init_pair") as init_pair,
        patch("curses.color_pair") as color_pair,
    ):
        colors.init_colors("default")
        assert colors.pair(colors.MENU_SELECTED) == curses.A_REVERSE
        assert colors.pair(colors.DIM) == 0
    init_pair.assert_not_called()
    color_pair.assert_not_called()
