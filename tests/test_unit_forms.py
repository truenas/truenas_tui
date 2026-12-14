"""
Unit tests for truenas_tui/tui/forms.py.

Dialog calls (input_dialog, confirm_dialog, etc.) inside forms are patched.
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
    run_until_saved,
)


def make_stdscr(rows=24, cols=80):
    win = MagicMock()
    win.getmaxyx.return_value = (rows, cols)
    return win


def test_form_esc_returns_none():
    stdscr = make_stdscr()
    fields = [FormField(key="name", label="Name", value="hello")]
    form = Form(stdscr, "Test", fields)
    stdscr.get_wch.side_effect = [27, curses.error]  # Esc, and then no key

    result = form.run()
    assert result is None


def test_form_ctrl_d_raises():
    stdscr = make_stdscr()
    fields = [FormField(key="name", label="Name", value="")]
    form = Form(stdscr, "Test", fields)
    stdscr.get_wch.side_effect = [4]  # Ctrl+D

    with pytest.raises(HardExit):
        form.run()


def test_form_tab_advances_field():
    stdscr = make_stdscr()
    fields = [
        FormField(key="a", label="A", value=""),
        FormField(key="b", label="B", value=""),
    ]
    form = Form(stdscr, "Test", fields)
    # Tab twice → land on Save, Enter saves
    stdscr.get_wch.side_effect = [ord("\t"), ord("\t"), ord("\n")]

    result = form.run()
    assert result == {"a": "", "b": ""}


def test_form_enter_save_valid():
    stdscr = make_stdscr()
    fields = [FormField(key="name", label="Name", value="hello")]
    form = Form(stdscr, "Test", fields)
    # Tab to Save (SAVE_IDX=1), then Enter
    stdscr.get_wch.side_effect = [ord("\t"), ord("\n")]

    result = form.run()
    assert result == {"name": "hello"}


def test_form_enter_save_with_validation_error():
    stdscr = make_stdscr()
    fields = [IntField(key="mtu", label="MTU", value="", min_val=1)]
    form = Form(stdscr, "Test", fields)
    # Tab → Save, Enter → fails validation
    # KEY_UP → back to field, type '5', Tab → Save, Enter → succeeds
    stdscr.get_wch.side_effect = [
        ord("\t"),  # Tab → SAVE_IDX
        ord("\n"),  # Enter → validation fails (0 is less than 1)
        curses.KEY_UP,  # UP → back to field 0
        ord("5"),  # type '5'
        ord("\t"),  # Tab → SAVE_IDX
        ord("\n"),  # Enter → success
    ]

    result = form.run()
    assert result == {"mtu": 5}


def test_form_cancel_button_returns_none():
    stdscr = make_stdscr()
    fields = [FormField(key="name", label="Name", value="hello")]
    form = Form(stdscr, "Test", fields)
    # Tab, Tab → Cancel (CANCEL_IDX=2), Enter → returns None
    stdscr.get_wch.side_effect = [ord("\t"), ord("\t"), ord("\n")]

    result = form.run()
    assert result is None


def test_form_up_navigation():
    stdscr = make_stdscr()
    fields = [
        FormField(key="a", label="A", value=""),
        FormField(key="b", label="B", value=""),
    ]
    form = Form(stdscr, "Test", fields)
    # Start at 0, Down → 1, Up → 0, Tab → 1, Tab → SAVE, Enter
    stdscr.get_wch.side_effect = [
        curses.KEY_DOWN,
        curses.KEY_UP,
        ord("\t"),
        ord("\t"),
        ord("\n"),
    ]

    result = form.run()
    assert result == {"a": "", "b": ""}


def test_form_bool_field_toggle():
    stdscr = make_stdscr()
    fields = [BoolField(key="flag", label="Flag", value=False)]
    form = Form(stdscr, "Test", fields)
    # Enter on BoolField toggles, Tab to Save, Enter saves
    stdscr.get_wch.side_effect = [ord("\n"), ord("\t"), ord("\n")]

    result = form.run()
    assert result["flag"] is True  # was False, toggled to True


def test_form_bool_space_toggle():
    stdscr = make_stdscr()
    fields = [BoolField(key="flag", label="Flag", value=True)]
    form = Form(stdscr, "Test", fields)
    # Space toggles bool
    stdscr.get_wch.side_effect = [ord(" "), ord("\t"), ord("\n")]

    result = form.run()
    assert result["flag"] is False  # was True, toggled to False


def test_form_choice_field_arrow_cycle():
    stdscr = make_stdscr()
    fields = [
        ChoiceField(
            key="proto", label="Protocol", choices=["TCP", "UDP", "ICMP"], value=0
        )
    ]
    form = Form(stdscr, "Test", fields)
    # KEY_RIGHT cycles forward in choices, Tab → Save, Enter
    stdscr.get_wch.side_effect = [curses.KEY_RIGHT, ord("\t"), ord("\n")]

    result = form.run()
    assert result["proto"] == "UDP"  # index 0 → 1 → 'UDP'


def test_text_field_typing():
    stdscr = make_stdscr()
    fields = [FormField(key="name", label="Name", value="")]
    form = Form(stdscr, "Test", fields)
    # Type 'h', 'i', Tab to Save, Enter
    stdscr.get_wch.side_effect = [ord("h"), ord("i"), ord("\t"), ord("\n")]

    result = form.run()
    assert result == {"name": "hi"}


def test_text_field_backspace():
    stdscr = make_stdscr()
    fields = [FormField(key="name", label="Name", value="")]
    form = Form(stdscr, "Test", fields)
    stdscr.get_wch.side_effect = [
        ord("h"),
        ord("i"),
        curses.KEY_BACKSPACE,
        ord("\t"),
        ord("\n"),
    ]

    result = form.run()
    assert result == {"name": "h"}


def test_text_field_ctrl_u_clears():
    stdscr = make_stdscr()
    fields = [FormField(key="name", label="Name", value="")]
    form = Form(stdscr, "Test", fields)
    stdscr.get_wch.side_effect = [
        ord("h"),
        ord("i"),
        21,
        ord("\t"),
        ord("\n"),
    ]  # Ctrl+U = 21

    result = form.run()
    assert result == {"name": ""}


def test_text_field_keeps_characters_that_are_not_ascii():
    stdscr = make_stdscr()
    fields = [FormField(key="description", label="Description")]
    form = Form(stdscr, "Test", fields)
    # get_wch() returns each typed character as a str.
    stdscr.get_wch.side_effect = [*"Büro", "\t", "\n"]
    assert form.run() == {"description": "Büro"}


def test_int_field_rejects_non_digits():
    stdscr = make_stdscr()
    fields = [IntField(key="num", label="Num", value=5)]
    form = Form(stdscr, "Test", fields)
    # buf starts as ['5']. Type 'a' (rejected), Tab → Save, Enter
    stdscr.get_wch.side_effect = [ord("a"), ord("\t"), ord("\n")]

    result = form.run()
    assert result == {"num": 5}  # 'a' was rejected


def test_int_field_accepts_digits():
    stdscr = make_stdscr()
    fields = [IntField(key="num", label="Num", value=0)]
    form = Form(stdscr, "Test", fields)
    # Ctrl+U to clear buf, type '4', '2', Tab → Save, Enter
    stdscr.get_wch.side_effect = [21, ord("4"), ord("2"), ord("\t"), ord("\n")]

    result = form.run()
    assert result == {"num": 42}


def test_int_field_accepts_minus():
    stdscr = make_stdscr()
    fields = [IntField(key="num", label="Num", value=0)]
    form = Form(stdscr, "Test", fields)
    # Clear, type '-', '5', Tab → Save, Enter
    stdscr.get_wch.side_effect = [21, ord("-"), ord("5"), ord("\t"), ord("\n")]

    result = form.run()
    assert result == {"num": -5}


def test_form_title_follows_theme(monkeypatch):
    """High contrast theme adds reverse video to the form header on row 0."""
    monkeypatch.setattr(colors, "active_theme", "high_contrast")
    stdscr = make_stdscr()
    form = Form(stdscr, "Test", [FormField(key="a", label="A", value="")])
    form.draw()
    title_calls = []
    for c in stdscr.addstr.call_args_list:
        if c.args[0] == 0:
            title_calls.append(c)
    assert len(title_calls) == 1
    assert title_calls[0].args[2] == "  Test  "
    assert title_calls[0].args[3] & curses.A_REVERSE


def test_form_inactive_label_follows_theme(monkeypatch):
    """Inactive field labels are plain text, not A_DIM, which is hard to read on the console."""
    monkeypatch.setattr(colors, "active_theme", "high_contrast")
    stdscr = make_stdscr()
    fields = [
        FormField(key="a", label="A", value=""),
        FormField(key="b", label="B", value=""),
    ]
    form = Form(stdscr, "Test", fields)
    form.draw()
    label_calls = []
    for c in stdscr.addstr.call_args_list:
        if c.args[1] == 2 and c.args[2].startswith("B"):
            label_calls.append(c)
    assert len(label_calls) == 1
    assert not label_calls[0].args[3] & curses.A_DIM


def test_form_title_overflow_does_not_raise():
    """A title that does not fit is skipped instead of crashing the form."""
    stdscr = make_stdscr(rows=3, cols=4)

    def addstr(y, *args):
        if y == 0:
            raise curses.error("addstr() returned ERR")

    stdscr.addstr.side_effect = addstr
    form = Form(stdscr, "A very long title", [FormField(key="a", label="A", value="")])
    form.draw()


def test_form_scrolls_to_the_save_button():
    """In a short window, the form scrolls so that the focused Save button shows."""
    stdscr = make_stdscr(rows=12, cols=40)
    fields = [FormField(key=f"f{i}", label=f"F{i}", value="") for i in range(10)]
    form = Form(stdscr, "Test", fields)
    form._cursor_field = len(fields)  # Save
    form.draw()
    texts = [c.args[2] for c in stdscr.addstr.call_args_list]
    assert "[ Save ]" in texts
    assert not any(t.startswith("F0 ") for t in texts)


def test_form_opens_again_with_the_input_after_a_failed_save():
    form = MagicMock()
    form.run.side_effect = [{"gateway": "bad"}, {"gateway": "10.0.0.1"}]
    saved = []

    def save(result):
        if result["gateway"] == "bad":
            raise ValueError("[EINVAL] gateway: Not an IP address")
        saved.append(result)

    with patch("truenas_tui.tui.forms.error_dialog") as error_dialog:
        assert run_until_saved(form, save) is True
    error_dialog.assert_called_once()
    assert saved == [{"gateway": "10.0.0.1"}]
    # The same form runs again, so it still has what the user typed.
    assert form.run.call_count == 2


def test_cancel_after_a_failed_save():
    form = MagicMock()
    form.run.side_effect = [{"gateway": "bad"}, None]

    def save(result):
        raise ValueError("bad")

    with patch("truenas_tui.tui.forms.error_dialog"):
        assert run_until_saved(form, save) is False


def drawn_text(stdscr):
    """Every string the form wrote, in the order it wrote them."""
    return [c.args[2] for c in stdscr.addstr.call_args_list if len(c.args) > 2]


def test_a_text_field_follows_its_cursor_after_the_screen_gets_narrower():
    stdscr = make_stdscr(24, 80)
    form = Form(stdscr, "Test", [FormField(key="name", label="Name", value="")])
    for ch in "x" * 40 + "END":
        form.text_key(0, ord(ch))
    form.draw()
    stdscr.getmaxyx.return_value = (24, 60)
    stdscr.addstr.reset_mock()
    form.draw()
    assert stdscr.move.call_args.args[1] < 60
    assert any("END" in t for t in drawn_text(stdscr))


def test_form_hides_a_secret_value():
    """The TUI runs on a console that other people can read."""
    stdscr = make_stdscr()
    fields = [FormField(key="pw", label="Password", value="hunter2", secret=True)]
    form = Form(stdscr, "Test", fields)
    form.draw()

    texts = drawn_text(stdscr)
    assert any("*******" in t for t in texts)
    assert not any("hunter2" in t for t in texts)


def test_form_hides_a_secret_value_as_it_is_typed():
    stdscr = make_stdscr()
    fields = [FormField(key="pw", label="Password", value="", secret=True)]
    form = Form(stdscr, "Test", fields)
    stdscr.get_wch.side_effect = ["s", "e", "c", 27, curses.error]
    form.run()

    texts = drawn_text(stdscr)
    assert any("***" in t for t in texts)
    assert not any("sec" in t for t in texts)


def test_form_keeps_a_readonly_field_as_it_was():
    stdscr = make_stdscr()
    fields = [
        FormField(key="name", label="Name", value="eno1", readonly=True),
        FormField(key="other", label="Other", value=""),
    ]
    form = Form(stdscr, "Test", fields)
    # Type over the readonly field, then move on and save.
    stdscr.get_wch.side_effect = ["x", "y", curses.KEY_DOWN, curses.KEY_DOWN, "\n"]
    result = form.run()

    assert result == {"name": "eno1", "other": ""}


LONG_VALUE = "Uplink to the top of rack switch in cabinet B12 port 7, tagged"


def test_a_field_without_the_cursor_shows_the_start_of_its_value():
    """The operator reads a value from its start, also after the cursor left it."""
    stdscr = make_stdscr(24, 80)
    fields = [
        FormField(key="name", label="Name", value="eno1"),
        FormField(key="desc", label="Description", value=LONG_VALUE),
    ]
    # Into the field, out of it, and Esc.
    stdscr.get_wch.side_effect = [ord("\t"), ord("\t"), 27, curses.error]
    Form(stdscr, "Test", fields).run()
    desc = [t for t in drawn_text(stdscr) if "cabinet" in t]
    assert [t.startswith("[Uplink") for t in desc] == [True, False, True]


def test_a_text_field_shows_more_of_its_value_after_the_screen_gets_wider():
    stdscr = make_stdscr(24, 60)
    form = Form(stdscr, "Test", [FormField(key="name", label="Name", value="")])
    for ch in "x" * 40 + "END":
        form.text_key(0, ord(ch))
    form.draw()
    stdscr.getmaxyx.return_value = (24, 80)
    stdscr.addstr.reset_mock()
    form.draw()
    assert any(t.startswith("[" + "x" * 40 + "END") for t in drawn_text(stdscr))


def test_a_readonly_field_shows_the_start_of_its_value():
    """A readonly field takes no key, so it cannot scroll back to its start."""
    stdscr = make_stdscr(24, 80)
    fields = [
        FormField(key="desc", label="Description", value=LONG_VALUE, readonly=True),
        FormField(key="name", label="Name", value="eno1"),
    ]
    Form(stdscr, "Test", fields).draw()
    assert any(LONG_VALUE[:20] in t for t in drawn_text(stdscr))


def test_the_mark_for_the_rows_below_the_screen_stays_on_a_narrow_screen():
    """The mark is the only sign of the Save and Cancel buttons below the screen."""
    stdscr = make_stdscr(10, 58)
    fields = [FormField(key=f"f{i}", label=f"Field {i}", value="") for i in range(12)]
    Form(stdscr, "Test", fields).draw()
    assert any("v more" in t for t in drawn_text(stdscr))
