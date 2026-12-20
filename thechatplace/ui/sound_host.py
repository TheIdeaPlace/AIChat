"""Playing The Chat Place's sounds (#250): what the window calls when something happens.

Hooks sit beside the announcements they go with, and each says only which event happened and
in which chat. Everything about whether it plays is here, and how sounds are limited and played
is app-kit's (``theideaplace_appkit.sounds``). ``_sound`` returns at once and can't raise: a
sound never gets to delay or break a turn.
"""
from __future__ import annotations

import time
from typing import Optional

import wx
from theideaplace_appkit.sounds import SoundPlayer, quiet_now

from .. import sound_events
from ..agents import AGENTS
from ..sound_events import OTHERS_ALL, OTHERS_NONE, OTHERS_OWN, TOOL_EVENTS, TOOLS_ALL
from ..sessions import WORKING
from .sounds_dialog import SoundsDialog, SoundTutorialDialog

#: How long a loaded chat's turn can go without a sound before "Still working".
#: A long command or long thinking sends no events, so without this the silence
#: would be just when you'd wonder whether anything is happening.
PULSE_SECONDS = 20.0
#: What a Stop was pressed for (#915), kept per chat: the turn it stopped,
#: by its id, or, when the window hadn't yet heard that the turn just sent
#: had started, the first turn after the last one it knew of.
STOP_TURN = "turn"
STOP_AFTER = "after"


