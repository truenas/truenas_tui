"""
TrueNAS session management.

Handles:
- Connecting via AF_UNIX (local) or wss:// (remote, always api/current)
- auth.me → user info, privilege roles, TUI preferences
"""

import errno
from typing import Any

from truenas_api_client import Client
from truenas_api_client.exc import ClientException

from .config import Config
from .tui_preferences import TUI_PREFERENCES_KEY, TuiPreferences

__all__ = ("Session",)


class Session:
    """
    Maintains a single long-lived API client connection for the TUI.

    Attributes
    ----------
    me          : dict           – full auth.me response
    system_info : dict           – full system.info response
    tui_prefs   : TuiPreferences – per-user TUI preferences
    """

    def __init__(self, config: Config) -> None:
        self.config = config
        self._client: Client | None = None
        self.me: dict[str, Any] = {}
        self.system_info: dict[str, Any] = {}
        self.tui_prefs = TuiPreferences()

    def connect(self) -> None:
        """Open the client connection, authenticate, and fetch metadata."""
        self.open_client()
        try:
            self.fetch_metadata()
        except Exception:
            self.close()
            raise

    def open_client(self) -> None:
        if self.config.server:
            self.connect_remote(self.config)
        else:
            self.connect_local()

    def connect_remote(self, cfg: Config) -> None:
        username = cfg.username
        api_key = cfg.get_api_key()
        if username is None or api_key is None:
            raise ValueError(
                "A remote connection needs username and api_key_path in the config file"
            )
        url = f"wss://{cfg.server}/api/current"
        client = Client(url, verify_ssl=cfg.verify_ssl)
        client.__enter__()  # type: ignore[no-untyped-call]
        try:
            client.login_with_api_key(username, api_key)
        except Exception:
            client.__exit__(None, None, None)  # type: ignore[no-untyped-call]
            raise
        # Keep the client only after the login, so that call() connects again.
        self._client = client

    def connect_local(self) -> None:
        self._client = Client()
        self._client.__enter__()  # type: ignore[no-untyped-call]

    def connected(self) -> Client:
        """The open client, or an error when there is no connection."""
        if self._client is None:
            raise RuntimeError("Session is not connected")
        return self._client

    def fetch_metadata(self) -> None:
        """Populate me, system_info and the TUI preferences."""
        client = self.connected()
        self.me = client.call("auth.me")
        self.system_info = client.call("system.info")

        # FULL_ADMIN and SHARING_ADMIN include all the READ roles of READONLY_ADMIN.
        # The menu does not support a user with only granular roles, such as an API
        # key with one write role.
        required = {"FULL_ADMIN", "SHARING_ADMIN", "READONLY_ADMIN"}
        roles = self.me.get("privilege", {}).get("roles", set())
        if not (roles & required):
            raise PermissionError(
                f"Insufficient privileges.  This TUI requires at least "
                f"READONLY_ADMIN (or FULL_ADMIN / SHARING_ADMIN).  "
                f"Current roles: {', '.join(sorted(roles)) or 'none'}"
            )

        attrs = self.me.get("attributes", {})
        self.tui_prefs = TuiPreferences.from_dict(attrs.get(TUI_PREFERENCES_KEY) or {})

    def close(self) -> None:
        if self._client is not None:
            try:
                self._client.__exit__(None, None, None)  # type: ignore[no-untyped-call]
            except Exception:
                pass
            self._client = None

    def call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        """
        Call the API. When the connection is lost, close the client and raise the
        error. The next call connects again.
        """
        if self._client is None:
            # The connection was lost, or the last attempt to connect failed, for
            # example while middleware started.
            self.open_client()
        try:
            return self.connected().call(method, *args, **kwargs)
        except ClientException as e:
            # Do not send the call again. Middleware can have run it before the
            # connection was lost, and a second create makes a second object.
            if e.errno == errno.ECONNABORTED:
                self.close()
            raise

    @property
    def username(self) -> str:
        return str(self.me.get("pw_name", "unknown"))

    @property
    def roles(self) -> set[str]:
        return set(self.me.get("privilege", {}).get("roles", set()))

    @property
    def role_label(self) -> str:
        roles = self.roles
        for label in ("FULL_ADMIN", "SHARING_ADMIN", "READONLY_ADMIN"):
            if label in roles:
                return label
        return "CUSTOM"

    @property
    def hostname(self) -> str:
        return str(self.system_info.get("hostname", "unknown"))

    @property
    def version(self) -> str:
        return str(self.system_info.get("version", "unknown"))
