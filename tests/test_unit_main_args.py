"""
Group 1 – Internal Logic: command line arguments.

Tests the midcli flags that truenas_tui accepts as the cli command.
"""

import pytest

from truenas_tui.main import _parse_args


def test_pager_is_accepted():
    assert _parse_args(["--menu", "--pager"]).menu


def test_command_mode_was_removed(capsys):
    with pytest.raises(SystemExit) as e:
        _parse_args(["-c", "ls -l"])
    assert e.value.code == 1
    assert "Use midclt call" in capsys.readouterr().err
