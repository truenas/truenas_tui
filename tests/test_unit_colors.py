"""Unit tests for truenas_tui/tui/colors.py."""

import curses
from unittest.mock import patch

from truenas_tui.tui import colors


def test_pair_plain_in_default_theme(monkeypatch):
    monkeypatch.setattr(colors, "active_theme", "default")
    assert colors.pair(colors.HEADER) == 0


def test_pair_adds_reverse_in_high_contrast(monkeypatch):
    monkeypatch.setattr(colors, "active_theme", "high_contrast")
    assert colors.pair(colors.HEADER) & curses.A_REVERSE
    assert colors.pair(colors.MENU_SELECTED) & curses.A_REVERSE
    assert colors.pair(colors.ERROR) & curses.A_REVERSE
    assert not colors.pair(colors.TITLE) & curses.A_REVERSE


def test_terminal_without_colours_uses_reverse_video(monkeypatch):
    """vt220 on the serial console: use_default_colors() fails."""
    monkeypatch.setattr(colors, "active_theme", "default")
    with (
        patch("curses.start_color"),
        patch("curses.use_default_colors", side_effect=curses.error("ERR")),
        patch("curses.init_pair") as init_pair,
    ):
        colors.init_colors("default")
        assert colors.pair(colors.MENU_SELECTED) == curses.A_REVERSE
        assert colors.pair(colors.TITLE) == 0
    init_pair.assert_not_called()


def test_terminal_with_colours_initialises_every_pair():
    """
    The test above asserts that init_pair is not called on a terminal without
    colours, which passes just as well if it is never called at all.
    """
    was = (colors.has_colors, colors.active_theme)
    try:
        with (
            patch("curses.start_color"),
            patch("curses.use_default_colors"),
            patch("curses.init_pair") as init_pair,
            patch("curses.has_colors", return_value=True),
        ):
            colors.init_colors("default")
    finally:
        # init_colors writes module state that the other tests read.
        (colors.has_colors, colors.active_theme) = was
    pairs = {c.args[0] for c in init_pair.call_args_list}
    assert pairs == set(range(colors.HEADER, colors.TITLE + 1))
    assert init_pair.call_args_list[0].args == (
        colors.HEADER,
        curses.COLOR_BLACK,
        curses.COLOR_CYAN,
    )
