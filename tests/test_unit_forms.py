"""
Unit tests for truenas_tui/tui/forms.py.

Tests patch curses.curs_set and curses.color_pair to avoid requiring a terminal.
Dialog calls (input_dialog, confirm_dialog, etc.) inside forms are also patched.
"""

import curses
from unittest.mock import MagicMock, patch

import pytest

from truenas_tui.tui import HardExit, colors
from truenas_tui.tui.forms import (
    BoolField,
    ChoiceField,
    Form,
    FormField,
    IntField,
)


def _make_stdscr(rows=24, cols=80):
    win = MagicMock()
    win.getmaxyx.return_value = (rows, cols)
    return win


def test_form_esc_returns_none():
    stdscr = _make_stdscr()
    fields = [FormField(key="name", label="Name", value="hello")]
    form = Form(stdscr, "Test", fields)
    stdscr.getch.side_effect = [27]  # Esc

    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        result = form.run()
    assert result is None


def test_form_ctrl_d_raises():
    stdscr = _make_stdscr()
    fields = [FormField(key="name", label="Name", value="")]
    form = Form(stdscr, "Test", fields)
    stdscr.getch.side_effect = [4]  # Ctrl+D

    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        with pytest.raises(HardExit):
            form.run()


def test_form_tab_advances_field():
    stdscr = _make_stdscr()
    fields = [
        FormField(key="a", label="A", value=""),
        FormField(key="b", label="B", value=""),
    ]
    form = Form(stdscr, "Test", fields)
    # Tab twice → land on Save, Enter saves
    stdscr.getch.side_effect = [ord("\t"), ord("\t"), ord("\n")]

    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        result = form.run()
    assert result == {"a": "", "b": ""}


def test_form_enter_save_valid():
    stdscr = _make_stdscr()
    fields = [FormField(key="name", label="Name", value="hello")]
    form = Form(stdscr, "Test", fields)
    # Tab to Save (SAVE_IDX=1), then Enter
    stdscr.getch.side_effect = [ord("\t"), ord("\n")]

    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        result = form.run()
    assert result == {"name": "hello"}


def test_form_enter_save_with_validation_error():
    stdscr = _make_stdscr()

    def validator(v):
        return "Name is required" if not v else None

    fields = [FormField(key="name", label="Name", value="", validator=validator)]
    form = Form(stdscr, "Test", fields)
    # Tab → Save, Enter → fails validation
    # KEY_UP → back to field, type 'x', Tab → Save, Enter → succeeds
    stdscr.getch.side_effect = [
        ord("\t"),  # Tab → SAVE_IDX
        ord("\n"),  # Enter → validation fails (name is empty)
        curses.KEY_UP,  # UP → back to field 0
        ord("x"),  # type 'x'
        ord("\t"),  # Tab → SAVE_IDX
        ord("\n"),  # Enter → success
    ]

    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        result = form.run()
    assert result == {"name": "x"}


def test_form_cancel_button_returns_none():
    stdscr = _make_stdscr()
    fields = [FormField(key="name", label="Name", value="hello")]
    form = Form(stdscr, "Test", fields)
    # Tab, Tab → Cancel (CANCEL_IDX=2), Enter → returns None
    stdscr.getch.side_effect = [ord("\t"), ord("\t"), ord("\n")]

    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        result = form.run()
    assert result is None


def test_form_up_navigation():
    stdscr = _make_stdscr()
    fields = [
        FormField(key="a", label="A", value=""),
        FormField(key="b", label="B", value=""),
    ]
    form = Form(stdscr, "Test", fields)
    # Start at 0, Down → 1, Up → 0, Tab → 1, Tab → SAVE, Enter
    stdscr.getch.side_effect = [
        curses.KEY_DOWN,
        curses.KEY_UP,
        ord("\t"),
        ord("\t"),
        ord("\n"),
    ]

    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        result = form.run()
    assert result == {"a": "", "b": ""}


def test_form_bool_field_toggle():
    stdscr = _make_stdscr()
    fields = [BoolField(key="flag", label="Flag", value=False)]
    form = Form(stdscr, "Test", fields)
    # Enter on BoolField toggles, Tab to Save, Enter saves
    stdscr.getch.side_effect = [ord("\n"), ord("\t"), ord("\n")]

    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        result = form.run()
    assert result["flag"] is True  # was False, toggled to True


def test_form_bool_space_toggle():
    stdscr = _make_stdscr()
    fields = [BoolField(key="flag", label="Flag", value=True)]
    form = Form(stdscr, "Test", fields)
    # Space toggles bool
    stdscr.getch.side_effect = [ord(" "), ord("\t"), ord("\n")]

    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        result = form.run()
    assert result["flag"] is False  # was True, toggled to False


