"""Unit tests for truenas_tui/session.py."""

import errno
from unittest.mock import MagicMock, patch

import pytest
from truenas_api_client.exc import ClientException

from truenas_tui.session import Session
from truenas_tui.tui_preferences import TUI_PREFERENCES_KEY, TuiPreferences


class MockConfig:
    server = "192.168.1.108"
    username = "admin"
    verify_ssl = False

    def get_api_key(self):
        return "test-api-key"


class LocalConfig:
    server = None
    username = "root"
    verify_ssl = True

    def get_api_key(self):
        return None


def make_me(roles=None, tui_prefs=None):
    attrs = {}
    if tui_prefs is not None:
        attrs[TUI_PREFERENCES_KEY] = tui_prefs
    return {
        "pw_name": "admin",
        "privilege": {"roles": set(roles or {"FULL_ADMIN"})},
        "attributes": attrs,
    }


def make_sysinfo(version="27.0.0", hostname="testnas"):
    return {"version": version, "hostname": hostname}


def test_init_defaults():
    cfg = MockConfig()
    session = Session(cfg)
    assert session.config is cfg
    assert session._client is None
    assert session.me == {}
    assert session.system_info == {}
    assert session.tui_prefs == TuiPreferences()


def test_username_from_me():
    session = Session(MockConfig())
    session.me = make_me()
    assert session.username == "admin"


def test_username_fallback():
    session = Session(MockConfig())
    session.me = {}
    assert session.username == "unknown"


def test_roles_from_me():
    session = Session(MockConfig())
    session.me = make_me(roles={"FULL_ADMIN", "NETWORK_INTERFACE_READ"})
    assert "FULL_ADMIN" in session.roles
    assert "NETWORK_INTERFACE_READ" in session.roles


def test_roles_empty():
    session = Session(MockConfig())
    session.me = {}
    assert session.roles == set()


def test_role_label_full_admin():
    session = Session(MockConfig())
    session.me = make_me(roles={"FULL_ADMIN"})
    assert session.role_label == "FULL_ADMIN"


def test_role_label_sharing_admin():
    session = Session(MockConfig())
    session.me = make_me(roles={"SHARING_ADMIN"})
    assert session.role_label == "SHARING_ADMIN"


def test_role_label_readonly_admin():
    session = Session(MockConfig())
    session.me = make_me(roles={"READONLY_ADMIN"})
    assert session.role_label == "READONLY_ADMIN"


def test_role_label_custom():
    session = Session(MockConfig())
    session.me = make_me(roles={"SOME_CUSTOM_ROLE"})
    assert session.role_label == "CUSTOM"


def test_hostname_from_sysinfo():
    session = Session(MockConfig())
    session.system_info = make_sysinfo(hostname="bobnas")
    assert session.hostname == "bobnas"


def test_hostname_fallback():
    session = Session(MockConfig())
    session.system_info = {}
    assert session.hostname == "unknown"


def test_version_from_sysinfo():
    session = Session(MockConfig())
    session.system_info = make_sysinfo(version="TrueNAS-27.0.0")
    assert session.version == "TrueNAS-27.0.0"


def test_version_fallback():
    session = Session(MockConfig())
    session.system_info = {}
    assert session.version == "unknown"


def test_close_exits_client():
    session = Session(MockConfig())
    mock_client = MagicMock()
    session._client = mock_client

    session.close()

    mock_client.__exit__.assert_called_once_with(None, None, None)
    assert session._client is None


def test_close_suppresses_exception():
    session = Session(MockConfig())
    mock_client = MagicMock()
    mock_client.__exit__.side_effect = RuntimeError("network gone")
    session._client = mock_client

    # Should not raise
    session.close()
    assert session._client is None


def test_close_noop_when_no_client():
    session = Session(MockConfig())
    session._client = None
    # Should not raise
    session.close()


def test_connect_remote_creates_client():
    cfg = MockConfig()
    session = Session(cfg)
    mock_client = MagicMock()

    with patch("truenas_tui.session.Client", return_value=mock_client) as MockClient:
        session.connect_remote(cfg)

    MockClient.assert_called_once_with(
        "wss://192.168.1.108/api/current", verify_ssl=False
    )
    mock_client.__enter__.assert_called_once()
    mock_client.login_with_api_key.assert_called_once_with("admin", "test-api-key")
    assert session._client is mock_client


def test_connect_closes_the_client_when_the_metadata_fails():
    """main.connect() tries again five times, and each attempt opens a client."""
    session = Session(LocalConfig())
    client = MagicMock()
    client.call.side_effect = TimeoutError("middleware is still starting")
    with patch("truenas_tui.session.Client", return_value=client):
        with pytest.raises(TimeoutError):
            session.connect()

    client.__exit__.assert_called_once_with(None, None, None)
    assert session._client is None


def test_connect_local_creates_client():
    cfg = LocalConfig()
    session = Session(cfg)
    mock_client = MagicMock()

    with patch("truenas_tui.session.Client", return_value=mock_client) as MockClient:
        session.connect_local()

    # Called with no args for local AF_UNIX connection
    MockClient.assert_called_once_with()
    mock_client.__enter__.assert_called_once()
    assert session._client is mock_client


