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
    for block in readme.read_text().split("```")[1::2]:
        # A block that holds the header row is a picture of the screen. The
        # others are file trees and commands, where an arrow is prose.
        if "TrueNAS 25.10.0" not in block:
            continue
        for line in block.splitlines():
            for char in line:
                if ord(char) > 127 and char != "│":
                    offenders.append((char, line))
    assert offenders == []


def test_the_description_in_the_readme_is_the_one_the_plugin_holds():
    readme = Path(__file__).resolve().parent.parent / "README.md"
    text = readme.read_text()
    for line in NetworkSettingsPlugin.DESCRIPTION.splitlines():
        if line.strip().startswith("- "):
            assert line.strip() in text, line
