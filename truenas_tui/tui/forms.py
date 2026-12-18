"""
Full-screen form for editing a set of named fields.

Layout (the interface form at 64x18, with the MTU field focused)::

                          Interface: eno1
  ────────────────────────────────────────────────────────────────

    Interface Settings
    ────────────────────────────────────────────────────────────
    Name                  [eno1                                  ]
    Description           [                                      ]
    IPv4 DHCP             [No                                    ]
    IPv6 Auto             [No                                    ]
    Aliases (CIDR)        [(1 item)  [Enter to edit]             ]
    Other Settings
    ────────────────────────────────────────────────────────────
    MTU                   [                                      ]
    Leave empty to use the default MTU
      [ Save ]    [ Cancel ]

    Tab/Up/Down: navigate   Enter: confirm   Esc: cancel

The last row shows the error of a failed Save.

Field types:

  FormField    – A text input.
  BoolField    – A True or False toggle. run() returns a bool.
  ChoiceField  – A choice of strings. Left and Right change the choice, and Enter
                 opens select_dialog. run() returns the chosen string.
  IntField     – A text input for an integer, with an optional minimum and maximum.
                 run() returns an int, or None when an optional field is empty.
  SectionField – A bold header with a line under it. Tab skips it.
  ListField    – A list of strings. Enter opens an editor for the list.
                 run() returns a list[str].

Usage::

    fields = [
        SectionField(key='', label='Network'),
        FormField(key='hostname', label='Hostname', value=current_value),
        BoolField(key='dhcp', label='Use DHCP', value=True),
        ChoiceField(key='proto', label='Protocol', choices=['TCP', 'UDP']),
        IntField(key='mtu', label='MTU', value=1500, min_val=68, max_val=9000),
        ListField(key='aliases', label='Aliases'),
    ]
    form = Form(stdscr, 'Network Settings', fields)
    result = form.run()   # returns dict {key: typed_value} or None if canceled
"""

import curses
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from . import (
    CTRL_D,
    ENTER_KEYS,
    IGNORED_KEY,
    HardExit,
    colors,
    edit_buffer,
    hline,
    put,
    read_key,
    scroll_top,
    set_cursor,
)
from .colors import pair
from .dialogs import draw_title, error_dialog, select_dialog
from .list_editor import run_list_editor

__all__ = (
    "BoolField",
    "ChoiceField",
    "Form",
    "FormField",
    "IntField",
    "ListField",
    "SectionField",
    "initial_state",
    "is_text",
    "run_until_saved",
)


@dataclass(slots=True, kw_only=True, frozen=True)
class FormField:
    key: str
    label: str
    # Subclasses narrow this to the type they edit.
    value: str | bool | int | list[str] = ""
    secret: bool = False
    readonly: bool = False
    help_text: str = ""


@dataclass(slots=True, kw_only=True, frozen=True)
class BoolField(FormField):
    """Toggle True/False.  Space / Left / Right / Enter all flip the value."""

    value: bool = False


@dataclass(slots=True, kw_only=True, frozen=True)
class ChoiceField(FormField):
    """Pick one of the strings in choices.
    Left and Right change the choice. Enter opens select_dialog() for a long list.
    run() returns the chosen string, not its index."""

    value: int = 0  # index into choices
    choices: Sequence[str] = ()


@dataclass(slots=True, kw_only=True, frozen=True)
class IntField(FormField):
    """A text input that accepts only digits and a leading minus sign.
    Save checks the optional bounds, which are inclusive. run() returns an int.
    An empty optional field gives None, and an empty field that is not optional gives 0."""

    value: int | str = 0
    min_val: int | None = None
    max_val: int | None = None
    optional: bool = False


@dataclass(slots=True, kw_only=True, frozen=True)
class SectionField(FormField):
    """Non-editable visual separator with a bold section title and a
    dimmed rule below it.  Skipped entirely by Tab / arrow navigation."""

    readonly: bool = True


