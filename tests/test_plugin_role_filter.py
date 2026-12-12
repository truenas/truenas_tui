"""
Plugin visibility by mode and LOCAL_ONLY flag.

Tests menu_plugins() over DEFAULT_MENU and LEGACY_MENU, verifying:
  - Default mode: the three top-level plugins, regardless of connection type
  - Legacy mode: the midcli order, without LOCAL_ONLY plugins on remote sessions
  - Legacy mode with no local administrator: the midcli setup item, no OTP
"""

from truenas_tui.main import DEFAULT_MENU, LEGACY_MENU, menu_plugins
from truenas_tui.plugins.legacy_linux_shell.view import LinuxShellPlugin


def session(server, has_admin=True):
    class Cfg:
        pass

    class Sess:
        config = Cfg()

        def call(self, method):
            assert method == "user.has_local_administrator_set_up"
            return has_admin

    s = Sess()
    s.config.server = server
    return s


def menu_names(server, menu_mode: bool, has_admin=True) -> list[str]:
    names = []
    for p in menu_plugins(session(server, has_admin), menu_mode):
        names.append(type(p).__name__)
    return names


class TestLocalOnlyFiltering:
    def test_shells_hidden_when_server_set(self):
        names = menu_names("192.168.1.1", menu_mode=True)
        assert "LinuxShellPlugin" not in names

    def test_shells_visible_when_server_none(self):
        names = menu_names(None, menu_mode=True)
        assert "LinuxShellPlugin" in names

    def test_shell_plugins_are_local_only(self):
        assert LinuxShellPlugin.LOCAL_ONLY is True


class TestLegacyOrder:
    def test_remote_legacy_order(self):
        assert menu_names("192.168.1.108", menu_mode=True) == [
            "NetworkInterfacePlugin",
            "NetworkSettingsPlugin",
            "StaticRoutesPlugin",
            "PasswordPlugin",
            "OnetimePasswordPlugin",
            "ResetConfigPlugin",
            "RebootPlugin",
            "ShutdownPlugin",
        ]

    def test_local_legacy_order(self):
        assert menu_names(None, menu_mode=True) == [
            "NetworkInterfacePlugin",
            "NetworkSettingsPlugin",
            "StaticRoutesPlugin",
            "PasswordPlugin",
            "OnetimePasswordPlugin",
            "ResetConfigPlugin",
            "LinuxShellPlugin",
            "RebootPlugin",
            "ShutdownPlugin",
        ]

    def test_no_local_administrator(self):
        assert menu_names(None, menu_mode=True, has_admin=False) == [
            "NetworkInterfacePlugin",
            "NetworkSettingsPlugin",
            "StaticRoutesPlugin",
            "SetupAdministratorPlugin",
            "ResetConfigPlugin",
            "LinuxShellPlugin",
            "RebootPlugin",
            "ShutdownPlugin",
        ]

    def test_legacy_menu_has_nine_items(self):
        assert len(LEGACY_MENU) == 9

    def test_power_and_settings_plugins_not_in_legacy_menu(self):
        names = menu_names(None, menu_mode=True)
        assert "PowerControlPlugin" not in names
        assert "TuiSettingsPlugin" not in names


class TestDefaultMode:
    def test_default_order(self):
        assert menu_names("192.168.1.108", menu_mode=False) == [
            "NetworkPlugin",
            "MyAccountPlugin",
            "PowerControlPlugin",
        ]

    def test_default_local_same_as_remote(self):
        assert menu_names(None, menu_mode=False) == menu_names("192.168.1.108", False)

    def test_legacy_plugins_absent_in_default_mode(self):
        names = menu_names("192.168.1.108", menu_mode=False)
        for cls in LEGACY_MENU:
            assert cls.__name__ not in names

    def test_settings_plugin_absent_in_default_mode(self):
        assert "TuiSettingsPlugin" not in menu_names("192.168.1.108", menu_mode=False)


def test_menus_do_not_overlap():
    assert not set(DEFAULT_MENU) & set(LEGACY_MENU)
    assert len(LEGACY_MENU) == len(set(LEGACY_MENU))


def test_all_plugins_have_required_attributes():
    for cls in DEFAULT_MENU + LEGACY_MENU:
        instance = cls()
        assert hasattr(instance, "LABEL")
        assert hasattr(instance, "DESCRIPTION")
        assert hasattr(instance, "REQUIRED_WRITE_ROLES")
        assert hasattr(instance, "LOCAL_ONLY")
