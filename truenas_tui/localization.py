"""
Translation lookup.

Each language ships as truenas_tui/i18n/<lang>.json, a flat dict mapping the
English source string to its translation.  setup_locale() loads one language
and TRANSLATE() looks strings up in it, returning the source text when there
is no translation.
"""

from collections.abc import Mapping
import json
import pathlib
from types import MappingProxyType

__all__ = ("I18N_DIR", "TRANSLATE", "setup_locale", "table")


I18N_DIR = pathlib.Path(__file__).parent / "i18n"

table: Mapping[str, str] = MappingProxyType({})


def setup_locale(language: str) -> None:
    """Load translations for *language*; English or an unknown code loads none."""
    global table
    try:
        path = I18N_DIR / f"{language}.json"
        table = MappingProxyType(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        table = MappingProxyType({})


def TRANSLATE(message: str) -> str:
    return table.get(message) or message
