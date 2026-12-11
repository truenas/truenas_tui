"""
Unit tests for truenas_tui/tui/list_editor.py.
"""

import curses
from unittest.mock import patch

import pytest

from truenas_tui.tui import HardExit
from truenas_tui.tui.forms import ListField
from truenas_tui.tui.list_editor import run_list_editor


def test_list_editor_esc_returns_list(stdscr):
    field = ListField(key="items", label="Items", value=["x", "y"])

    stdscr.getch.side_effect = [27, -1]  # Esc → done
    result = run_list_editor(stdscr, field, field.value)
    assert result == ["x", "y"]


def test_list_editor_ctrl_d(stdscr):
    field = ListField(key="items", label="Items", value=[])

    stdscr.getch.side_effect = [4]  # Ctrl+D
    with pytest.raises(HardExit):
        run_list_editor(stdscr, field, field.value)


def test_list_editor_add_item(stdscr):
    field = ListField(key="items", label="Items", value=[])

    stdscr.getch.side_effect = [ord("a"), 27, -1]  # 'a' add, Esc done
    with (
        patch("truenas_tui.tui.list_editor.input_dialog", return_value="new_item"),
    ):
        result = run_list_editor(stdscr, field, field.value)
    assert result == ["new_item"]


def test_list_editor_add_canceled(stdscr):
    field = ListField(key="items", label="Items", value=[])

    stdscr.getch.side_effect = [ord("a"), 27, -1]
    # input_dialog returns None (user canceled)
    with (
        patch("truenas_tui.tui.list_editor.input_dialog", return_value=None),
    ):
        result = run_list_editor(stdscr, field, field.value)
    assert result == []  # nothing added


def test_list_editor_delete_item(stdscr):
    field = ListField(key="items", label="Items", value=["item1", "item2"])

    stdscr.getch.side_effect = [ord("d"), 27, -1]  # 'd' delete, Esc done
    with (
        patch("truenas_tui.tui.list_editor.confirm_dialog", return_value=True),
    ):
        result = run_list_editor(stdscr, field, field.value)
    assert result == ["item2"]  # item1 (index 0) deleted


def test_list_editor_delete_canceled(stdscr):
    field = ListField(key="items", label="Items", value=["item1", "item2"])

    stdscr.getch.side_effect = [ord("d"), 27, -1]
    with (
        patch("truenas_tui.tui.list_editor.confirm_dialog", return_value=False),
    ):
        result = run_list_editor(stdscr, field, field.value)
    assert result == ["item1", "item2"]  # unchanged


def test_list_editor_item_validator_reject(stdscr):

    def validator(val):
        return "Invalid value" if val == "bad" else None

    field = ListField(key="items", label="Items", value=[], item_validator=validator)

    stdscr.getch.side_effect = [ord("a"), 27, -1]
    with (
        patch("truenas_tui.tui.list_editor.input_dialog", return_value="bad"),
        patch("truenas_tui.tui.list_editor.message_dialog") as mock_msg,
    ):
        result = run_list_editor(stdscr, field, field.value)
    assert result == []  # rejected
    mock_msg.assert_called_once()  # error dialog shown


def test_list_editor_item_validator_accept(stdscr):

    def validator(val):
        return None

    field = ListField(key="items", label="Items", value=[], item_validator=validator)

    stdscr.getch.side_effect = [ord("a"), 27, -1]
    with (
        patch("truenas_tui.tui.list_editor.input_dialog", return_value="good"),
    ):
        result = run_list_editor(stdscr, field, field.value)
    assert result == ["good"]


def test_list_editor_edit_item(stdscr):
    field = ListField(key="items", label="Items", value=["original"])

    stdscr.getch.side_effect = [ord("\n"), 27, -1]  # Enter to edit, Esc done
    with (
        patch("truenas_tui.tui.list_editor.input_dialog", return_value="updated"),
    ):
        result = run_list_editor(stdscr, field, field.value)
    assert result == ["updated"]


def test_list_editor_navigate_up_down(stdscr):
    field = ListField(key="items", label="Items", value=["a", "b", "c"])

    keys = [curses.KEY_DOWN, curses.KEY_DOWN, curses.KEY_UP, ord("d"), 27, -1]
    stdscr.getch.side_effect = keys
    with patch("truenas_tui.tui.list_editor.confirm_dialog", return_value=True):
        result = run_list_editor(stdscr, field, field.value)
    assert result == ["a", "c"]  # 'd' deleted the selected item


def test_list_editor_uppercase_a(stdscr):
    field = ListField(key="items", label="Items", value=[])

    stdscr.getch.side_effect = [ord("A"), 27, -1]  # 'A' also adds
    with (
        patch("truenas_tui.tui.list_editor.input_dialog", return_value="hello"),
    ):
        result = run_list_editor(stdscr, field, field.value)
    assert result == ["hello"]


def test_list_editor_uppercase_d(stdscr):
    field = ListField(key="items", label="Items", value=["x"])

    stdscr.getch.side_effect = [ord("D"), 27, -1]  # 'D' also deletes
    with (
        patch("truenas_tui.tui.list_editor.confirm_dialog", return_value=True),
    ):
        result = run_list_editor(stdscr, field, field.value)
    assert result == []


def test_list_editor_edit_canceled(stdscr):
    """The twin of the add that is canceled. Esc must leave the item alone."""
    field = ListField(key="items", label="Items", value=["10.0.0.1/24"])

    stdscr.getch.side_effect = [ord("\n"), 27, -1]
    with patch("truenas_tui.tui.list_editor.input_dialog", return_value=None):
        result = run_list_editor(stdscr, field, list(field.value))
    assert result == ["10.0.0.1/24"]


def test_list_editor_delete_keeps_the_selection_in_the_list(stdscr):
    """
    Deleting the last item leaves the selection past the end, and the next key
    that reads items[current] would raise.
    """
    field = ListField(key="items", label="Items", value=["a", "b"])

    stdscr.getch.side_effect = [curses.KEY_DOWN, ord("d"), ord("d"), 27, -1]
    with (
        patch("truenas_tui.tui.list_editor.confirm_dialog", return_value=True),
        patch("truenas_tui.tui.list_editor.input_dialog", return_value=None),
    ):
        result = run_list_editor(stdscr, field, list(field.value))
    assert result == []
