"""Closing a Muse Code connection doesn't wait on a program Muse Code started
(#701). app-kit's process waits for the thread reading its output to see the
pipe end before closing it, but only if told which thread that is
(``reader_thread``), as Codex's connection does. Untold, on a Mac or Linux,
closing the pipe waits on the reader for as long as anything Muse Code
started still holds it. Synthetic only."""
import pytest

from test_muse_account import Host

from thechatplace.muse_account import AccountConnection
from thechatplace.providers.muse_connection import ExecutionConnection, HistoryConnection


class ProcessHost(Host):
    """The fake host, with app-kit's process's reader_thread attribute."""
    def __init__(self, answer=None):
        super().__init__(answer)
        self.reader_thread = None


@pytest.mark.parametrize("connection_class", [HistoryConnection, ExecutionConnection])
def test_a_chat_connection_names_its_reader_to_the_process(connection_class):
    host = ProcessHost(lambda message: {"ok": True})
    with connection_class("fake", start=lambda exe: host, initialize=False) as connection:
        assert host.reader_thread is connection._reader


def test_the_account_connection_names_its_reader_to_the_process():
    host = ProcessHost()
    connection = AccountConnection("fake", start=lambda exe: host)
    try:
        assert host.reader_thread is connection._reader
    finally:
        connection.close()
