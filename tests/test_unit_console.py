"""
Group 1 – Internal Logic: the console helpers and the connection retries.
"""

import os
from unittest.mock import MagicMock, call, mock_open, patch

import pytest
from truenas_api_client.exc import ClientException

from truenas_tui.console import KernelMessages, ui_urls, watch_kernel_messages
from truenas_tui.main import connect, main


def kernel_messages(console_level=4):
    kmsg = object.__new__(KernelMessages)
    kmsg.fd = 99
    kmsg._console_level = console_level
    return kmsg


@pytest.mark.parametrize(
    "records,printed",
    [
        ([b"6,1,0,-;info", b"7,2,0,-;debug", BlockingIOError()], False),
        ([b"6,1,0,-;info", b"3,2,0,-;error", BlockingIOError()], True),
        ([b"30,1,0,-;daemon info", BlockingIOError()], False),
        ([b"27,1,0,-;daemon error", BlockingIOError()], True),
        ([BrokenPipeError(), BlockingIOError()], True),
        ([BlockingIOError()], False),
    ],
)
def test_drain_reports_messages_on_the_console(records, printed):
    with patch("os.read", side_effect=records) as read:
        assert kernel_messages().drain() is printed
    assert read.call_args_list[0] == call(99, 8192)


def test_drain_stops_reading_a_flood():
    with (
        patch("os.read", return_value=b"7,1,0,-;debug") as read,
        patch("truenas_tui.console.MAX_RECORDS", 5),
    ):
        assert kernel_messages().drain() is False
    assert read.call_count == 5


def test_connect_tries_again_while_middleware_starts():
    session = MagicMock()
    session.connect.side_effect = [
        ClientException("Failed connection handshake"),
        TimeoutError(),
        None,
    ]
    with patch("time.sleep") as sleep:
        connect(session)
    assert session.connect.call_count == 3
    assert sleep.call_count == 2


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError(),  # The socket file is missing until middleware binds.
        ConnectionRefusedError(),  # A bound socket refuses until it listens.
    ],
)
def test_connect_waits_for_the_socket_of_a_middleware_that_starts(error):
    """The console menu starts before middleware, which takes the time it takes."""
    session = MagicMock()
    session.connect.side_effect = [error, error, None]
    with patch("time.sleep") as sleep:
        connect(session)
    assert session.connect.call_count == 3
    assert sleep.call_count == 2


def test_connect_stops_on_an_error_that_waiting_cannot_mend():
    session = MagicMock()
    session.connect.side_effect = PermissionError()
    with patch("time.sleep"), pytest.raises(PermissionError):
        connect(session)
    assert session.connect.call_count == 1


def test_connect_stops_on_other_errors():
    session = MagicMock()
    session.connect.side_effect = ClientException("Not authenticated")
    with patch("time.sleep"), pytest.raises(ClientException):
        connect(session)
    assert session.connect.call_count == 1


def test_connect_gives_up_after_the_retries():
    session = MagicMock()
    session.connect.side_effect = TimeoutError()
    with patch("time.sleep"), pytest.raises(TimeoutError):
        connect(session)
    assert session.connect.call_count == 6


@pytest.mark.parametrize("answer, shell", [("", True), (EOFError, False)])
def test_recovery_shell_on_the_console(answer, shell):
    """Enter opens the shell when middleware does not work. Ctrl+D exits instead."""
    with (
        patch("truenas_tui.main.connect", side_effect=ConnectionRefusedError()),
        patch("truenas_tui.main.console.is_main_console", return_value=True),
        patch("os.isatty", return_value=True),
        patch("builtins.input", side_effect=[answer]),
        patch("truenas_tui.main.console.spawn_shell") as spawn_shell,
        patch("truenas_tui.main.prepare_terminal"),
    ):
        if shell:
            main([])
        else:
            with pytest.raises(SystemExit):
                main([])
    assert spawn_shell.called is shell


@pytest.mark.parametrize(
    "error, text",
    [
        (ConnectionRefusedError(), "middleware is not running."),
        (FileNotFoundError(), "middleware is not running."),
        (TimeoutError(), "middleware is not responding."),
        (ClientException("Not authenticated"), "Failed to connect to TrueNAS: Not"),
    ],
)
def test_recovery_shell_message(error, text, capsys):
    with (
        patch("truenas_tui.main.connect", side_effect=error),
        patch("truenas_tui.main.console.is_main_console", return_value=True),
        patch("os.isatty", return_value=True),
        patch("builtins.input", side_effect=EOFError()),
        patch("truenas_tui.main.prepare_terminal"),
        pytest.raises(SystemExit),
    ):
        main([])
    assert capsys.readouterr().out.startswith(text)