@dataclass(slots=True, kw_only=True, frozen=True)
class ListField(FormField):
    """Variable-length list of strings.
    Activating with Enter opens a full-screen list sub-editor.
    run() returns list[str]."""

    value: list[str] = field(default_factory=list)
    item_label: str = "Item"
    item_validator: Callable[[str], str | None] | None = field(default=None, repr=False)


def is_text(f: FormField) -> bool:
    """FormField and IntField are edited through a text buffer."""
    return not isinstance(f, (BoolField, ChoiceField, SectionField, ListField))


def initial_state(f: FormField) -> bool | int | list[str] | None:
    if isinstance(f, BoolField):
        return bool(f.value)
    if isinstance(f, ChoiceField):
        return int(f.value)
    if isinstance(f, ListField):
        return list(f.value)
    if isinstance(f, SectionField):
        return None
    return list(str(f.value))


class Form:
    LABEL_W = 20  # Width reserved for labels

    def __init__(
        self, stdscr: curses.window, title: str, fields: list[FormField]
    ) -> None:
        self.stdscr = stdscr
        self.title = title
        self.fields = fields
        self._error: str = ""
        # Per-field editable value: list of characters for text fields, bool
        # for BoolField, chosen index for ChoiceField, list of items for ListField.
        self._state: list[Any] = []
        self._cursors: list[int] = []
        for f in fields:
            s = initial_state(f)
            self._state.append(s)
            self._cursors.append(len(s) if is_text(f) and isinstance(s, list) else 0)
        self._scrolls = [0] * len(fields)
        self._top = 0  # The first form row on the screen, when the form scrolls.
        self._field_errors = [""] * len(fields)
        # Start on the first non-section field
        self._cursor_field = 0
        for i, f in enumerate(fields):
            if not isinstance(f, SectionField):
                self._cursor_field = i
                break

    def run(self) -> dict[str, Any] | None:
        """
        Run the form event loop.
        Returns a dict of {key: typed_value} on save, or None on cancel.
        """
        self.stdscr.keypad(True)
        save_idx = len(self.fields)
        cancel_idx = save_idx + 1

        while True:
            self.draw()
            key = read_key(self.stdscr, wide=True)
            if key in (-1, IGNORED_KEY, curses.KEY_RESIZE):
                continue  # Draw the form again, for the new size after a resize.
            cur = self._cursor_field

            if key == CTRL_D:
                set_cursor(0)
                raise HardExit()
            if key == 27 or (key in ENTER_KEYS and cur == cancel_idx):  # Esc / Cancel
                set_cursor(0)
                return None
            if key in (curses.KEY_UP, curses.KEY_BTAB):
                self._cursor_field = self.advance(cur, -1)
            elif key in (curses.KEY_DOWN, ord("\t")):
                self._cursor_field = self.advance(cur, +1)
            elif key in ENTER_KEYS and cur == save_idx:
                result = self.collect()
                self._error = self.validate(result)
                if not self._error:
                    set_cursor(0)
                    return result
            elif cur < save_idx:
                self.field_key(cur, key)

    def field_key(self, idx: int, key: int | str) -> None:
        """Apply a keypress to the field at idx."""
        f = self.fields[idx]
        enter = key in ENTER_KEYS
        if isinstance(f, SectionField):
            return
        if isinstance(f, BoolField):
            if enter or (
                not f.readonly and key in (ord(" "), curses.KEY_LEFT, curses.KEY_RIGHT)
            ):
                self._state[idx] = not self._state[idx]
        elif isinstance(f, ChoiceField):
            n = len(f.choices)
            if enter and n:
                pick = select_dialog(self.stdscr, f.label, f.choices, self._state[idx])
                if pick is not None:
                    self._state[idx] = pick
            elif key == curses.KEY_LEFT and n and not f.readonly:
                self._state[idx] = (self._state[idx] - 1) % n
            elif key == curses.KEY_RIGHT and n and not f.readonly:
                self._state[idx] = (self._state[idx] + 1) % n
        elif isinstance(f, ListField):
            if enter:
                self._state[idx] = run_list_editor(self.stdscr, f, self._state[idx])
        elif enter:
            self._cursor_field = self.advance(idx, +1)
        elif not f.readonly:
            self.text_key(idx, key)
            self._field_errors[idx] = ""
        self._error = ""

    def advance(self, cur: int, direction: int) -> int:
        """Move focus index by direction (+1/-1), skipping SectionFields."""
        n_items = len(self.fields) + 2
        new = (cur + direction) % n_items
        while new < len(self.fields) and isinstance(self.fields[new], SectionField):
            new = (new + direction) % n_items
        return new

    def draw(self) -> None:
        stdscr = self.stdscr
        stdscr.erase()
        sh, sw = stdscr.getmaxyx()

        field_w = max(sw - self.LABEL_W - 6, 10)
        field_x = 2 + self.LABEL_W + 2

        draw_title(stdscr, self.title)

        start_y = 3
        end_y = sh - 2  # The key hint and the error message use the last rows.
        cursor_y = cursor_x = -1  # hardware cursor position for text fields

        # Scroll the form so that the focused field or button is on the screen.
        rows = []
        row = 0
        for f in self.fields:
            rows.append(row)
            row += 2 if isinstance(f, SectionField) else 1
        cf = self._cursor_field
        focus_row = rows[cf] if cf < len(self.fields) else row + 1
        self._top = max(min(self._top, focus_row), focus_row - (end_y - start_y) + 1)

        for i, f in enumerate(self.fields):
            y = start_y + rows[i] - self._top
            if not start_y <= y < end_y:
                continue
            active = cf == i

            if isinstance(f, SectionField):
                put(stdscr, y, 2, f.label[: sw - 3], curses.A_BOLD)
                if y + 1 < end_y:
                    hline(stdscr, y + 1, 2, sw - 4)
                continue

            attr = pair(colors.MENU_SELECTED) if active else curses.A_NORMAL
            if isinstance(f, BoolField):
                text = "Yes" if self._state[i] else "No"
            elif isinstance(f, ChoiceField):
                chosen = f.choices[self._state[i]] if f.choices else ""
                text = f"< {chosen} >" if active else chosen
            elif isinstance(f, ListField):
                n = len(self._state[i])
                summary = f"({n} item{'s' if n != 1 else ''})" if n else "(empty)"
                text = f"{summary}  [Enter to edit]"
            else:
                buf = self._state[i]
                display = "*" * len(buf) if f.secret else "".join(buf)
                # Scroll here, because a resize can change the width of the field.
                # Only the field that has the cursor follows it. Each other field
                # shows the start of its value, where the operator starts to read.
                if active and not f.readonly:
                    self._scrolls[i] = scroll_top(
                        self._scrolls[i], self._cursors[i], field_w, len(buf) + 1
                    )
                else:
                    self._scrolls[i] = 0
                text = display[self._scrolls[i] : self._scrolls[i] + field_w]
                if self._field_errors[i]:
                    attr = pair(colors.ERROR) | curses.A_BOLD
                if active and not f.readonly:
                    cursor_y = y
                    cursor_x = field_x + 1 + (self._cursors[i] - self._scrolls[i])
            put(
                stdscr,
                y,
                2,
                f"{f.label[: self.LABEL_W - 1]:<{self.LABEL_W}}",
                curses.A_BOLD if active else 0,
            )
            put(stdscr, y, field_x, f"[{text:<{field_w}}]", attr)

        # Buttons row, with the focused field's help text on the row above it
        btn_y = start_y + row + 1 - self._top
        help_text = self.fields[cf].help_text if cf < len(self.fields) else ""
        if help_text and start_y <= btn_y - 1 < end_y:
            put(stdscr, btn_y - 1, 2, help_text[: sw - 3])

        if start_y <= btn_y < end_y:
            focus = pair(colors.MENU_SELECTED)
            save_idx = len(self.fields)
            put(
                stdscr,
                btn_y,
                4,
                "[ Save ]",
                focus if cf == save_idx else curses.A_NORMAL,
            )
            put(
                stdscr,
                btn_y,
                16,
                "[ Cancel ]",
                focus if cf == save_idx + 1 else curses.A_NORMAL,
            )

        # The marks show that the form has more rows above or below the screen.
        if self._top > 0:
            put(stdscr, 2, 2, "^ more")
        hint = "Tab/Up/Down: navigate   Enter: confirm   Esc: cancel"
        if sh > 2 and btn_y >= end_y:
            # The mark is the only sign of the buttons below the screen. A narrow
            # screen cuts the hint, so the mark has its own place at the end.
            put(stdscr, sh - 2, max(2, sw - 8), "v more")
            put(stdscr, sh - 2, 2, hint[: max(0, sw - 11)])
        elif sh > 2:
            put(stdscr, sh - 2, 2, hint[: sw - 3])

        if self._error and sh > 1:
            put(
                stdscr,
                sh - 1,
                2,
                self._error[: sw - 3],
                pair(colors.ERROR) | curses.A_BOLD,
            )

        if cursor_y >= 0:
            set_cursor(1)
            try:
                stdscr.move(cursor_y, cursor_x)
            except curses.error:
                pass
        else:
            set_cursor(0)

        stdscr.refresh()

    def text_key(self, idx: int, key: int | str) -> None:
        buf = self._state[idx]
        cursor = self._cursors[idx]

        if isinstance(key, str):
            if key.isprintable() and not isinstance(self.fields[idx], IntField):
                buf.insert(cursor, key)
                cursor += 1
        elif (moved := edit_buffer(buf, cursor, key)) is not None:
            cursor = moved
        elif 32 <= key < 127:
            ch = chr(key)
            # IntField accepts digits and a leading minus sign only
            if (
                not isinstance(self.fields[idx], IntField)
                or ch.isdigit()
                or (ch == "-" and not buf)
            ):
                buf.insert(cursor, ch)
                cursor += 1

        self._cursors[idx] = cursor

    def collect(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for f, state in zip(self.fields, self._state):
            if isinstance(f, SectionField):
                continue
            if isinstance(f, ChoiceField):
                result[f.key] = f.choices[state] if f.choices else ""
            elif isinstance(f, IntField):
                s = "".join(state).strip()
                if not s:
                    result[f.key] = None if f.optional else 0
                    continue
                try:
                    result[f.key] = int(s)
                except ValueError:
                    result[f.key] = s  # validate() shows the error.
            elif isinstance(f, BoolField):
                result[f.key] = state
            elif isinstance(f, ListField):
                result[f.key] = list(state)
            else:
                result[f.key] = "".join(state)
        return result

    def validate(self, data: dict[str, Any]) -> str:
        """Return first validation error string, or empty string if OK."""
        self._field_errors = [""] * len(self.fields)
        for i, f in enumerate(self.fields):
            if isinstance(f, SectionField):
                continue
            if isinstance(f, IntField):
                val = data.get(f.key)
                if val is None and f.optional:
                    err = ""
                elif not isinstance(val, int):
                    err = f'"{f.label}" must be a whole number'
                elif f.min_val is not None and val < f.min_val:
                    err = f'"{f.label}" must be at least {f.min_val}'
                elif f.max_val is not None and val > f.max_val:
                    err = f'"{f.label}" must be at most {f.max_val}'
                else:
                    err = ""
                if err:
                    self._field_errors[i] = err
                    return err
        return ""


def run_until_saved(form: Form, save: Callable[[dict[str, Any]], object]) -> bool:
    """
    Run form until save() accepts its result, and return True. Return False when the
    user cancels. After an error, the form opens again with the input of the user.
    """
    while True:
        result = form.run()
        if result is None:
            return False
        try:
            save(result)
            return True
        except Exception as e:
            error_dialog(form.stdscr, e)
