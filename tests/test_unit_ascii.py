"""The menu shows only ASCII text, because a serial terminal can be in a mode that is not UTF-8."""

import ast
from pathlib import Path

import truenas_tui
from truenas_tui.plugins.network_settings.view import NetworkSettingsPlugin


def test_menu_text_is_ascii():
    found = []
    for path in Path(truenas_tui.__file__).parent.rglob("*.py"):
        tree = ast.parse(path.read_text())
        docstrings = set()
        for node in ast.walk(tree):
            if isinstance(
                node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
            ) and ast.get_docstring(node, clean=False):
                docstrings.add(id(node.body[0].value))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and not node.value.isascii()
                and id(node) not in docstrings
            ):
                found.append(f"{path.name}:{node.lineno} {node.value!r}")
    assert found == []


def test_the_screen_mock_ups_of_the_readme_are_ascii():
    """
    The menu draws ASCII only, so a mock-up of a screen may not hold a
    character the menu cannot draw. The divider is the one exception, because
    the code draws it with ACS_VLINE.
    """
    readme = Path(__file__).resolve().parent.parent / "README.md"
    offenders = []
    screens = 0
    for block in readme.read_text().split("```")[1::2]:
        # A block that holds the header row is a picture of the screen. The
        # others are file trees and commands, where an arrow is prose.
        if "TrueNAS 27.0.0" not in block:
            continue
        screens += 1
        for line in block.splitlines():
            for char in line:
                if ord(char) > 127 and char != "│":
                    offenders.append((char, line))
    assert screens, "The README has no screen mock-up"
    assert offenders == []


def test_the_description_in_the_readme_is_the_one_the_plugin_holds():
    readme = Path(__file__).resolve().parent.parent / "README.md"
    text = readme.read_text()
    for line in NetworkSettingsPlugin.DESCRIPTION.splitlines():
        if line.strip().startswith("- "):
            assert line.strip() in text, line


def test_the_information_pane_of_the_readme_wraps_where_the_code_wraps():
    """
    The mock-up shows a value that needs two rows, and the row it breaks on is
    the thing a reader checks it against.
    """
    from unittest.mock import MagicMock, patch

    from main_view_helpers import make_session, make_view
    from truenas_tui.main import DEFAULT_MENU
    from truenas_tui.tui.system_info import draw_system_info

    stdscr = MagicMock()
    si = {
        "model": "Intel(R) Xeon(R) E-2136",
        "physical_cores": 6,
        "cores": 12,
        "physmem": 64 * 1024**3,
        "ecc_memory": True,
    }
    # The mock-up is the default menu at 80 columns. The view puts the pane at its
    # divider, and the width of the pane decides where the value breaks.
    view = make_view(stdscr, make_session(), [plugin() for plugin in DEFAULT_MENU])
    with patch("truenas_tui.tui.system_info.pair", return_value=0):
        draw_system_info(stdscr, si, 2, 22, view.divider_x(80), 80)
    drawn = [c.args[2] for c in stdscr.addstr.call_args_list if len(c.args) > 2]
    readme = (Path(__file__).resolve().parent.parent / "README.md").read_text()
    for row in drawn:
        if "Xeon" in row or "threads" in row:
            assert row.strip() in readme, row