def test_missing_api_key_file_is_named(tmp_path, capsys):
    """A remote session reports the API key file, not a refused connection."""
    config = tmp_path / "truenas_tui.conf"
    config.write_text(
        f"[truenas]\nserver = nas\nusername = admin\napi_key_path = {tmp_path}/api.key\n"
    )
    with (
        patch("truenas_tui.main.console.is_main_console", return_value=False),
        patch("os.isatty", return_value=True),
        patch("truenas_tui.main.prepare_terminal"),
        pytest.raises(SystemExit),
    ):
        main(["--config", str(config)])
    assert "Cannot read the API key file" in capsys.readouterr().err


def test_menu_needs_a_terminal():
    with (
        patch("os.isatty", return_value=False),
        patch("truenas_tui.main.connect") as connect_mock,
        pytest.raises(SystemExit, match="needs a terminal"),
    ):
        main(["--menu"])
    connect_mock.assert_not_called()


def test_kernel_messages_skip_old_records(tmp_path):
    path = tmp_path / "kmsg"
    path.write_bytes(b"6,1,0,-;old\n")
    real_open = os.open
    with (
        patch("os.open", lambda p, flags: real_open(path, flags)),
        patch("builtins.open", side_effect=OSError()),
    ):
        kmsg = KernelMessages()
    try:
        assert os.lseek(kmsg.fd, 0, os.SEEK_CUR) == path.stat().st_size
        assert kmsg._console_level == 8
    finally:
        os.close(kmsg.fd)


@pytest.mark.parametrize(
    "terminal, active, watched",
    [
        ("/dev/tty1", "tty0\n", True),
        ("/dev/ttyS1", "tty1 ttyS1\n", True),
        ("/dev/ttyS1", "tty0\n", False),
        ("/dev/pts/0", "tty1 ttyS1\n", False),
    ],
)
def test_kernel_messages_watched_on_kernel_consoles(terminal, active, watched):
    with (
        patch("sys.platform", "linux"),
        patch("sys.stdout"),
        patch("os.ttyname", return_value=terminal),
        patch("builtins.open", mock_open(read_data=active)),
        patch("signal.SIGRTMIN", 34, create=True),
        patch("os.kill") as kill,
        patch("truenas_tui.console.KernelMessages") as kmsg,
    ):
        result = watch_kernel_messages()
    assert (result is kmsg.return_value) is watched
    assert kill.called is watched


def url_session(server, responses):
    session = MagicMock()
    session.config.server = server

    def call(method):
        value = responses[method]
        if isinstance(value, Exception):
            raise value
        return value

    session.call.side_effect = call
    return session


def test_ui_urls_from_middleware():
    session = url_session(None, {"failover.get_ips": ["https://10.0.0.5"]})
    assert ui_urls(session) == ["https://10.0.0.5"]


def test_ui_urls_empty_when_the_web_ui_listens_on_no_address():
    """
    The web UI is bound to addresses that are not on an interface. The interface
    addresses are not web UI URLs, so the main view says to check the network.
    """
    session = url_session(None, {"failover.get_ips": []})
    assert ui_urls(session) == []


def test_ui_urls_raise_when_middleware_does_not_respond():
    session = url_session(None, {"failover.get_ips": ClientException("closed")})
    with pytest.raises(ClientException):
        ui_urls(session)


def test_ui_urls_for_a_remote_session():
    assert ui_urls(url_session("nas.example", {})) == ["https://nas.example"]


def test_kernel_messages_never_block_the_draw_loop():
    """
    drain() runs on the single thread that draws and reads keys, and it stops
    only on BlockingIOError. A blocking fd would hold that thread until the
    kernel writes the next record.

    The helper above builds the object without __init__, so only this test sees
    the flags.
    """
    with (
        patch("os.open", return_value=99) as opened,
        patch("os.lseek"),
        patch("builtins.open", mock_open(read_data="4 4 1 7")),
    ):
        KernelMessages()
    (path, flags) = opened.call_args[0]
    assert path == "/dev/kmsg"
    assert flags & os.O_NONBLOCK


def test_the_signal_asks_systemd_to_stop_writing_on_the_console():
    """
    SIGRTMIN+21 turns the status messages off and SIGRTMIN+20 turns them on, so
    the offset is the whole of the behaviour.
    """
    with (
        patch("sys.platform", "linux"),
        patch("sys.stdout"),
        patch("os.ttyname", return_value="/dev/tty1"),
        patch("signal.SIGRTMIN", 34, create=True),
        patch("os.kill") as kill,
        patch("truenas_tui.console.KernelMessages"),
    ):
        watch_kernel_messages()
    kill.assert_called_once_with(1, 55)
