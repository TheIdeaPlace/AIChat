"""Which of the window's workers a chat's requests run on (#701).

The window has three shared workers, for the session list, chat loading and
every provider's sends. A Muse Code that stopped answering held one for each
request until its time limit, so a few stuck ones held up the list and every
other chat. Muse Code's requests have workers of their own instead, and Stop
has its own again, as it's what you reach for when the others are stuck.

What reads many chats, one after another, on one worker (Export Chats)
stays on the shared ones: it never holds more than that one.
"""
from concurrent.futures import ThreadPoolExecutor

from ..agents import AGENTS

MUSE = "muse"


def make_pools():
    """Muse Code's workers, and Stop's."""
    return (ThreadPoolExecutor(max_workers=3, thread_name_prefix="muse"),
            ThreadPoolExecutor(max_workers=2, thread_name_prefix="muse-stop"))


def asks_muse(chat) -> bool:
    """Whether work for ``chat`` (a row, a record, or a provider's id) asks
    Muse Code. An agent conversation does when one of its members is a Muse
    Code chat; an imported copy of one never does."""
    provider = chat if isinstance(chat, str) else getattr(chat, "provider", "")
    return provider == MUSE or (provider == AGENTS and MUSE in getattr(chat, "member_providers", ()))


def _own_pool(window, chat, stop):
    return (getattr(window, "_muse_stop_pool" if stop else "_muse_pool", None)
            if asks_muse(chat) else None)


def pool_for(window, chat, stop=False):
    """The workers a request for ``chat`` runs on."""
    pool = _own_pool(window, chat, stop)
    return window._pool if pool is None else pool


def workers(window, chat, stop=False) -> dict:
    """``_codex_work``'s ``pool`` for ``chat``: nothing for a chat that uses
    the shared workers, as it always has."""
    pool = _own_pool(window, chat, stop)
    return {} if pool is None else {"pool": pool}
