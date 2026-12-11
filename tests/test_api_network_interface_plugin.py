"""NetworkInterfacePlugin: the interface list, and the persist of applied changes."""

from unittest.mock import patch

from mock_session import RecordingMockSession
from truenas_tui.plugins.network_interface.view import NetworkInterfacePlugin

NI = "truenas_tui.plugins.network_interface.view"


def run_plugin(session, stdscr, keys):
    """
    Run the plugin with keys, a list that ends with q or a function that returns the
    next key. Return the message_dialog mock.
    """
    stdscr.getch.side_effect = keys if callable(keys) else iter(keys)
    with (
        patch(f"{NI}.pair", return_value=0),
        patch(f"{NI}.message_dialog") as message_dialog,
    ):
        NetworkInterfacePlugin().run(stdscr, session)
    return message_dialog


class TestPersist:
    def test_no_checkin_without_applied_changes(self, stdscr):
        """interface.checkin would forget the pending changes, with no rollback."""
        session = RecordingMockSession().override("interface.has_pending_changes", True)
        message_dialog = run_plugin(session, stdscr, [ord("p"), ord("q")])
        assert not session.was_called("interface.checkin")
        assert message_dialog.call_args.args[1] == "Nothing to Persist"

    def test_checkin_while_the_rollback_waits(self, stdscr):
        session = RecordingMockSession().override("interface.checkin_waiting", 42)
        message_dialog = run_plugin(session, stdscr, [ord("p"), ord("q")])
        assert session.was_called("interface.checkin")
        assert message_dialog.call_args.args[1] == "Persisted"


class TestCountdown:
    def test_countdown_follows_the_clock(self):
        plugin = NetworkInterfacePlugin()
        with patch(f"{NI}.time.monotonic", return_value=100.0):
            assert "roll back in 30s" in plugin.status_text(130.0, False)
        with patch(f"{NI}.time.monotonic", return_value=110.5):
            assert "roll back in 20s" in plugin.status_text(130.0, False)

    def test_list_wakes_up_each_second_while_the_rollback_waits(self, stdscr):
        session = RecordingMockSession().override("interface.checkin_waiting", 42)
        run_plugin(session, stdscr, [-1, ord("q")])
        stdscr.timeout.assert_any_call(1000)

    def test_list_loads_again_after_the_rollback(self, stdscr):
        session = RecordingMockSession().override("interface.checkin_waiting", 1)
        now = [100.0]
        keys = iter([-1, ord("q")])

        def wait_for_key():
            now[0] += 5  # The rollback deadline passes while we wait.
            return next(keys)

        with patch(f"{NI}.time.monotonic", side_effect=lambda: now[0]):
            run_plugin(session, stdscr, wait_for_key)
        assert len(session.called_with("interface.query")) == 2
