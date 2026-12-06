import curses
from dataclasses import asdict

from truenas_tui.localization import TRANSLATE, setup_locale
from truenas_tui.plugins.base import BasePlugin
from truenas_tui.session import Session
from truenas_tui.tui import format_error
from truenas_tui.tui.colors import init_colors
from truenas_tui.tui.dialogs import message_dialog
from truenas_tui.tui.forms import ChoiceField, Form, SectionField
from truenas_tui.tui_preferences import (
    LANGUAGES,
    TUI_PREFERENCES_KEY,
    VALID_STARTUP_VIEWS,
    VALID_THEMES,
    TuiPreferences,
)

__all__ = (
    "LANG_CODES",
    "LANG_LABELS",
    "STARTUP_CHOICES",
    "THEME_CHOICES",
    "TuiSettingsPlugin",
)


THEME_CHOICES = tuple(sorted(VALID_THEMES))
STARTUP_CHOICES = tuple(sorted(VALID_STARTUP_VIEWS))
LANG_CODES = tuple(LANGUAGES)
LANG_LABELS = tuple(LANGUAGES.values())


class TuiSettingsPlugin(BasePlugin):
    LABEL = "Text UI settings"
    DESCRIPTION = (
        "Customise the TrueNAS TUI for your user account.\n\n"
        "  • Theme: default (blue), dark (green), high-contrast\n"
        "  • Startup view: system info pane or menu description\n"
        "  • Language\n\n"
        "Settings are saved to your account and persist across\n"
        "sessions on any client."
    )

    def run(self, stdscr: curses.window, session: Session) -> None:
        p = session.tui_prefs
        fields = [
            SectionField(key="", label=TRANSLATE("Appearance")),
            ChoiceField(
                key="theme",
                label=TRANSLATE("Theme"),
                choices=THEME_CHOICES,
                value=THEME_CHOICES.index(p.theme),
            ),
            SectionField(key="", label=TRANSLATE("Startup")),
            ChoiceField(
                key="startup_view",
                label=TRANSLATE("Startup view"),
                choices=STARTUP_CHOICES,
                value=STARTUP_CHOICES.index(p.startup_view),
            ),
            SectionField(key="", label=TRANSLATE("Locale")),
            ChoiceField(
                key="language",
                label=TRANSLATE("Language"),
                choices=LANG_CODES,
                labels=LANG_LABELS,
                value=LANG_CODES.index(p.language),
            ),
        ]

        result = Form(stdscr, TRANSLATE("Text UI settings"), fields).run()
        if result is None:
            return

        new_prefs = TuiPreferences(**result)
        try:
            session.call("auth.set_attribute", TUI_PREFERENCES_KEY, asdict(new_prefs))
        except Exception as e:
            message_dialog(stdscr, TRANSLATE("Error"), format_error(e))
            return

        # Session prefs and side effects only after successful persist
        session.tui_prefs = new_prefs
        if new_prefs.language != p.language:
            setup_locale(new_prefs.language)
        if new_prefs.theme != p.theme:
            init_colors(new_prefs.theme)

        message_dialog(
            stdscr,
            TRANSLATE("Settings Saved"),
            TRANSLATE(
                "TUI preferences saved.\n"
                "Theme and locale changes take effect immediately."
            ),
        )