class SoundHost:
    _sound_player_made: Optional[SoundPlayer] = None
    #: Quitting: a state already on its way can't start the player again.
    _sound_closed: bool = False
    _sound_last_played: float = 0.0
    #: When the loaded chat was first seen working, and which it was, so its first pulse waits
    #: too, including after moving to another chat that's working.
    _sound_working_since: Optional[float] = None
    _sound_working_key: Optional[str] = None
    #: Chat key -> (STOP_TURN or STOP_AFTER, turn id): the turn a Stop was pressed for.
    _sound_stops_asked: Optional[dict] = None
    #: How the turn counts stood when last seen: chat key -> (turn, tools, edits).
    _sound_counts: Optional[dict] = None
    #: Chats whose next send is an agent conversation handing a reply on by itself (#248):
    #: Agent reply handed on has said so, so that send makes no sound of its own.
    _sound_hushed_sends: Optional[set] = None

    def _sound_player(self) -> SoundPlayer:
        if self._sound_player_made is None:
            self._sound_player_made = SoundPlayer()
        return self._sound_player_made

    def _sound_chat_loaded(self, key: Optional[str]) -> bool:
        """Whether a chat is the one you're in. A member of an agent conversation counts
        while its conversation is the one loaded."""
        info = getattr(self, "_open", None)
        if info is None or not key:
            return False
        if info.key == key:
            return True
        conversation = self._sound_loaded_conversation()
        if conversation is None:
            return False
        provider, _, native = key.partition(":")
        if provider == "own":
            provider = "claude"
        return conversation.member_index(provider, native) is not None

    def _sound_loaded_conversation(self):
        finder = getattr(self, "_agent_conversation", None)
        info = getattr(self, "_open", None)
        if finder is None or info is None or getattr(info, "provider", "") != AGENTS:
            return None
        try:
            return finder(info)
        except Exception:  # noqa: BLE001 - a sound never breaks a turn
            return None

    def _sound(self, event_id: str, key: Optional[str] = None, own: bool = True,
               on_its_own: bool = False) -> None:
        """An event happened in the chat with this presentation key. No key means it isn't about
        one chat. ``own`` is whether The Chat Place runs that chat, as opposed to only watching.
        ``on_its_own`` is for what usually answers you but this time didn't, such as a queued
        message going: it holds back during a presentation like anything else that just happens."""
        try:
            self._sound_unchecked(event_id, key, own, on_its_own)
        except Exception:  # noqa: BLE001 - a sound never breaks a turn
            pass

    def _sound_scheme_has(self, event_id: str) -> bool:
        """Whether the scheme playing gives an event a sound. A scheme of your own made before
        the event existed has none for it, nor has one where you chose None."""
        try:
            return sound_events.resolve(event_id, self._sound_scheme()) is not None
        except Exception:  # noqa: BLE001 - a sound never breaks a turn
            return False

    def _sound_hush_send(self, key: str) -> None:
        if self._sound_hushed_sends is None:
            self._sound_hushed_sends = set()
        self._sound_hushed_sends.add(key)

    def _sound_unhush_send(self, key: str) -> None:
        if self._sound_hushed_sends:
            self._sound_hushed_sends.discard(key)

    def _sound_unchecked(self, event_id: str, key: Optional[str], own: bool,
                         on_its_own: bool = False) -> None:
        if (on_its_own and event_id in (sound_events.SENT, sound_events.QUEUED)
                and self._sound_hushed_sends and key in self._sound_hushed_sends):
            # Taken whatever the settings, so it can't hush a later send. Only a send that
            # didn't come from your key press (on_its_own): yours always sounds.
            self._sound_hushed_sends.discard(key)
            return
        chosen = self._sound_chosen(event_id, key, own, on_its_own)
        if chosen is None:
            return
        path, fallback = chosen
        played = self._sound_player().play(path, key=event_id,
                                           priority=sound_events.BY_ID[event_id].priority,
                                           volume=self.speech.sound_volume / 100,
                                           fallback=fallback)
        if played:
            self._sound_last_played = time.monotonic()

    def _sound_would_play(self, event_id: str, key: Optional[str] = None, own: bool = True,
                          on_its_own: bool = False) -> bool:
        """Whether ``_sound`` would play this event now, by the same rules, for an event that
        says its words instead when no sound will tell you (Prompt suggested, #474; #550 for
        the rest). The player's own limits aren't asked: they drop a repeat, never the first."""
        try:
            return self._sound_chosen(event_id, key, own, on_its_own) is not None
        except Exception:  # noqa: BLE001 - as for _sound: then it's not heard
            return False

    def _sound_chosen(self, event_id: str, key: Optional[str], own: bool,
                      on_its_own: bool):
        """The (path, fallback) the event plays, or None if it doesn't play now."""
        settings = self.speech
        if self._sound_closed or not settings.sounds_on or settings.sounds_muted:
            return None
        event = sound_events.BY_ID[event_id]
        if key is not None and not self._sound_chat_loaded(key):
            if event_id in TOOL_EVENTS:
                if settings.sound_tools != TOOLS_ALL:
                    return None
            elif (settings.sound_others == OTHERS_NONE
                  or (settings.sound_others == OTHERS_OWN and not own)):
                return None
        if (on_its_own or not event.answers_you) and quiet_now():
            return None
        return sound_events.resolve(event_id, self._sound_scheme())

    def _sound_scheme(self) -> sound_events.Scheme:
        """The scheme playing, read again only when the settings change (a tap can come every
        fifth of a second)."""
        settings = self.speech
        cached = getattr(self, "_sound_scheme_cache", None)
        # The saved dict itself is held, not its id, so a new one can't be mistaken for it.
        if cached is None or cached[0] is not settings.sound_schemes or cached[1] != settings.sound_scheme:
            scheme = sound_events.find(sound_events.load_schemes(settings.sound_schemes),
                                       settings.sound_scheme)
            cached = (settings.sound_schemes, settings.sound_scheme, scheme)
            self._sound_scheme_cache = cached
        return cached[2]

    def _sound_turn_end(self, key: str, own: bool = True) -> None:
        """A turn ended with a reply: which sound depends on whether you're in that chat."""
        self._sound(sound_events.FINISHED if self._sound_chat_loaded(key)
                    else sound_events.FINISHED_ELSEWHERE, key, own)

    def _sound_tick(self, now: Optional[float] = None) -> None:
        """Called by the chat's timer. "Still working" after a silence, loaded chat only."""
        try:
            self._sound_tick_unchecked(time.monotonic() if now is None else now)
        except Exception:  # noqa: BLE001 - the same timer refreshes the chat
            pass

    def _sound_tick_unchecked(self, now: float) -> None:
        settings = self.speech
        if (not settings.sounds_on or settings.sounds_muted or not self._sound_loaded_working()):
            self._sound_working_since = None
            return
        key = self._open.key
        if self._sound_working_since is None or self._sound_working_key != key:
            self._sound_working_since, self._sound_working_key = now, key
        if now - max(self._sound_working_since, self._sound_last_played) >= PULSE_SECONDS:
            self._sound(sound_events.PULSE)
            # Let through or held back, the next waits its full time again.
            self._sound_last_played = now

    def _sound_loaded_working(self) -> bool:
        """Whether the loaded chat's turn is running, and isn't waiting for you."""
        info = getattr(self, "_open", None)
        if info is None:
            return False
        conversation = self._sound_loaded_conversation()
        if conversation is not None:
            return any(self._sound_member_working(member.provider, member.native_id)
                       for member in conversation.members)
        if info.is_own:
            return self._sound_member_working(info.provider, info.cli_session_id)
        return info.state == WORKING

    def _sound_member_working(self, provider: str, native: str) -> bool:
        if provider == "claude":
            runner = self._runners.get(native)
            # Answered and kept open (#161, #749): not working.
            if runner is None or getattr(runner, "waiting_on_background", False) \
                    or getattr(runner, "waiting_for_waits", False):
                return False
            return not self._pending.get(native)
        state = self._codex_states.get(f"{provider}:{native}")
        return (state is not None and state.outcome == "inProgress" and not state.requests
                and not state.problem)

    def _sound_tools_since(self, provider: str, previous, state) -> None:
        """A provider runtime's state moved on: did it start tools, or change files? Its states
        can arrive merged, so counts are compared rather than each one looked for. One sound
        for however many: they've come together."""
        if not state.turn_id:
            return  # a chat that's unavailable for now: its turn's counts come back with it
        key = f"{provider}:{state.native_id}"
        if self._sound_counts is None:
            self._sound_counts = {}
        tools, edits = getattr(state, "tools_started", 0), getattr(state, "edits_made", 0)
        turn, tools_before, edits_before = self._sound_counts.get(key, (None, 0, 0))
        if turn != state.turn_id:
            tools_before, edits_before = 0, 0
        self._sound_counts[key] = (state.turn_id, tools, edits)
        if edits > edits_before:
            self._sound(sound_events.FILE_CHANGED, key)
        elif tools > tools_before:
            self._sound(sound_events.TOOL, key)

    def _sound_note_stop(self, key: str, state=None, sending: bool = False) -> None:
        """You pressed Stop in a Codex or Copilot chat (#915): tie it to the turn it was for, so
        that turn ending as interrupted is what you did, and no other turn's is. ``state``: the
        window's state for the chat as you pressed it; a turn running in it is the one. Else
        ``sending``: a message was on its way, whose turn the window hadn't heard of yet, so
        it's the first turn after the last one the window knew. Neither (an idle chat): there's
        no turn to tie it to, so it marks nothing."""
        if self._sound_stops_asked is None:
            self._sound_stops_asked = {}
        turn_id = getattr(state, "turn_id", "") or ""
        running = turn_id and (getattr(state, "outcome", "") == "inProgress"
                               or getattr(state, "state", "") == WORKING)
        if running:
            self._sound_stops_asked[key] = (STOP_TURN, turn_id)
        elif sending:
            self._sound_stops_asked[key] = (STOP_AFTER, turn_id)
        else:
            self._sound_stops_asked.pop(key, None)

    def _sound_stop_for_turn(self, key: str, turn_id: str) -> None:
        """The runtime said which turn its Stop stopped (Copilot's report, #915): tied to that
        one. "" (it found nothing running): the Stop marks nothing."""
        if self._sound_stops_asked is None:
            self._sound_stops_asked = {}
        if turn_id:
            self._sound_stops_asked[key] = (STOP_TURN, turn_id)
        else:
            self._sound_stops_asked.pop(key, None)

    def _sound_stop_drop_after(self, key: str) -> None:
        """The send a Stop was waiting on went nowhere: no turn is coming for
        it, so it mustn't wait for a later one, perhaps hours on."""
        asked = (self._sound_stops_asked or {}).get(key)
        if asked is not None and asked[0] == STOP_AFTER:
            self._sound_stops_asked.pop(key, None)

    def _sound_stop_was_asked(self, key: str, turn_id: str = "") -> bool:
        """Whether turn ``turn_id``, just ended, is the one you pressed Stop for. Asked once
        for each ending. A Stop for a turn that's still to end stays tied to it; one for "the
        next turn" is used up by the first turn that ends after the one it followed."""
        stops = self._sound_stops_asked or {}
        asked = stops.get(key)
        if asked is None:
            return False
        kind, stopped = asked
        if kind == STOP_TURN:
            if stopped != turn_id:
                return False
            stops.pop(key, None)
            return True
        if turn_id == stopped:
            return False  # the turn before it, reported late
        stops.pop(key, None)
        return True

    def _stop_pending_for(self, key: str, turn_id: str) -> bool:
        """Whether a Stop is still tied to turn ``turn_id`` (not yet seen to end)."""
        asked = (self._sound_stops_asked or {}).get(key)
        return asked is not None and (asked == (STOP_TURN, turn_id)
                                      or (asked[0] == STOP_AFTER and asked[1] != turn_id))

    def _sound_close(self) -> None:
        self._sound_closed = True
        player, self._sound_player_made = self._sound_player_made, None
        if player is not None:
            player.close()

    def on_toggle_mute_sounds(self, _event=None) -> None:
        """Tools, Mute All Sounds (Ctrl+Shift+X): silences everything at once, what's playing
        too, and is said even with announcements silent, because you asked."""
        muted = not self.speech.sounds_muted
        self._sound_set_mute(muted)
        if muted:
            text = "Sounds muted."
        elif self.speech.sounds_on:
            text = "Sounds on."
        else:
            text = "Sounds not muted, but they're turned off. Tools, Sounds turns them on."
        self._say(text, force=True, interrupt=False)

    def _sound_set_mute(self, muted: bool) -> None:
        self.speech.sounds_muted = muted
        try:
            self.speech.save()
        except OSError:
            pass  # it holds until the app closes
        self.mute_item.Check(muted)
        if muted and self._sound_player_made is not None:
            self._sound_player_made.stop()

    def on_sound_tutorial(self, _event=None) -> None:
        """Help, Sound Tutorial: hear each event's sound in the scheme you use. What it says
        ("No sound.") is said even with announcements silent, because you pressed Space to hear
        something. From the dialog's own window, so VoiceOver doesn't drop it for coming from the
        window behind."""
        from . import _diag951
        _diag951.start()
        _diag951.say("tutorial: making dialog | " + _diag951.focus_now())
        dialog = SoundTutorialDialog(self, self.speech, self._sound_player,
                                     say=lambda text: self._say(text, force=True, interrupt=False,
                                                                window=dialog))
        try:
            _diag951.say("tutorial: ShowModal | " + _diag951.focus_now())
            wx.CallAfter(lambda: _diag951.say("tutorial: first CallAfter in modal | " + _diag951.focus_now()))
            dialog.ShowModal()
        finally:
            dialog.Destroy()  # which stops a sound still playing

    def on_sounds(self, _event=None) -> None:
        """Tools, Sounds: whether there are sounds, which, and for which chats."""
        before = self.speech
        dialog = SoundsDialog(self, self.speech, self._sound_player, say=self._say)
        try:
            ok = dialog.ShowModal() == wx.ID_OK
            chosen = dialog.get_settings() if ok else None
            keep_files, undo_files = dialog.tidy_files(True), dialog.tidy_files(False)
        finally:
            dialog.Destroy()  # which stops a preview still playing
        if not ok:
            undo_files()  # files written for schemes you didn't keep go again
            return
        try:
            self._keep_filter_in(chosen)  # as it is now, not as Sounds opened on (#548)
            chosen.save()
        except OSError as exc:
            # As if cancelled, so the settings in use and the sound files always agree: keeping
            # changes that weren't saved would play files a restart forgets, or delete files the
            # saved settings still use.
            undo_files()
            wx.MessageBox(f"Couldn't save the sound settings, so your changes weren't kept: {exc}",
                          "Sounds", wx.OK | wx.ICON_WARNING, self)
            self.speech = before
            return
        self.speech = chosen
        keep_files()
        self.mute_item.Check(self.speech.sounds_muted)
        if (self.speech.sounds_muted or not self.speech.sounds_on) and self._sound_player_made:
            self._sound_player_made.stop()
        self._feedback("Sound settings saved.")
