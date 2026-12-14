# truenas-tui

Terminal User Interface for TrueNAS, written in Python 3 using stdlib `curses`.

---

## Running

Requires Python 3.11 or newer and `truenas-api-client`, which is not on PyPI and is
installed from GitHub:

```bash
pip install "git+https://github.com/truenas/api_client.git"
```

Installing this package provides the `truenas-tui` command. It also provides the
`cli` and `cli_console` commands that midcli used to provide. `cli` is the same as
`truenas-tui`. `cli_console` always starts in `--menu` mode. From a checkout it can also
be started with `python -m truenas_tui.main`. The command line CLI of midcli was removed,
so `cli -c` only tells the user to use `midclt call`.

```
truenas-tui [--config FILE] [--menu]
```

`--config` selects a config file (default `~/.config/truenas_tui.conf`, see Configuration
below). `--menu` switches to the legacy numbered menu that mirrors `midcli --menu` and keeps
the expect scripts used by automated installs working.

On a TrueNAS system with no config file the TUI connects over the local middleware socket
and needs no credentials.

**Terminals**

- When terminfo has no entry for `TERM`, or the entry cannot move the cursor, the TUI uses
  `xterm-256color`. TrueNAS has no entry for some terminals, such as kitty and Ghostty.
- The menu shows only ASCII text, so that a serial console that is not in UTF-8 mode can
  show it. The TUI draws lines with the line characters of the terminal.
- The TUI draws itself again when the terminal changes size, also in the plugins and the
  dialogs.

**Debian packages**

Each push to `master` builds the `python3-truenas-tui` deb and publishes it in the rolling
`master-nightly` prerelease of this repository. When a `stable/27` branch exists, each push
to it publishes `27-nightly`. `.github/trains.json` lists these branches. The deb has the
version in `debian/changelog` with `+truenas.<date>.<run number>` added, so that each build
can upgrade the build before it.

Each push replaces the deb, so read `manifest.json` to get its file name. Then check the
download with `SHA256SUMS`:

```bash
url=https://github.com/truenas/truenas_tui/releases/download/master-nightly
curl -fL -O "$url/manifest.json" -O "$url/SHA256SUMS"
curl -fL -O "$url/$(jq -r '.debs[0]' manifest.json)"
sha256sum -c --ignore-missing SHA256SUMS
```

---

## Plugin system

### BasePlugin

All plugins subclass `truenas_tui.plugins.base.BasePlugin`.

**Class attributes**

| Attribute | Type | Description |
|-----------|------|-------------|
| `REQUIRED_WRITE_ROLES` | `frozenset[str]` | Middleware roles that can make changes through the plugin. `FULL_ADMIN` can always make changes. Empty means that all users can make changes. The right pane shows Read/Write or Read-only from this value, and the API enforces the real permissions. |
| `LOCAL_ONLY` | `bool` | When `True`, hidden when the session uses a remote TCP connection. Default `False`. |
| `LABEL` | `str` | Menu label. |
| `DESCRIPTION` | `str` | Multi-line description shown in the right pane when the item is selected. |

**Methods**

| Method | Description |
|--------|-------------|
| `can_write(roles)` | Returns `True` if the user's roles permit write operations in this plugin. |
| `get_label(session)` | Returns the menu label. Override for a dynamic label. |
| `get_description()` | Returns the description. |
| `run(stdscr, session)` | Takes over the screen. Must restore terminal state before returning. Subclasses must implement it. |

### Plugin file layout

```
truenas_tui/plugins/<name>/
    __init__.py
    view.py          ← BasePlugin subclass
```

### Plugin registry

`DEFAULT_MENU` and `LEGACY_MENU` in `truenas_tui/main.py` list the plugins for each mode in
menu order. In `--menu` mode the number of an item is its position in `LEGACY_MENU`.
`menu_plugins(session, menu_mode)` makes the plugins for the mode and leaves out the
`LOCAL_ONLY` plugins when the session is remote. `TuiSettingsPlugin` is in neither list, and
the `s` key opens it.

The user must have `FULL_ADMIN`, `SHARING_ADMIN` or `READONLY_ADMIN` to connect. Set
`REQUIRED_WRITE_ROLES` to the middleware role that the API calls of the plugin need.

---

## UI layout

**Default mode** has 3 items on a local or a remote session. It starts in info mode:

```
 TrueNAS 27.0.0 - truenas (local)                      User: admin [FULL_ADMIN]
 Web UI: https://192.168.1.108
>    Network             │ System Information
     My account          │ Version       27.0.0
     Reboot/Shutdown     │ Hostname      truenas
                         │
                         │ Product       TRUENAS-R20
                         │ Serial        A123456
                         │ Manufacturer  iXsystems
                         │
                         │ CPU           Intel(R) Xeon(R) E-2136  (6 cores / 12
                         │               threads)
                         │ Memory        64.0 GiB  ECC
                         │
                         │ Uptime        3 days, 4:12:05
                         │ Load Average  0.25  0.18  0.12
 Up/Down/Enter Navigate/Select   r Refresh   s Settings   ^D/q Quit
```

**Legacy mode** (`--menu`) has 9 items on a local session and 8 on a remote session, because
"Open Linux Shell" is local only. Type a number and Enter, as in midcli. With no local
administrator, item 4 is "Set up local administrator" and the one-time password item is not
shown, as in midcli. This screen shows description mode after `↓`:

