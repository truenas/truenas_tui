"""Per-user TUI preferences stored under auth.me['attributes']['tui_preferences']."""

from __future__ import annotations

from collections.abc import Container
from dataclasses import dataclass
from typing import Any

__all__ = (
    "TUI_PREFERENCES_KEY",
    "VALID_STARTUP_VIEWS",
    "VALID_THEMES",
    "TuiPreferences",
    "pick",
)


TUI_PREFERENCES_KEY = "tui_preferences"
VALID_THEMES = frozenset({"default", "dark", "high_contrast"})
VALID_STARTUP_VIEWS = frozenset({"sysinfo", "menu"})


def pick(value: object, allowed: Container[str], default: str) -> str:
    return value if isinstance(value, str) and value in allowed else default


@dataclass(slots=True, kw_only=True, frozen=True)
class TuiPreferences:
    theme: str = "default"
    startup_view: str = "sysinfo"

    @classmethod
    def from_dict(cls, d: Any) -> TuiPreferences:
        """
        Make preferences from d. A value that is not valid gives the default.

        auth.set_attribute takes any JSON, so d is whatever was last written under
        the key and does not have to be a dictionary at all.
        """
        if not isinstance(d, dict):
            d = {}
        return cls(
            theme=pick(d.get("theme"), VALID_THEMES, "default"),
            startup_view=pick(d.get("startup_view"), VALID_STARTUP_VIEWS, "sysinfo"),
        )
