"""
The text of the reset item, which is the only warning an operator gets before
the configuration is erased.

Middleware's config.reset copies /data/factory-v1.db over the database and
reboots. A pool keeps its data, so the old text was wrong to say the pools are
erased. The key of an encrypted pool lives in that same database, in
storage_encrypteddataset.encryption_key, so the text has to say that the keys
go with the configuration. Both halves are easy to invert by accident.
"""

from truenas_tui.plugins.legacy_reset_config.view import ResetConfigPlugin
from truenas_tui.tui.main_view import wrap_description

DESCRIPTION = ResetConfigPlugin.DESCRIPTION.replace("\n", " ")


def test_it_does_not_say_the_pools_are_erased():
    assert "keeps its data" in DESCRIPTION
    for wrong in (
        "pools will be erased",
        "pools are erased",
        "erases the storage pools",
        "lose the data",
    ):
        assert wrong not in DESCRIPTION


def test_it_says_to_export_the_keys_of_an_encrypted_pool():
    assert "export the keys" in DESCRIPTION
    assert "before you reset" in DESCRIPTION
    for wrong in ("ignore the keys", "keys are kept", "keys stay"):
        assert wrong not in DESCRIPTION


def test_it_says_the_system_reboots():
    assert "reboots" in DESCRIPTION


def test_it_warns_that_the_change_cannot_be_undone():
    assert "irreversible" in DESCRIPTION


def test_the_text_is_ascii():
    for line in ResetConfigPlugin.DESCRIPTION.splitlines():
        assert line.isascii(), line


def test_the_whole_warning_fits_the_narrow_pane():
    """
    The pane wraps the description, so what matters is the number of rows it
    needs. The legacy menu gives it the fewest, and a warning that runs off
    the bottom is a warning the operator does not read.
    """
    lines = wrap_description(ResetConfigPlugin.DESCRIPTION, 36)
    assert len(lines) <= 19
    assert "export the keys" in " ".join(lines)