```
 TrueNAS 27.0.0 - truenas (local)                      User: admin [FULL_ADMIN]
 Web UI: https://192.168.1.108
  1. Configure network interfaces         │ Configure network settings
> 2. Configure network settings           │ Configure global network settings:
  3. Configure static routes              │
  4. Change local administrator password  │   - Hostname and domain
  5. Create one-time password for "admin" │   - Default IPv4 and IPv6 gateways
  6. Reset configuration to defaults      │   - DNS nameservers (up to three)
  7. Open Linux Shell                     │
  8. Reboot                               │ Changes take effect immediately
  9. Shutdown                             │ after saving.
                                          │
                                          │
                                          │
                                          │ Access: Read/Write
 Enter an option from 1-9:     Up/Down Navigate   r Refresh   Esc Info   ^D Quit
```

The first row shows the version, the host name, the server (`local` for the middleware
socket) and the user with their role. The second row shows the web UI URLs.

**Right-pane modes**

- **Info mode** shows the `system.info` table and refreshes it every 10 seconds. The TUI
  starts in this mode unless the `startup_view` preference is `menu`. `Esc` goes back to it.
- **Description mode** shows the description of the selected item and if the user can make
  changes with it. The arrow keys start this mode.

**Keyboard shortcuts**

| Key | Action |
|-----|--------|
| a number, then `Enter` | Open that menu item, as in midcli (`--menu` mode only). `Backspace` corrects the number |
| `↑` / `↓` | Move selection |
| `Enter` | Open the selected item. In `--menu` mode `Enter` only draws the screen again, as midcli prints its prompt again, until you use the arrow keys or open an item |
| `r` | Refresh the system info and the web UI URLs, and draw the screen again |
| `s` | Open TUI Settings (default mode only) |
| `Esc` | Return to info mode |
| `q` | Quit (default mode only) |
| `Ctrl+D` | Quit |

In `--menu` mode the footer shows `Enter an option from 1-N:` so the expect scripts used by
automated installs keep working. Default mode has no numbered prompt.

---

## TUI preferences

Press `s` in default mode to open the settings form. Preferences are stored on the user
account under `auth.me → attributes.tui_preferences` (written with `auth.set_attribute`), so
they follow the user to any client.

| Key | Values | Default |
|-----|--------|---------|
| `theme` | `default`, `dark`, `high_contrast` | `default` |
| `startup_view` | `sysinfo`, `menu` | `sysinfo` |

Unknown keys are ignored and invalid values fall back to the defaults when loaded.

---

## Adding a new plugin

1. Create `truenas_tui/plugins/<name>/` with `__init__.py` and `view.py`.

2. In **`view.py`**, subclass `BasePlugin`, set `REQUIRED_WRITE_ROLES`, `LABEL` and
   `DESCRIPTION`, and implement `run(stdscr, session)`.

   Forms are built from the field classes in `truenas_tui/tui/forms.py` (`FormField`,
   `BoolField`, `ChoiceField`, `IntField`, `ListField`, `SectionField`). They are frozen,
   keyword-only dataclasses, so construct them with named arguments:
   ```python
   fields = [
       SectionField(key="", label="Network"),
       FormField(key="hostname", label="Hostname", value=current),
       BoolField(key="dhcp", label="Use DHCP", value=True),
   ]
   # Returns a dict of typed values, or None if canceled
   result = Form(stdscr, "Title", fields).run()
   ```

3. Call the middleware with plain method strings: `session.call("system.info")`.

4. Add the class to `DEFAULT_MENU` or `LEGACY_MENU` in `truenas_tui/main.py` (position = menu order).

5. Add mock responses to the dispatch table in `tests/mock_session.py`, keyed by method string.

---

## Configuration

Default config path: `~/.config/truenas_tui.conf`

```ini
[truenas]
server       = truenas.example.com
username     = admin
api_key_path = /path/to/api.key
; Set false only for a self-signed certificate.
verify_ssl   = true
```

Put a comment on its own line. The parser keeps a comment at the end of a line as
part of the value.

Omit `server` (or leave the file absent) to connect over the local middleware socket
(`/var/run/middleware/middlewared.sock` on a TrueNAS system, no authentication required on-box).

---

## Running tests

```bash
# Test dependencies (the API client is not on PyPI). The screen tests also need tmux,
# for example from apt install tmux.
pip install "git+https://github.com/truenas/api_client.git" pytest pexpect

# Full unit/integration test suite (no network required)
python -m pytest tests/ -v

# All the tests except the screen tests, which need tmux
python -m pytest tests/ -m "not screen"

# The same tests with the terminal of a serial console. Also use linux for the local
# console, and a TERM that terminfo does not know, such as xterm-ghostty.
TEST_TERM=vt220 python -m pytest tests/

# Mock TUI (interactive, no network required)
python tests/run_mock_tui.py

# Live read-only tests (requires a configured TrueNAS server)
python3 tests/test_live_readonly.py --config /path/to/config.conf
```

The GitHub workflow runs in the `ghcr.io/truenas/middleware` images of TrueNAS 27 and
master. It builds the Debian package, installs it in place of midcli, and runs the tests on
the installed package as root. The tests run with no locale, because systemd starts the menu
on tty1 with no locale. The workflow runs the tests once for each `TEST_TERM`: `linux`,
`vt220`, `xterm`, `xterm-256color`, `tmux-256color` and `xterm-ghostty`.
