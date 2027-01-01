"""Messages waiting for a Muse Code chat's turn to end (#701).

A message sent while a turn ran was refused: Muse Code's chats had no queue
here, as Claude's, Codex's and Copilot's have (Kelly, 0.7.0 bld02). The
window holds them, one list per chat, all of it on the window's thread:

- One goes at a time, oldest first, when a check finds the chat idle and its
  last turn finished. Each is a turn of its own.
- Whether a turn is running is Muse Code's to say. The window queues at once
  when its last check says so; otherwise the message is sent, and one refused
  because a turn runs (``MuseTurnRunning``: nothing was written) waits too.
- Stop, and a turn that failed, was cancelled or whose end isn't known, gives
  them all back to the reply box. Nothing goes on after you stopped it.
- A message that may have gone is never queued again.

Muse Code has a queue of its own (``turn/start`` with ``ifBusy``), not used:
it would send what it holds after a Stop or a failure, and a message in it
can't be edited here, only taken back and lost with the app.
"""
from __future__ import annotations

import os
from types import SimpleNamespace

from .. import announce, sound_events
from ..providers.muse import ENDED_STATES
from ..providers.muse_connection import MuseHistoryError, MuseSendUncertain
from ..ui_text import key_name, your_key
from . import muse_workers

#: As many as a Codex chat holds.
MUSE_QUEUE_LIMIT = 20
#: Endings after which what's waiting comes back rather than goes.
NOT_FINISHED = ("cancelled", "failed", "notSent", "ended")


def waiting_words(count: int) -> str:
    """" Your queued message is back in the reply box.", or how many are."""
    if not count:
        return ""
    if count == 1:
        return " Your queued message is back in the reply box."
    return f" Your {count} queued messages are back in the reply box."


