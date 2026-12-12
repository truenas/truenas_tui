import curses
from dataclasses import asdict

from truenas_tui.plugins.base import BasePlugin
from truenas_tui.session import Session
from truenas_tui.tui.colors import init_colors
from truenas_tui.tui.dialogs import error_dialog, message_dialog
from truenas_tui.tui.forms import ChoiceField, Form, SectionField
from truenas_tui.tui_preferences import (
    TUI_PREFERENCES_KEY,
    VALID_STARTUP_VIEWS,
    VALID_THEMES,
    TuiPreferences,
)

__all__ = (
    "STARTUP_CHOICES",
    "THEME_CHOICES",
    "TuiSettingsPlugin",
)


THEME_CHOICES = tuple(sorted(VALID_THEMES))
STARTUP_CHOICES = tuple(sorted(VALID_STARTUP_VIEWS))


class TuiSettingsPlugin(BasePlugin):
    LABEL = "Text UI settings"
    DESCRIPTION = (
        "Customise the TrueNAS TUI for your user account.\n\n"
        "  • Theme: default (blue), dark (green), high-contrast\n"
        "  • Startup view: system info pane or menu description\n\n"
        "Settings are saved to your account and persist across\n"
        "sessions on any client."
    )

    def run(self, stdscr: curses.window, session: Session) -> None:
        p = session.tui_prefs
        fields = [
            SectionField(key="", label="Appearance"),
            ChoiceField(
                key="theme",
                label="Theme",
                choices=THEME_CHOICES,
                value=THEME_CHOICES.index(p.theme),
            ),
            SectionField(key="", label="Startup"),
            ChoiceField(
                key="startup_view",
                label="Startup view",
                choices=STARTUP_CHOICES,
                value=STARTUP_CHOICES.index(p.startup_view),
            ),
        ]

        result = Form(stdscr, "Text UI settings", fields).run()
        if result is None:
            return

        new_prefs = TuiPreferences(**result)
        try:
            session.call("auth.set_attribute", TUI_PREFERENCES_KEY, asdict(new_prefs))
        except Exception as e:
            error_dialog(stdscr, e)
            return

        # Change the session only after middleware saved the preferences.
        session.tui_prefs = new_prefs
        if new_prefs.theme != p.theme:
            init_colors(new_prefs.theme)

        message_dialog(
            stdscr,
            "Settings Saved",
            "TUI preferences saved.\nTheme changes take effect immediately.",
        )
