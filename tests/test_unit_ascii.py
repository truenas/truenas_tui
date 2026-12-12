"""The menu shows only ASCII text, because a serial terminal can be in a mode that is not UTF-8."""

import ast
from pathlib import Path

import truenas_tui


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
