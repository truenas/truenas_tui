import configparser
import os
import stat
import sys

__all__ = ("DEFAULT_CONFIG_PATH", "Config", "ConfigError")


DEFAULT_CONFIG_PATH = os.path.expanduser("~/.config/truenas_tui.conf")


class ConfigError(ValueError):
    """The config file has a syntax error, or a value in it cannot be used."""


class Config:
    """
    Reads TUI configuration from an INI-style config file.

    Expected format::

        [truenas]
        ; Omit server for a local AF_UNIX connection.
        server = 192.168.1.108
        username = admin
        api_key_path = /path/to/api.key
        ; Set false only for a self-signed certificate.
        verify_ssl = true
    """

    def __init__(self, path: str | None = None) -> None:
        self.path = path or DEFAULT_CONFIG_PATH
        # A value can hold a per cent sign, such as a path, and the file has no
        # use for the interpolation that would then fail when we read the value.
        self._parser = configparser.ConfigParser(interpolation=None)
        try:
            read = self._parser.read(self.path)
        except (configparser.Error, OSError, UnicodeDecodeError) as e:
            # The parser puts the file, the line and the text on three lines, and
            # the console shows the whole of it in the middle of a sentence.
            detail = str(e).splitlines()[0].rstrip(".")
            # The parser prefixes some of its messages with the file and the line,
            # which this sentence gives already.
            if "]: " in detail:
                detail = detail.partition("]: ")[2]
            line = getattr(e, "lineno", None)
            where = f" at line {line}" if line else ""
            raise ConfigError(
                f"The config file {self.path} is not valid{where}: {detail}"
            ) from e
        # read() leaves out a file it cannot open, and a file that is not there
        # means a local connection.
        if not read and os.path.exists(self.path):
            raise ConfigError(f"The config file {self.path} cannot be read")

    @property
    def server(self) -> str | None:
        """Remote server address, or None for local AF_UNIX."""
        return self._parser.get("truenas", "server", fallback=None) or None

    @property
    def username(self) -> str | None:
        return self._parser.get("truenas", "username", fallback=None)

    @property
    def api_key_path(self) -> str | None:
        return self._parser.get("truenas", "api_key_path", fallback=None)

    @property
    def verify_ssl(self) -> bool:
        """Whether to verify the server's TLS certificate.  Defaults to True."""
        return self._parser.getboolean("truenas", "verify_ssl", fallback=True)

    def get_api_key(self) -> str | None:
        """Return raw API key string from api_key_path file, or None."""
        path = self.api_key_path
        if not path:
            return None
        self.check_key_permissions(path)
        try:
            with open(path) as f:
                return f.read().strip()
        except OSError as e:
            raise ConfigError(
                f"Cannot read the API key file {path}: {e.strerror}"
            ) from e

    @staticmethod
    def check_key_permissions(path: str) -> None:
        """Warn if the key file is readable by group or others."""
        try:
            mode = os.stat(path).st_mode
        except OSError:
            return  # get_api_key() reports the error.
        if mode & (stat.S_IRWXG | stat.S_IRWXO):
            print(
                f"WARNING: API key file {path!r} has loose permissions "
                f"(mode {oct(stat.S_IMODE(mode))}).  "
                f"It should be readable only by the owner (chmod 0600).",
                file=sys.stderr,
            )