def test_fetch_metadata_sets_attrs():
    session = Session(MockConfig())
    mock_client = MagicMock()
    me = make_me(roles={"FULL_ADMIN"})
    sysinfo = make_sysinfo(version="27.0.0", hostname="nas1")
    mock_client.call.side_effect = [me, sysinfo]
    session._client = mock_client

    session.fetch_metadata()

    assert [c.args for c in mock_client.call.call_args_list] == [
        ("auth.me",),
        ("system.info",),
    ]
    assert session.me["pw_name"] == "admin"
    assert session.system_info["hostname"] == "nas1"


def test_fetch_metadata_insufficient_role():
    session = Session(MockConfig())
    mock_client = MagicMock()
    me = make_me(roles={"SOME_CUSTOM_ROLE"})
    sysinfo = make_sysinfo()
    mock_client.call.side_effect = [me, sysinfo]
    session._client = mock_client

    with pytest.raises(PermissionError):
        session.fetch_metadata()


def test_call_delegates_to_client():
    session = Session(MockConfig())
    mock_client = MagicMock()
    mock_client.call.return_value = {"result": "ok"}
    session._client = mock_client

    result = session.call("some.method", "arg1", key="val")

    mock_client.call.assert_called_once_with("some.method", "arg1", key="val")
    assert result == {"result": "ok"}


def test_fetch_metadata_existing_tui_prefs_deserialized():
    """Stored preferences go through from_dict, and auth.set_attribute is not called."""
    stored = {"theme": "dark", "startup_view": "menu"}
    session = Session(MockConfig())
    mock_client = MagicMock()
    me = make_me(roles={"FULL_ADMIN"}, tui_prefs=stored)
    sysinfo = make_sysinfo()
    mock_client.call.side_effect = [me, sysinfo]
    session._client = mock_client

    session.fetch_metadata()

    assert session.tui_prefs.theme == "dark"
    assert session.tui_prefs.startup_view == "menu"
    assert mock_client.call.call_count == 2


@pytest.mark.parametrize(
    "config, connect", [(MockConfig, "connect_remote"), (LocalConfig, "connect_local")]
)
def test_call_connects_again_on_the_next_call_after_econnaborted(config, connect):
    """The call is not sent again, because middleware can have run it."""
    session = Session(config())

    first_client = MagicMock()
    first_client.call.side_effect = ClientException(
        "connection aborted", errno.ECONNABORTED
    )
    session._client = first_client

    second_client = MagicMock()
    second_client.call.return_value = {"result": "ok"}

    def fake_connect(*args):
        session._client = second_client

    with patch.object(session, connect, side_effect=fake_connect) as connect_mock:
        with pytest.raises(ClientException):
            session.call("staticroute.create", {})
        connect_mock.assert_not_called()
        first_client.__exit__.assert_called_once_with(None, None, None)
        assert session.call("system.info") == {"result": "ok"}

    first_client.call.assert_called_once()


def test_call_connects_when_the_last_reconnect_failed():
    session = Session(LocalConfig())
    old_client = MagicMock()
    old_client.call.side_effect = ClientException(
        "connection aborted", errno.ECONNABORTED
    )
    session._client = old_client
    new_client = MagicMock()
    new_client.call.return_value = "pong"

    # The connection is lost at the first call. Middleware is still starting at the
    # second call, and is ready at the third.
    with patch(
        "truenas_tui.session.Client", side_effect=[FileNotFoundError(), new_client]
    ):
        with pytest.raises(ClientException):
            session.call("core.ping")
        with pytest.raises(FileNotFoundError):
            session.call("core.ping")
        assert session.call("core.ping") == "pong"


def test_connect_remote_keeps_no_client_when_the_login_fails():
    cfg = MockConfig()
    session = Session(cfg)
    mock_client = MagicMock()
    mock_client.login_with_api_key.side_effect = ClientException("not ready")

    with patch("truenas_tui.session.Client", return_value=mock_client):
        with pytest.raises(ClientException):
            session.connect_remote(cfg)

    assert session._client is None
    mock_client.__exit__.assert_called_once_with(None, None, None)


def test_fetch_metadata_takes_preferences_that_are_not_a_dict():
    """A stored attribute of the wrong type must not stop the connection."""
    session = Session(MockConfig())
    mock_client = MagicMock()
    me = make_me(roles={"FULL_ADMIN"})
    me["attributes"] = {TUI_PREFERENCES_KEY: "dark"}
    mock_client.call.side_effect = [me, make_sysinfo()]
    session._client = mock_client

    session.fetch_metadata()

    assert session.tui_prefs == TuiPreferences()


def test_role_label_names_the_role_that_can_do_the_most():
    """
    auth.me reports the roles a privilege grants, without expanding what each
    one includes, but a user in two groups gets the union of both privileges.
    So one session can hold two of these names, and the label is the first that
    the loop finds.
    """
    session = Session(MockConfig())
    session.me = make_me(roles={"SHARING_ADMIN", "READONLY_ADMIN"})
    assert session.role_label == "SHARING_ADMIN"

    session.me = make_me(roles={"READONLY_ADMIN", "FULL_ADMIN"})
    assert session.role_label == "FULL_ADMIN"
