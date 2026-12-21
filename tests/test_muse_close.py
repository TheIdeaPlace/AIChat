"""Closing Muse Code ends both its processes (#701, second review)."""
import pytest

from thechatplace.providers.muse import MuseProvider
from thechatplace.providers.muse_connection import MuseHistoryError


class Host:
    """One of Muse Code's processes, whose end can fail."""
    _closed = closed = False

    def __init__(self, fails=False):
        self.fails, self.ended = fails, False

    def close(self):
        self.ended = True
        if self.fails:
            raise MuseHistoryError("Muse Code history cleanup failed. Restart The Chat Place.")


@pytest.mark.parametrize("history_fails, chats_fail", [
    (False, False), (True, False), (False, True), (True, True)])
def test_the_chat_process_is_ended_even_if_historys_end_fails(history_fails, chats_fail):
    """Left running, it would go on with a turn nobody can see or stop. The
    failure is still passed on, so closing says so as for any provider."""
    history, chats = Host(history_fails), Host(chats_fail)
    provider = MuseProvider(connection=history, execution=chats)
    if history_fails or chats_fail:
        with pytest.raises(MuseHistoryError):
            provider.close()
    else:
        provider.close()
    assert history.ended and chats.ended