class MuseQueue:
    """Part of the main window (CodexChats). Each waiting message is an
    object of its own: ``text`` as it goes (a MuseInput, with its images),
    and what you typed and attached, to give back."""

    @staticmethod
    def _muse_item(text, typed, attached):
        return SimpleNamespace(text=text, typed=typed, attached=tuple(attached or ()))

    def _muse_waiting(self, key) -> list:
        return getattr(self, "_muse_queued", {}).get(key) or []

    def _muse_flags(self, name) -> set:
        """Chats being stopped (``_muse_stopping``), or with a queued message
        being steered (``_muse_steering``)."""
        flags = getattr(self, name, None)
        if flags is None:
            flags = set()
            setattr(self, name, flags)
        return flags

    def _muse_cut_short(self, key, now=False) -> int:
        """How many times this chat was stopped, or a turn of its didn't
        finish (``now``: once more). A message on its way as that happened is
        given back if it's refused, not queued again to go by itself."""
        times = getattr(self, "_muse_cuts", None)
        if times is None:
            times = self._muse_cuts = {}
        if now:
            times[key] = times.get(key, 0) + 1
        return times.get(key, 0)

    def _muse_keep_send(self, key, job, withdraw) -> None:
        """A send handed to Muse Code's workers, for Stop to withdraw while
        it waits for one."""
        sends = getattr(self, "_muse_sends", None)
        if sends is None:
            sends = self._muse_sends = {}
        sends[key] = [kept for kept in sends.get(key, ()) if not kept[0].done()] + [(job, withdraw)]

    def _muse_withdraw_sends(self, key, take_back=None):
        """Keep this chat's messages still waiting for a worker from going,
        and give them back: an agent conversation's to ``take_back(texts)``,
        when that's what is stopping. What to say of them, or None when there
        weren't any. One a worker has begun isn't withdrawn: Stop waits for
        it, and stops the turn it starts."""
        waiting = [withdraw for job, withdraw in getattr(self, "_muse_sends", {}).pop(key, ())
                   if job.cancel()]
        said = [withdraw(take_back) for withdraw in waiting]
        return " ".join(words for words in said if words) if waiting else None

    def _muse_give_back_cut(self, record, item) -> None:
        """One refused after its chat was stopped, or its turn failed."""
        key = record.to_info().key
        note = self._give_back_refused(key, item.typed, item.attached, item.text)
        self._sound(sound_events.NOT_SENT, key)
        self._feedback(f"{record.title}: your message wasn't sent, as the turn was stopped or "
                       "didn't finish. It's back in the reply box." + note)

    def _muse_must_wait(self, record, readied=False) -> bool:
        """Whether a message for this chat waits: behind one already waiting,
        steered or on its way, or for the turn the last check found."""
        key = record.to_info().key
        if self._muse_waiting(key) or key in self._muse_flags("_muse_steering"):
            return True
        # ``readied``: its own images were being made ready, which counts.
        if self._codex_send_pending.get(key, 0) > (1 if readied else 0):
            return True
        runtime = getattr(self, "_muse_runtime", {}).get(record.cli_session_id) or {}
        return runtime.get("state") in ("running", "waiting", "submitting")

    def _muse_queue(self, record, item, announce_send=True) -> str:
        """Put a message behind the turn, and say so. Why it can't, or ""."""
        key = record.to_info().key
        waiting = self._muse_waiting(key)
        if len(waiting) >= MUSE_QUEUE_LIMIT:
            return (f"{record.title} already has {MUSE_QUEUE_LIMIT} messages queued, "
                    "so this one wasn't.")
        added = bool(waiting)
        self._muse_put(key, item)
        self._sound(sound_events.QUEUED, key, on_its_own=not announce_send)
        if announce_send:
            self._feedback(announce.queued_text(record.title, item.text, self.speech.announce,
                                                self.speech.announce_own, added=added)
                           + self._shrunk_note(item.text))
        # Watched, so the turn's end is noticed, even one that ended between
        # the last check and now.
        self._poll_muse_owned(record)
        self._update_send_state()
        return ""

    def _muse_put(self, key, item, index=None) -> None:
        queued = getattr(self, "_muse_queued", None)
        if queued is None:
            queued = self._muse_queued = {}
        waiting = queued.setdefault(key, [])
        waiting.insert(len(waiting) if index is None else index, item)
        self._muse_show_queue(key)

    def _muse_take(self, key, item) -> None:
        waiting = self._muse_waiting(key)
        waiting[:] = [other for other in waiting if other is not item]
        if not waiting:
            getattr(self, "_muse_queued", {}).pop(key, None)
        self._muse_show_queue(key)

    def _muse_show_queue(self, key) -> None:
        if self._open is not None and self._open.key == key:
            self._rebuild_chat_list()

    def _muse_empty_queue(self, record) -> str:
        """Everything waiting back in the reply box, the first on top, with
        its files. What to say of it: how many, and any file left out."""
        key = record.to_info().key
        waiting = list(self._muse_waiting(key))
        if not waiting:
            return ""
        getattr(self, "_muse_queued", {}).pop(key, None)
        notes = [self._give_back_refused(key, item.typed, item.attached, item.text) or ""
                 for item in reversed(waiting)]  # each goes above what's there
        self._muse_show_queue(key)
        self._muse_release_reply(record.cli_session_id)
        return waiting_words(len(waiting)) + "".join(dict.fromkeys(notes))

    def _muse_release_reply(self, ident, queued_sent=False) -> None:
        """Hand an agent conversation the reply held while your own queued
        message was to go next. ``queued_sent``: it went, so the conversation
        waits for that turn's reply, as with Codex; otherwise nothing follows
        and this one is the reply."""
        hand_on = getattr(self, "_muse_held_replies", {}).pop(ident, None)
        if hand_on is not None:
            hand_on(**({"more_queued": True, "queued_ours": False} if queued_sent else {}))

    def _muse_hold_reply(self, ident, hand_on) -> None:
        self._muse_release_reply(ident, queued_sent=True)  # another turn came first
        held = getattr(self, "_muse_held_replies", None)
        if held is None:
            held = self._muse_held_replies = {}
        held[ident] = hand_on

    def _muse_send_next(self, record, update) -> None:
        """The chat's last check, once what it found is said: send the first
        message waiting if its turn finished, or give them all back."""
        key = record.to_info().key
        if update.get("state") not in ENDED_STATES:
            return
        cut = update.get("state") == "failed" or update.get("terminal", "") in NOT_FINISHED
        if cut:  # said once only, so acted on now, whatever is on its way
            self._muse_cut_short(key, now=True)
        waiting = self._muse_waiting(key)
        if waiting and not self._closing and (cut or key in self._muse_flags("_muse_stopping")):
            self._feedback(f"{record.title}:{self._muse_empty_queue(record)}")
            self._update_send_state()
            waiting = []
        if self._codex_send_pending.get(key) or key in self._muse_flags("_muse_steering"):
            return  # it has the chat checked again
        self._muse_flags("_muse_stopping").discard(key)
        if not waiting or self._closing:
            return
        item = waiting[0]
        self._muse_take(key, item)
        self._send_codex_owned(record, item.text, attached=item.attached, typed=item.typed,
                               readied=True, waited=item)

    # -- a queued message's own commands ----------------------------------------

    def _muse_selected(self, info):
        """(its place, the queued message you're on), or (None, None)."""
        index = self._selected_queued()
        waiting = self._muse_waiting(info.key)
        if index is None or not 0 <= index < len(waiting):
            return None, None
        return index, waiting[index]

    def _take_muse_queued(self, info, *, editing) -> None:
        """Edit or Remove Queued Message: the one you're on."""
        _index, item = self._muse_selected(info)
        if item is None:
            return
        self._muse_take(info.key, item)
        left = len(self._muse_waiting(info.key))
        if not left:
            self._muse_release_reply(info.cli_session_id)
        if editing:
            note = self._give_back_refused(info.key, item.typed, item.attached, item.text)
            self._show_attachments()
            self.reply_text.SetFocus()
            self._feedback("Queued message back in the message box. Send queues it again, "
                           "after any others still queued." + note)
        else:
            self._sound(sound_events.QUEUED_DELETED, info.key)
            self._feedback("Queued message removed. "
                           + (f"{left} still queued." if left else "Nothing is queued now."))
        self._update_send_state()

    def _steer_muse_queued(self, info) -> None:
        """Send Now, or Steer, on a queued message: into the running turn, as
        Codex's is. Refused, it waits in its place again; not confirmed, it's
        in the reply box, as it may have gone."""
        index, item = self._muse_selected(info)
        record = self.store.get(info.cli_session_id, provider="muse")
        if item is None or record is None:
            return
        state = (self._muse_runtime.get(info.cli_session_id) or {}).get("state", "idle")
        if state == "waiting":
            self._feedback("Muse Code is waiting for you: answer it first with "
                           f"{key_name(your_key('Ctrl+Shift+A'))}. The message stays queued.")
            return
        if state != "running" or self._codex_send_pending.get(info.key):
            self._feedback("Muse Code can't take a message while its turn is starting or "
                           "ending. It stays queued.")
            return
        if getattr(item.text, "images", ()):
            self._feedback("Muse Code takes only text during a turn, and this message has an "
                           "image. It stays queued.")
            return
        steering = self._muse_flags("_muse_steering")
        if info.key in steering:
            self._feedback("Muse Code is still taking another message. This one stays queued.")
            return
        steering.add(info.key)
        cuts = self._muse_cut_short(info.key)
        self._muse_take(info.key, item)
        refused, uncertain = [], []

        def action():
            try:
                self.sessions.owned_action("steer", record, str(item.text))
            except MuseSendUncertain as error:
                uncertain.append(str(error))
            except MuseHistoryError as error:
                refused.append(str(error))

        def done(_result, error):
            steering.discard(info.key)
            if refused and self._muse_cut_short(info.key) != cuts:
                self._muse_give_back_cut(record, item)
            elif refused:
                self._muse_put(info.key, item, index=min(index, len(self._muse_waiting(info.key))))
                self._sound(sound_events.NOT_SENT, info.key)
                self._feedback(f"{refused[0]} It's still queued.")
            elif uncertain or error:
                note = self._give_back_maybe_sent(info.key, item.text, item.attached)
                self._sound(sound_events.NOT_SENT, info.key)
                self._feedback((uncertain[0] if uncertain else str(MuseSendUncertain()))
                               + " It's back in the reply box." + note)
            else:
                self._sound(sound_events.STEERED, info.key)
                self._feedback(announce.steered_text(record.title, item.text, self.speech.announce,
                                                     False, accepted=True))
            self._poll_muse_owned(record)
            self._update_send_state()
        self._codex_work(action, done, **muse_workers.workers(self, "muse"))

    @staticmethod
    def _muse_row_text(item) -> str:
        """What a queued message's row says: the message, and the files it
        carries that its text doesn't name (images go apart from the text)."""
        text = str(item.text).strip()
        apart = [os.path.basename(path) for path in item.attached if path not in text]
        with_files = f"With {', '.join(apart)}." if apart else ""
        return "\n\n".join(part for part in (text, with_files) if part)