def test_form_choice_field_arrow_cycle():
    stdscr = _make_stdscr()
    fields = [
        ChoiceField(
            key="proto", label="Protocol", choices=["TCP", "UDP", "ICMP"], value=0
        )
    ]
    form = Form(stdscr, "Test", fields)
    # KEY_RIGHT cycles forward in choices, Tab → Save, Enter
    stdscr.getch.side_effect = [curses.KEY_RIGHT, ord("\t"), ord("\n")]

    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        result = form.run()
    assert result["proto"] == "UDP"  # index 0 → 1 → 'UDP'


def test_text_field_typing():
    stdscr = _make_stdscr()
    fields = [FormField(key="name", label="Name", value="")]
    form = Form(stdscr, "Test", fields)
    # Type 'h', 'i', Tab to Save, Enter
    stdscr.getch.side_effect = [ord("h"), ord("i"), ord("\t"), ord("\n")]

    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        result = form.run()
    assert result == {"name": "hi"}


def test_text_field_backspace():
    stdscr = _make_stdscr()
    fields = [FormField(key="name", label="Name", value="")]
    form = Form(stdscr, "Test", fields)
    stdscr.getch.side_effect = [
        ord("h"),
        ord("i"),
        curses.KEY_BACKSPACE,
        ord("\t"),
        ord("\n"),
    ]

    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        result = form.run()
    assert result == {"name": "h"}


def test_text_field_ctrl_u_clears():
    stdscr = _make_stdscr()
    fields = [FormField(key="name", label="Name", value="")]
    form = Form(stdscr, "Test", fields)
    stdscr.getch.side_effect = [
        ord("h"),
        ord("i"),
        21,
        ord("\t"),
        ord("\n"),
    ]  # Ctrl+U = 21

    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        result = form.run()
    assert result == {"name": ""}


def test_int_field_rejects_non_digits():
    stdscr = _make_stdscr()
    fields = [IntField(key="num", label="Num", value=5)]
    form = Form(stdscr, "Test", fields)
    # buf starts as ['5']. Type 'a' (rejected), Tab → Save, Enter
    stdscr.getch.side_effect = [ord("a"), ord("\t"), ord("\n")]

    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        result = form.run()
    assert result == {"num": 5}  # 'a' was rejected


def test_int_field_accepts_digits():
    stdscr = _make_stdscr()
    fields = [IntField(key="num", label="Num", value=0)]
    form = Form(stdscr, "Test", fields)
    # Ctrl+U to clear buf, type '4', '2', Tab → Save, Enter
    stdscr.getch.side_effect = [21, ord("4"), ord("2"), ord("\t"), ord("\n")]

    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        result = form.run()
    assert result == {"num": 42}


def test_int_field_accepts_minus():
    stdscr = _make_stdscr()
    fields = [IntField(key="num", label="Num", value=0)]
    form = Form(stdscr, "Test", fields)
    # Clear, type '-', '5', Tab → Save, Enter
    stdscr.getch.side_effect = [21, ord("-"), ord("5"), ord("\t"), ord("\n")]

    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        result = form.run()
    assert result == {"num": -5}


def test_form_title_follows_theme(monkeypatch):
    """High contrast theme adds reverse video to the form header on row 0."""
    monkeypatch.setattr(colors, "_active_theme", "high_contrast")
    stdscr = _make_stdscr()
    form = Form(stdscr, "Test", [FormField(key="a", label="A", value="")])
    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        form._draw()
    title_calls = []
    for c in stdscr.addstr.call_args_list:
        if c.args[0] == 0:
            title_calls.append(c)
    assert len(title_calls) == 1
    assert title_calls[0].args[2] == "  Test  "
    assert title_calls[0].args[3] & curses.A_REVERSE


def test_form_inactive_label_follows_theme(monkeypatch):
    """Inactive field labels use the themed DIM pair, not the raw A_DIM attribute."""
    monkeypatch.setattr(colors, "_active_theme", "high_contrast")
    stdscr = _make_stdscr()
    fields = [
        FormField(key="a", label="A", value=""),
        FormField(key="b", label="B", value=""),
    ]
    form = Form(stdscr, "Test", fields)
    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        form._draw()
    label_calls = []
    for c in stdscr.addstr.call_args_list:
        if c.args[1] == 2 and c.args[2].startswith("B"):
            label_calls.append(c)
    assert len(label_calls) == 1
    assert not label_calls[0].args[3] & curses.A_DIM


def test_form_title_overflow_does_not_raise():
    """A title that does not fit is skipped instead of crashing the form."""
    stdscr = _make_stdscr(rows=3, cols=4)

    def addstr(y, *args):
        if y == 0:
            raise curses.error("addstr() returned ERR")

    stdscr.addstr.side_effect = addstr
    form = Form(stdscr, "A very long title", [FormField(key="a", label="A", value="")])
    with patch("curses.curs_set"), patch("curses.color_pair", return_value=0):
        form._draw()
