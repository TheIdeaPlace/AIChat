"""The Chat Place's dialogs: New Session, Settings, Keyboard Shortcuts."""
from __future__ import annotations

import dataclasses
import os
import re
import sys
import threading
import time
from types import SimpleNamespace
from pathlib import Path
from typing import Callable, Optional

import wx
from theideaplace_appkit import difftext

from .. import chat_permissions, claude_settings, lists, workplaces, platform_paths
from .. import scheduled_waits
from ..claude_cli import (DEFAULT_PERMISSION_MODE, EFFORT_LABELS, EFFORT_NOTE, EFFORTS, MODELS,
                          PERMISSION_MODES, fable_in_plan, is_pinned_model, model_offered,
                          model_spoken, models_for)
from ..sessions import (DEFAULT_FIELDS, FIELDS, clean_fields, field_short_name, provider_label,
                        WORKING, NEEDS_YOU, STATUS_UNAVAILABLE)
from ..speech import (ANNOUNCE_LABELS, ANNOUNCE_LEVELS, API_NOTICE_LABELS, API_NOTICES,
                      EXPRESS_COUNT_MAX, EXPRESS_COUNT_MIN,
                      NOTIFY_LABELS, NOTIFY_LEVELS, RATE_PRESET_LABELS, SpeechSettings)
from ..provider_storage import why as save_problem
from ..prompts import MAX_NAME as PROMPT_NAME_MAX
from ..ui_text import (CODEX_DEFAULT, MUSE_UNRESTRICTED_REACH, choose_access_key,
                       codex_effort_label, key_name, your_key, mark_access_key,
                       shortcuts_text)
from . import clipboard, gtk_a11y, mac_a11y, paste
from ..list_model import Landing, ListState, Row, unique_keys
from .list_control import AccessibleList
from .sizes import SCREEN_MARGIN, dialog_size, dip, dip_width, screen_area
from .typing_box import TypingBox
from .a11y import (describe_button, make_property_page, number_box, select_row,
                   set_accessible_name,
                   set_list_description, set_list_items_accessible, set_row_text, set_rows)
from .notify import SETTING_LABEL as NOTIFY_SETTING_LABEL, SETTING_NAME as NOTIFY_SETTING_NAME

#: Beside Settings' Remote Control check box: what turning it on means (#974).
#: A line for each thing: a screen reader reads the first as you arrive, so
#: it's whole, and what matters most.
ABOUT_REMOTE_CONTROL_NAME = "About Remote Control"
ABOUT_REMOTE_CONTROL = ("Each chat's conversation is copied to claude.ai and kept there.\n"
                        "You can then reach the chat from claude.ai and your other devices.\n"
                        "To change one chat, use Session, Remote Control.")

#: Settings' Claude in Chrome check box (#319). The note Claude is given
#: when it's off points here by these words ("Let Claude use Chrome").
#: No access key: every letter in it is taken in Settings (C by Cancel, whose
#: stock label is "&Cancel" on a Mac and Linux), so it's reached with Tab.
CHROME_SETTING_LABEL = ("Let Claude use Chrome in Claude chats on your subscription (needs "
                        "the Claude in Chrome extension; from the next turn)")
#: Settings' choice for Muse Code's preview (#701). Its access key is Q, free
#: in Settings: N was Windows notifications' already.
MUSE_PREVIEW_SETTING_LABEL = "Include Muse Code chats (preview; restart re&quired)"
#: Settings' OpenSSL choice for Muse Code chats' git. Its access key, C, is
#: free on Windows, the only place it's shown (GTK's Cancel button has C).
#: Who should turn it off is in the user guide, not in a label heard whole.
MUSE_OPENSSL_SETTING_LABEL = "Use Git's OpenSSL &connection in Muse Code chats (restart required)"
#: Settings' prompt suggestions check box (#474). No access key, for the
#: same reason as the Chrome one: every letter in it is taken.
SUGGESTIONS_SETTING_LABEL = ("Suggest what to send next after each reply in Claude chats on "
                             "your subscription (from the next turn)")
#: Settings' limit on Claude chats kept open for Claude's checks for later
#: (#749). No access key, as with the two above, from when Settings was one
#: page and the letters left (j, q, z) weren't in it; it's reached with Tab.
#: (Since the tabs (#939) a letter need only be different on its own tab.)
#: Open for checks Claude sets or for Remote Control (#118); the guide says so.
WAIT_LIMIT_LABEL = "Claude chats kept open at once:"
#: Settings' label for how long a Remote Control chat stays online after each
#: turn (#118). Beside the limit, on its row: Settings mustn't scroll at 100%.
ONLINE_HOURS_LABEL = "Hours a Remote Control chat stays online:"
#: Added to it when Claude Code's own flag says it isn't offering them to
#: this account (platform_paths.claude_offers_prompt_suggestions, #709).
SUGGESTIONS_NOT_OFFERED = (". Claude Code isn't offering suggestions to your account yet, so "
                           "none will appear until Anthropic turns them on for it")


class UnpricedApiDialog(wx.Dialog):
    """Mandatory consent to an unpriced paid chat; Cancel stays default (#685)."""

    def __init__(self, parent, model, allowance):
        super().__init__(parent, title='Send with price unknown?',
                         size=dialog_size(parent, 600, 340),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        warning = ("This spends OpenAI API credits. The Chat Place has no price for "
                   f"{model}, so it can't estimate the cost, and your dollar limits can't stop a message.")
        self.warning = wx.TextCtrl(self, value=warning + '\n\n'
            f'An allowance of up to ${allowance:,.2f} will be held for each message against your overall limit. '
            'This allowance limits later sends; it cannot limit what this message costs. '
            'Stop keeps the allowance when the cost is unknown.',
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
        set_accessible_name(self.warning, 'Price unknown warning')
        self.cancel = wx.Button(self, wx.ID_CANCEL, 'Cancel')
        self.send = wx.Button(self, wx.ID_OK, '&Send on API credits')
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.Add(self.cancel, 0, wx.RIGHT, dip_width(self, 8))
        buttons.Add(self.send)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.warning, 1, wx.EXPAND | wx.ALL, dip_width(self, 12))
        sizer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, dip_width(self, 12))
        self.SetSizer(sizer)
        self.cancel.SetDefault()
        self.SetEscapeId(wx.ID_CANCEL)
        # Start on the warning so every reader can read it, including macOS.
        # Enter in it presses Cancel, the default, never Send, as in any
        # read-only box (default_button.read_only_box_keys).
        wx.CallAfter(self.warning.SetFocus)


class UsageCreditsDialog(wx.Dialog):
    """ "Use usage credits?" (#722): asked when you send to a subscription
    chat on Fable once its turns are charged to usage credits. Ends with
    wx.ID_YES for Use Usage Credits, wx.ID_NO for Change Model, and
    wx.ID_CANCEL for Cancel, Escape or closing it.

    The app's own dialog, not a native message box, so that Cancel is the
    default button and has the focus on every platform: nobody could confirm
    that a Mac honors CANCEL_DEFAULT on a Yes/No/Cancel box, and Return there
    would have spent. Use Usage Credits has no access key, so a stray key
    can't spend either. The question is the dialog's text, which JAWS and
    NVDA read as it opens; VoiceOver and Orca read only the focused control,
    so on a Mac it's Cancel's help as well, and on Linux its description."""

    TITLE = "Use usage credits?"
    CREDITS_LABEL = "Use Usage Credits"  # no "&", on purpose
    MODEL_LABEL = "Change &Model"

    def __init__(self, parent, question: str):
        super().__init__(parent, title=self.TITLE, size=dialog_size(parent, 520, 200),
                         style=wx.DEFAULT_DIALOG_STYLE)
        margin = dip_width(self, 12)
        sizer = wx.BoxSizer(wx.VERTICAL)
        self.question = WrappingText(self, question)
        sizer.Add(self.question, 0, wx.EXPAND | wx.ALL, margin)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.credits = wx.Button(self, wx.ID_YES, self.CREDITS_LABEL)
        row.Add(self.credits, 0, wx.RIGHT, dip_width(self, 8))
        self.change_model = wx.Button(self, wx.ID_NO, self.MODEL_LABEL)
        row.Add(self.change_model, 0, wx.RIGHT, dip_width(self, 8))
        self.cancel = wx.Button(self, wx.ID_CANCEL, "Cancel")
        row.Add(self.cancel, 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM, margin)
        self.SetSizer(sizer)
        _fit_width(self)
        _fit_height(self)
        self.cancel.SetDefault()
        self.SetEscapeId(wx.ID_CANCEL)
        mac_a11y.set_help(self.cancel, question)
        # Orca too read only the title and Cancel as it opened, even with the
        # dialog given the alert role GTK's message boxes have (CI on #745),
        # so there the question is Cancel's description.
        gtk_a11y.set_description(self.cancel, question)
        for button in (self.credits, self.change_model):
            button.Bind(wx.EVT_BUTTON, lambda e, code=button.GetId(): _end_modal(self, code))
        # No press_focused_button_on_a_mac here: on a Mac, AppKit gives Return
        # to the default button's key equivalent before any control sees it,
        # so Return always cancels there, even on Use Usage Credits, which
        # only Space presses. The safe way round, and left so.
        self.CentreOnParent()
        self.cancel.SetFocus()
        wx.CallAfter(self._focus_cancel)

    def _focus_cancel(self):
        if self:
            self.cancel.SetFocus()


class ContinueHereQuestionDialog(wx.Dialog):
    """R in Express on a chat that can't be replied to here (#737): why, and
    whether to continue it here as a copy. Ends with wx.ID_OK for Continue
    Here, wx.ID_CANCEL for Cancel, Escape or closing it.

    The app's own dialog, as UsageCreditsDialog is, so that Cancel is the
    default and has the focus on every platform: a native box's Yes/No
    ignored Escape (bld02's acceptance test), and a Mac may not honor
    CANCEL_DEFAULT, where Return would have started a copy. The question is
    the dialog's text, read as it opens by JAWS and NVDA, and Cancel's help
    on a Mac and its description on Linux, where only the focused control is
    read."""

    CONTINUE_LABEL = "&Continue Here..."  # as File, Continue Here

    def __init__(self, parent, title: str, question: str):
        super().__init__(parent, title=title, size=dialog_size(parent, 520, 200),
                         style=wx.DEFAULT_DIALOG_STYLE)
        margin = dip_width(self, 12)
        sizer = wx.BoxSizer(wx.VERTICAL)
        self.question = WrappingText(self, question)
        sizer.Add(self.question, 0, wx.EXPAND | wx.ALL, margin)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.continue_here = wx.Button(self, wx.ID_OK, self.CONTINUE_LABEL)
        row.Add(self.continue_here, 0, wx.RIGHT, dip_width(self, 8))
        self.cancel = wx.Button(self, wx.ID_CANCEL, "Cancel")
        row.Add(self.cancel, 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM, margin)
        self.SetSizer(sizer)
        _fit_width(self)
        _fit_height(self)
        self.cancel.SetDefault()
        self.SetEscapeId(wx.ID_CANCEL)
        mac_a11y.set_help(self.cancel, question)
        gtk_a11y.set_description(self.cancel, question)
        self.continue_here.Bind(wx.EVT_BUTTON, lambda e: _end_modal(self, wx.ID_OK))
        self.CentreOnParent()
        self.cancel.SetFocus()
        wx.CallAfter(self._focus_cancel)

    def _focus_cancel(self):
        if self:
            self.cancel.SetFocus()


class YesNoDialog(wx.Dialog):
    """Every Yes or No question The Chat Place asks (#774). ``ask_yes_no``
    shows it; nothing makes one of its own (tests/test_yes_no.py). Ends with
    wx.ID_YES, or wx.ID_NO for No, Escape or closing it.

    The app's own dialog, as ContinueHereQuestionDialog is: a native box's
    Yes/No has no answer for Escape on Windows and a Mac, so Escape did
    nothing. The question is the dialog's text, which JAWS and NVDA read as it
    opens, and the default button's help on a Mac and its description on
    Linux, where only the focused control is read. As in Windows' own box, Y
    and N answer without Alt, and Ctrl+C copies the question."""

    def __init__(self, parent, text: str, title: str, default_yes: bool = False,
                 warning: bool = False, on_yes: Optional[Callable[[], None]] = None):
        super().__init__(parent, title=title, size=dialog_size(parent, 480, 160),
                         style=wx.DEFAULT_DIALOG_STYLE)
        self._copied = f"{title}\n\n{text}"
        self._warning = warning
        self._on_yes = on_yes
        margin = dip_width(self, 12)
        self.question = WrappingText(self, text)
        # The default is made first, so it's the first control: on Windows,
        # showing the dialog gives it the focus, once. Given the focus here,
        # while the dialog is hidden, it could be read twice (#959). With two
        # buttons, which is first changes nothing for Tab.
        first, second = ((wx.ID_YES, wx.ID_NO) if default_yes else (wx.ID_NO, wx.ID_YES))
        made = {code: wx.Button(self, code, "&Yes" if code == wx.ID_YES else "&No")
                for code in (first, second)}
        self.yes, self.no, self.default = made[wx.ID_YES], made[wx.ID_NO], made[first]
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(self.yes, 0, wx.RIGHT, dip_width(self, 8))
        row.Add(self.no, 0)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.question, 0, wx.EXPAND | wx.ALL, margin)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM, margin)
        self.SetSizer(sizer)
        _fit_width(self)
        _fit_height(self)
        self.default.SetDefault()
        self.SetEscapeId(wx.ID_NO)
        mac_a11y.set_help(self.default, text)
        gtk_a11y.set_description(self.default, text)
        for button in made.values():
            button.Bind(wx.EVT_BUTTON, lambda e, code=button.GetId(): self._answer(code))
        self.Bind(wx.EVT_CLOSE, lambda e: self._answer(wx.ID_NO))
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        over = wx.GetTopLevelParent(parent) if parent is not None else None
        if over is not None and over.IsShownOnScreen() and not over.IsIconized():
            self.CentreOnParent()
        else:
            self.CentreOnScreen()  # over a hidden or minimized window it would be off the screen
        if wx.Platform != "__WXMSW__":
            # GTK goes by where the buttons are, not which was made first: it
            # gave Yes the focus, and Return deleted a chat (CI's Orca job).
            self.default.SetFocus()
        wx.CallAfter(self._up)

    def _up(self):
        if not self:
            return
        if wx.Window.FindFocus() is not self.default:
            self.default.SetFocus()  # never left on the other answer
        if self._warning:
            platform_paths.warning_sound()

    def _answer(self, code: int):
        act, self._on_yes = self._on_yes, None
        try:
            if code == wx.ID_YES and act is not None:
                act()
        finally:
            _end_modal(self, code)

    def _on_key(self, event):
        key, mods = event.GetKeyCode(), event.GetModifiers()
        if mods == wx.MOD_NONE and key in (ord("Y"), ord("N")):
            self._answer(wx.ID_YES if key == ord("Y") else wx.ID_NO)
        elif mods == wx.MOD_CMD and key == ord("C"):
            clipboard.copy_text(self._copied)
        else:
            event.Skip()


def ask_yes_no(text: str, title: str, parent, default_yes: bool = False,
               warning: bool = False, on_yes: Optional[Callable[[], None]] = None) -> bool:
    """Ask a Yes or No question; True for Yes. Escape and closing it are No.
    ``default_yes``: Enter says Yes, rather than No. ``warning``: what Yes
    does can't be undone, or is worth a second thought; Windows plays its
    warning sound, as for its own box. ``on_yes``: what Yes does, done before
    the question closes, so the focus comes back to a list as it is now: a
    row deleted after that was read first (0.6.9 bld10, JAWS)."""
    dialog = YesNoDialog(parent, text, title, default_yes, warning, on_yes)
    try:
        return dialog.ShowModal() == wx.ID_YES
    finally:
        dialog.Destroy()


class ShortcutsDialog(wx.Dialog):
    def __init__(self, parent, keys=None):
        super().__init__(parent, title="Keyboard Shortcuts", size=dialog_size(parent, 620, 520),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="&Shortcuts:"), 0, wx.LEFT | wx.TOP, 8)
        text = wx.TextCtrl(self, value=shortcuts_text(keys=keys),
                           style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
        set_accessible_name(text, "Keyboard shortcuts")
        sizer.Add(text, 1, wx.EXPAND | wx.ALL, 8)
        close = wx.Button(self, wx.ID_CANCEL, "&Close")
        close.SetDefault()
        sizer.Add(close, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        wx.CallAfter(text.SetFocus)


def permission_note() -> str:
    """New Session's note on permissions, with Answer's key in effect (#635)."""
    return key_name(
        "The permission mode decides what Claude may do without asking. When Claude "
        "asks for permission, asks you a question or has a plan for you to approve, "
        "the turn waits: The Chat Place announces it, the session shows as needing "
        f"you, and {your_key('Ctrl+Shift+A')} answers. Effort is how hard Claude thinks; models "
        "that don't support effort levels ignore it. Change Permission Mode and Change "
        "Effort, in Chat, Chat Settings, change them later.")


#: The note with the default keys, as tests have it.
PERMISSION_NOTE = permission_note()

#: New Session's Charge to choices (#658): (billing route, label).
CHARGE_CHOICES = [("subscription", "Claude subscription"), ("api", "API credits")]
#: Said above the permission note when API credits are chosen (#658).
API_CREDITS_NOTE = ("Every message in this chat is charged to your Claude API key, and "
                    "Fable is offered. Claude.ai connectors aren't available on API "
                    "credits. A chat's charging can't be changed once it's made.")
#: Said in New Session on a plan whose limits include Fable (#722).
FABLE_PLAN_NOTE = ("Fable uses your plan's Fable allowance. If a turn would go past it and "
                   "be charged to usage credits, The Chat Place stops the turn as soon as "
                   "Claude Code says so, and asks each time you send whether to use them.")


class SingleChoiceDialog(wx.Dialog):
    """wx's own single-choice list as it is on Windows, except that it opens
    already on its row (#780).

    wx's takes the focus while it's being made, hidden and on its first row,
    and can only be moved to another row after that. So Windows reported the
    focus on row 1, then on the right row, and NVDA read both, or the right
    one twice, in 46 of 99 openings. Here the row is chosen first, and
    nothing is given the focus until the dialog is shown: ShowModal gives it
    to the list, its first control, once. ``CreateButtonSizer`` isn't used,
    since it focuses the OK button as it makes it."""

    def __init__(self, parent, prompt: str, title: str, choices, selection: int = 0):
        super().__init__(parent, title=title,
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.CreateTextSizer(prompt), wx.SizerFlags().Expand().TripleBorder())
        self._box = wx.ListBox(self, choices=list(choices), style=wx.LB_ALWAYS_SB)
        set_accessible_name(self._box, title)
        self._box.SetSelection(selection if 0 <= selection < len(choices) else 0 if choices
                               else wx.NOT_FOUND)
        self._box.Bind(wx.EVT_LISTBOX_DCLICK, lambda event: self.EndModal(wx.ID_OK))
        sizer.Add(self._box, wx.SizerFlags(1).Expand().TripleBorder(wx.LEFT | wx.RIGHT))
        buttons = wx.StdDialogButtonSizer()
        ok = wx.Button(self, wx.ID_OK)
        buttons.AddButton(ok)
        buttons.AddButton(wx.Button(self, wx.ID_CANCEL))
        buttons.Realize()
        ok.SetDefault()
        # The line wx's own has above its buttons.
        sizer.Add(wx.StaticLine(self), wx.SizerFlags().Expand().DoubleBorder(wx.TOP | wx.LEFT | wx.RIGHT))
        sizer.Add(buttons, wx.SizerFlags().Expand().DoubleBorder())
        self.SetSizerAndFit(sizer)
        self.Centre(wx.BOTH)

    def SetSelection(self, index: int) -> None:
        if 0 <= index < self._box.GetCount():
            self._box.SetSelection(index)

    def GetSelection(self) -> int:
        return self._box.GetSelection()

    def GetStringSelection(self) -> str:
        return self._box.GetStringSelection()


#: What ``single_choice_dialog`` makes: wx's own, except on Windows.
CHOICE_DIALOG = SingleChoiceDialog if wx.Platform == "__WXMSW__" else wx.SingleChoiceDialog


def single_choice_dialog(parent, prompt: str, title: str, choices,
                         list_name: str = "", selection: int = 0):
    """A standard single-choice list, opening on row ``selection``. Give the
    row here, not with SetSelection afterwards: on Windows that's what lets
    it be read once (``SingleChoiceDialog``). Elsewhere it's wx's own. On
    Linux its list has no name of its own (Windows takes the label before
    it), and Orca reached "a table with no name" (#230, found by the Orca
    audit in tools/ui_probe.py), so there it takes the dialog's title. On
    Windows it's a wx list box like the app's own, so it gets their
    accessible too (#647), which reads its row once; its name stays
    Windows' own, from the label before it."""
    if CHOICE_DIALOG is SingleChoiceDialog:
        dialog = SingleChoiceDialog(parent, prompt, title, choices, selection)
    else:
        dialog = wx.SingleChoiceDialog(parent, prompt, title, choices)
        if selection:
            dialog.SetSelection(selection)
    if gtk_a11y.IS_LINUX or wx.Platform == "__WXMSW__" or list_name:
        for child in dialog.GetChildren():
            if isinstance(child, wx.ListBox):
                set_accessible_name(child, list_name or title)
                if list_name and wx.Platform == "__WXMSW__":
                    # A prompt that explains, rather than labels (#118
                    # acceptance): on Windows the list would take all of it
                    # as its name, and the dialog says it again as its text.
                    # The list is named for what it is; the prompt stays the
                    # dialog's text, said once.
                    set_list_items_accessible(child, lambda name=list_name: name,
                                              lambda index, box=child: box.GetString(index))
    return dialog


def codex_permission_prompt(parent, title, folder, plan_access=''):
    """Wrap only the native picker's prompt, using its actual GUI font (#257).
    ``plan_access``: the file access of a chat in Plan mode, which the list
    can't mark as well as Plan (#596, decision 17)."""
    from wx.lib.wordwrap import wordwrap
    from ..ui_text import CODEX_SAVED_RULES_NOTE
    from .permission_hosts import CODEX_REVIEW_NOTE
    dc = wx.ClientDC(parent)
    dc.SetFont(wx.SystemSettings.GetFont(wx.SYS_DEFAULT_GUI_FONT))
    width = min(dip_width(parent, 560), screen_area(parent).width - dip_width(parent, 80))
    plan = (f'In Plan mode, with file access: {plan_access}. Choosing another mode ends Plan.\n'
            if plan_access else '')
    text = (f'Codex permissions for {title}.\nFolder: {folder}.\n' + plan +
            'Finish or Stop active work first.\n\n' + CODEX_REVIEW_NOTE + '\n\n' + CODEX_SAVED_RULES_NOTE)
    return '\n'.join(wordwrap(line, width, dc, breakLongWords=True).rstrip('\n')
                     for line in text.split('\n'))


CONTINUE_NOTE = (
    "This starts a Chat Place session that is a copy of this session, with its "
    "whole conversation so far, so you can carry on and reply here. The original, "
    "in the desktop app or a terminal, isn't changed, and replies here don't "
    "appear in it. The copy starts with nothing allowed beyond its permission "
    "mode.")


def _end_modal(dialog: wx.Dialog, code: int) -> None:
    """EndModal, or (a dialog a test made without showing it) the same
    return code and hidden."""
    if dialog.IsModal():
        dialog.EndModal(code)
    else:
        dialog.SetReturnCode(code)
        dialog.Hide()


# Ending a dialog from background work (#870, #894).
#
# wx ends a modal dialog by telling its event loop to exit, and refuses that
# (an assertion) for a loop that isn't the one running: ended while another
# dialog is open over it (More Options opened while New Session's worktree
# was made, or a dialog that arrived by itself, such as Report a Bug's), the
# dialog was hidden with its loop still running, and every window it had
# disabled stayed that way.
#
# So work that will end its dialog later notes the loop running as it starts
# (``running_loop``: started from a button of the dialog, that is the
# dialog's own), and ``_end_modal_on_top`` ends the dialog only while that
# same loop is the one running again, which is exactly what wx asks for.
#
# What the dialogs over it look like says nothing: a dialog that has been
# ended is hidden and no longer modal at once, while its loop is still the
# running one until its ShowModal returns. Going by that ended the dialog
# under it in that moment, about one time in four on a Mac (#894), and it
# hung as above.
#
# A native panel isn't covered. A file or folder chooser, or a message box,
# on Windows and on a Mac runs no loop of wx's, so with one open over the
# dialog (New Session's Browse) the running loop is still the dialog's, and
# the dialog can be ended under it. On a Mac that may end the open panel
# instead. Not confirmed either way; tracked in #892.
def running_loop():
    """What tells the event loop running now from any other (its address),
    or None with none running (a test with no event loop)."""
    try:
        loop = wx.EventLoopBase.GetActive()
        return wx.siplib.unwrapinstance(loop) if loop is not None else None
    except Exception:  # noqa: BLE001 - then the dialog is ended at once, as before
        return None


#: How often a dialog that finished under another looks again (_end_modal_on_top).
END_MODAL_AGAIN_MS = 200


def _end_modal_on_top(dialog: wx.Dialog, code: int, loop, retry: bool = False) -> None:
    """End ``dialog`` from work that finished in the background (a worktree
    made, a clone or a download done). ``loop``: ``running_loop()`` as that
    work started, the dialog's own. With another loop running now (a dialog
    open over this one, or one just ended whose ShowModal hasn't returned),
    it waits, and closes once its own is running again.

    ``retry``: this is a look again after waiting. A dialog that waits stays
    modal and showing, so one that isn't both any more was ended another
    way meanwhile (Cancel or Escape, once it was on top again) and is left
    as it is: ended again here, New Session would start after Cancel. Both
    are asked because neither says it alone everywhere: a Mac's dialog can
    still say it's showing after its ShowModal has returned (macOS CI on
    #894), and Windows' still says it's modal until its ShowModal returns.
    (The first call still ends a dialog that was never shown, a test's.)"""
    if not dialog or dialog.IsBeingDeleted():
        return
    if retry and not (dialog.IsModal() and dialog.IsShown()):
        return
    if dialog.IsModal() and loop is not None and running_loop() != loop:
        wx.CallLater(END_MODAL_AGAIN_MS, _end_modal_on_top, dialog, code, loop, True)
        return
    _end_modal(dialog, code)


#: The two places a new session can work in (#154).
WORK_IN_FOLDER, WORK_IN_WORKTREE = 0, 1
#: New Session's Start from (#561), before the folder's repository is read.
START_FROM_REMOTE, START_FROM_HERE = 0, 1
START_REMOTE_LABEL = "The remote's main branch, fetched first"
START_HERE_LABEL = "What the folder has checked out"


def _copilot_session_modes():
    from ..providers.copilot_runtime import AGENT_MODE, PLAN_MODE
    return ((AGENT_MODE, "Agent: asks before running commands or changing files"),
            (PLAN_MODE, "Plan: plans first and doesn't edit your files; asks before anything else"))


#: The modes a Copilot chat can be in here (New Session, Change Permission
#: Mode): Copilot's agent and plan modes, both of which ask before acting.
#: Its autopilot mode, which doesn't, is never offered.
COPILOT_SESSION_MODES = _copilot_session_modes()


def copilot_mode_name(mode: str) -> str:
    """A Copilot mode in words: "agent mode", "plan mode" or "another mode"."""
    from ..providers.copilot_runtime import AGENT_MODE, PLAN_MODE
    return {AGENT_MODE: "agent mode", PLAN_MODE: "plan mode"}.get(mode, "another mode")


#: Change Permission Mode's third choice for a Copilot chat (copilot_folder,
#: #426): not one of Copilot's modes, but agent mode with The Chat Place
#: answering for you what only reads, or edits files, inside the chat's
#: folder. Never offered in New Session: it comes with a warning, for a chat
#: already open.
COPILOT_AUTO = "auto"
COPILOT_AUTO_LABEL = ("Auto: reads, and changes files, in the chat's folder without asking; "
                      "asks before running anything else")


def copilot_auto_warning(folder: str) -> str:
    # The commands named are Auto's where this runs: Copilot uses PowerShell
    # on Windows and bash or zsh elsewhere (copilot_folder).
    examples = ("Get-ChildItem, Get-Content, Select-String, cd and git status"
                if sys.platform == "win32" else "ls, cat, cd and git status")
    return (f"In Auto, Copilot reads in {folder} and changes files there without asking you: "
            f"commands such as {examples}, and its own file edits. Use it in a folder that's "
            "backed up or under version control, and not with files you haven't checked: "
            "instructions hidden in a file Copilot reads could steer what it changes.\n\n"
            "It still asks before running anything else, before anything outside the folder, and "
            "before changing files that can make a program run, such as .git and .vscode. The Chat "
            "Place checks what each "
            "command says, which is a strict check, not a lock.\n\n"
            "Auto stays on for this chat until you choose Agent or Plan.\n\n"
            "Turn on Auto for this chat?")


#: What New Session says about a Copilot chat (#352).
COPILOT_NOTE = ("Copilot uses your GitHub Copilot sign-in, and each message uses requests from "
                "your Copilot plan. Model lists the models Copilot offered your last Copilot "
                "chat here, each with the premium requests a message costs; Copilot's own "
                "choice is first. Change Model, in Chat, Chat Settings, changes it later. "
                "Effort is Copilot's "
                "own. Permission mode chooses agent mode, which can change your files, or "
                "plan mode, which plans first and doesn't edit them; Change Permission "
                "Mode, in Chat, Chat Settings, switches it later. In both, Copilot asks before it runs a command or "
                "changes a file: "
                "each request appears in Answer, where you can allow it once or deny it. "
                "The Chat Place won't send to Copilot in a folder whose Copilot hooks could act "
                "without asking you.")


COPILOT_CONTINUE_NOTE = (
    "The copy is a new Copilot chat of The Chat Place's own, in the same folder. Copilot can't "
    "copy a chat, so your first message goes with the conversation so far: your messages and "
    "Copilot's replies, newest kept if it's long, but not the commands it ran or their output. "
    "The original chat isn't changed.")


def muse_note() -> str:
    """What New Session says about a Muse Code chat. A function, not a
    constant, so it names your key for Review Permission if you changed it
    after the app started (#635)."""
    return ("Muse Code chats start here and run on your Meta account. Model lists the models "
            "Muse Code offers, after its own default. Effort lists the efforts the chosen model "
            "offers, after the model's default. Permission mode is Muse Code's permission "
            "profile, Ask me unless you choose another. In Read only and Ask me, Muse Code "
            "asks before it runs a command or changes a file, and each request is announced "
            f"even while you read another chat. Press {key_name(your_key('Ctrl+Shift+A'))} to "
            "allow it once, deny it or answer its question, or Stop cancels the turn. In "
            "Auto-review an AI reviewer may approve instead, and in Unrestricted nothing asks "
            "you and commands " + MUSE_UNRESTRICTED_REACH + ": either is confirmed when you "
            "press Start. Change Model, Change Effort and "
            "Change Permission Mode, in Chat, Chat Settings, change them later. The Chat Place "
            "never sends to a Muse Code chat it didn't start.")


#: New Session's first Model choice for Muse Code: no model is set, so the
#: chat starts on the one Muse Code would choose itself (its own settings,
#: not the catalog's isDefault: checked on installed 1.4.24).
MUSE_DEFAULT_MODEL = "Muse Code's default"
#: Continue Here's first Model and Effort choice for Muse Code (#701): a copy
#: starts on the original chat's own.
MUSE_SAME_AS_ORIGINAL = "Same as the original chat"
#: What Continue Here says about a Muse Code chat (#701).
MUSE_CONTINUE_NOTE = (
    "The copy is a new Muse Code chat of The Chat Place's own, in the same folder, with the "
    "whole conversation so far, Muse Code's tool calls included. Model and Effort start the same "
    "as the original's. Muse Code notes in the original chat's record that it was copied; its "
    "conversation isn't changed, and it's never sent anything.")


def _refill(choice, labels) -> None:
    """Give a wx.Choice ``labels`` only if they changed: refilling one you're
    on re-announces it, and resets it while its list is open (#843)."""
    if list(choice.GetStrings()) != list(labels):
        focused = gtk_a11y.holds_focus(choice)  # Linux only
        choice.Set(labels)
        if focused and not gtk_a11y.holds_focus(choice):
            # GTK turns a drop-down off while it's empty, which takes the
            # focus from it, and doesn't give it back: you were nowhere, and
            # Shift+Tab went to the dialog's last button (#996).
            choice.SetFocus()


def _clock(when=None) -> str:
    """A time of day as it's said in the US: "2:41 PM"."""
    moment = time.localtime(when)
    return f"{moment.tm_hour % 12 or 12}:{moment.tm_min:02d} {'AM' if moment.tm_hour < 12 else 'PM'}"


class ModelDetailsDialog(wx.Dialog):
    """Browse without changing the parent choice until Use is pressed."""

    def __init__(self, parent, provider, choices, selected, status, refresh, feedback=None):
        super().__init__(parent, title=f"About models: {provider}",
                         size=dialog_size(parent, 740, 620),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._refresh = refresh
        self._feedback = feedback or (lambda text: None)
        self._busy = False
        self.chosen = None
        self._choices = ()
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(wx.StaticText(self, label="&Models:"), 0, wx.LEFT | wx.TOP, 10)
        self.models = wx.ListBox(self, style=wx.LB_SINGLE)
        set_accessible_name(self.models, "Models")
        self.models.SetMinSize(dip(self, -1, 130))
        outer.Add(self.models, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        outer.Add(wx.StaticText(self, label="Model &details:"), 0, wx.LEFT | wx.TOP, 10)
        self.details = _read_only_text(self, "", "Model details")
        outer.Add(self.details, 2, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        outer.Add(wx.StaticText(self, label="List &status:"), 0, wx.LEFT | wx.TOP, 10)
        self.status = _read_only_text(self, status, "List status")
        self.status.SetMinSize(dip(self, -1, 74))
        outer.Add(self.status, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.use_btn = wx.Button(self, wx.ID_OK, "&Use selected model")
        self.refresh_btn = wx.Button(self, label="&Refresh model list")
        self.close_btn = wx.Button(self, wx.ID_CANCEL, "&Close")
        for button in (self.use_btn, self.refresh_btn, self.close_btn):
            row.Add(button, 0, wx.RIGHT, 8)
        outer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 10)
        self.SetSizer(outer)
        self.SetEscapeId(wx.ID_CANCEL)
        # Enter while reading must not silently choose a different model.
        self.close_btn.SetDefault()
        self.models.Bind(wx.EVT_LISTBOX, lambda e: self._show_details())
        self.use_btn.Bind(wx.EVT_BUTTON, self._use)
        self.refresh_btn.Bind(wx.EVT_BUTTON, self._reload)
        self.update_models(choices, selected, status)
        wx.CallAfter(lambda: self and not self.IsBeingDeleted() and self.models.SetFocus())

    def update_models(self, choices, selected, status):
        if not self or self.IsBeingDeleted():
            return
        self._choices = tuple(choices)
        labels = [m.label for m in self._choices]
        if list(self.models.GetStrings()) != labels:
            # Only when it changed: refilling the list re-announces it.
            self.models.Set(labels)
        index = next((i for i, m in enumerate(self._choices) if m.model == selected), wx.NOT_FOUND)
        if self.models.GetSelection() != index:
            self.models.SetSelection(index)
        self.status.ChangeValue(status)
        self._show_details()

    def browsing(self):
        """The model being read about, or None."""
        index = self.models.GetSelection()
        return self._choices[index].model if 0 <= index < len(self._choices) else None

    def _show_details(self):
        index = self.models.GetSelection()
        valid = 0 <= index < len(self._choices)
        self.details.ChangeValue(self._choices[index].text if valid else
                                 "Choose a model to read its details.")
        self.use_btn.Enable(valid and not self._busy)

    def _use(self, _event=None):
        index = self.models.GetSelection()
        if not self._busy and 0 <= index < len(self._choices):
            self.chosen = self._choices[index].model
            _end_modal(self, wx.ID_OK)

    def _reload(self, _event=None):
        if self._busy:
            return
        self._busy = True
        # Disabling the focused button leaves GTK with no focused child,
        # so Escape stops reaching the dialog. _busy rejects repeat presses.
        self.use_btn.Disable()
        self.status.ChangeValue("Reading the list again. The list below stays until then.")
        self._feedback("Reading the model list again.")
        def done(choices, status):
            if not self or self.IsBeingDeleted():
                return
            self._busy = False
            self.update_models(choices, self.browsing(), status)
            self._feedback(status)
        try:
            self._refresh(done)
        except Exception:  # noqa: BLE001 - the list there was stays
            done(self._choices, "The list couldn't be read, so the list from before is still here.")


class NewSessionDialog(wx.Dialog):
    """Folder, where in it to work, title, model, permission mode, first message.

    The folder is typed, chosen from ``recent`` (the folders sessions have
    used, #154), browsed for, or cloned From GitHub. Work In chooses the
    folder as it is or a new git worktree on a branch of its own, which is
    made when Start is pressed.

    With ``continue_from`` (a desktop session's title, #189) it continues that
    session as a copy: the folder is the session's own and can't be changed,
    and the title starts as "<title> (continued)".
    """

    def __init__(self, parent, default_folder: str, continue_from: str = "",
                 recent=(), projects_root: str = "", feedback=None, clone_root: str = "",
                 remove_recent=None, providers=("claude",), provider="claude", source_state="", load_models=None, load_rules=None,
                 title_text: str = "", message: str = "", copilot_models=(),
                 copilot_plan: bool = True, load_chat_choices=None, api_key: bool = False,
                 openai_key: bool = False, load_api_models=None, load_copilot_models=None,
                 load_claude_models=None, load_muse_choices=None):
        """``api_key``: a Claude API key is kept, so Charge to is offered (#658).
        ``load_muse_choices(callback)`` reads Muse Code's models and profiles
        in the background, then calls ``callback(choices, error)``."""
        title = f"Continue Here: {continue_from}" if continue_from \
            else "New Chat Place Session"
        super().__init__(parent, title=title, size=dialog_size(parent, 680, 620),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.continuing = bool(continue_from)
        self._source_state = source_state
        self._projects_root = projects_root or default_folder
        self._clone_root = clone_root or self._projects_root
        self._feedback = feedback or (lambda text: None)
        #: The Claude plan (#722), from the window: whether Fable is offered.
        plan = getattr(parent, "claude_plan", "")
        self._claude_plan = plan if isinstance(plan, str) else ""
        self._load_api_models = load_api_models
        self._load_models = load_models
        self._load_copilot_models = load_copilot_models
        #: ``load_claude_models(billing, folder, done, use_kept)`` (#843).
        self._load_claude_models = load_claude_models
        #: billing route: the ClaudeModel tuple Claude Code last listed.
        self._claude_catalogs = {}
        self._claude_status = {}
        self._claude_requests = {}
        #: A pinned Claude version chosen in About models, offered in Model.
        self._claude_pinned = ""
        self._model_details_dialog = None
        self._model_fetch_status = {}
        self._model_requests = {}
        self._copilot_model_request = 0
        #: (value, label) of each item in Model and in Effort, so a choice is
        #: read and kept by its value, never by where it is in the list.
        self._model_entries = []
        self._effort_entries = []
        self._api_models = ()
        self._api_models_requested = False
        # Takes a folder off the recent list for good (#215): True if it did.
        self._remove_recent = remove_recent
        self._repo = None           # workplaces.RepoInfo of the folder, or None
        self._repo_for = None       # the folder being read, or read
        self._repo_known = False    # whether _repo is the answer for _repo_for
        self._worktree = ""         # made by Start
        #: What Start made, as it's said ("Made worktree …, from origin/main.", #561).
        self.worktree_said = ""
        self._start_remote = ""     # the remote's default branch, such as origin/main
        self._base_ref_head = False  # Claude Code's worktree.baseRef is "head"
        self._start_chosen = False  # you chose Start from, so it isn't reset
        self._making = False        # a worktree is being made
        self._fetches = {}          # folder: the thread fetching its remotes for Branch (#622)
        self._branch_open = False   # Branch's list is open
        self._pending_branches = None  # Branch's items, waiting for its list to shut
        self._folder_timer = None   # reads a folder chosen from the list, shortly
        outer = wx.BoxSizer(wx.VERTICAL)
        grid = wx.FlexGridSizer(cols=2, vgap=8, hgap=8)
        grid.AddGrowableCol(1, 1)
        self._providers = tuple(p for p in providers if p in ("claude", "codex", "copilot", "muse")) or ("claude",)
        self._provider = provider if provider in self._providers else self._providers[0]
        self.provider_choice = None
        self._control_provider = "claude"
        self._load_rules = load_rules
        self._rules_for = None
        self._rule_count = None
        self._rules_error = ""
        #: The Copilot modes offered: agent only for a chat made to join an
        #: agent conversation (#424).
        self._copilot_modes = COPILOT_SESSION_MODES if copilot_plan else COPILOT_SESSION_MODES[:1]
        #: (value, label) of each model Copilot last offered (#352).
        self._copilot_models = tuple(copilot_models)
        #: provider: (model value, effort value, permission mode's index) to
        #: put back on switching back to it. None: Claude's, from the form.
        prefs = getattr(parent, "speech", None)
        read_only = continue_from or getattr(prefs, "codex_read_only", False) is True
        remember = not continue_from and getattr(prefs, "codex_remember_model", False) is True
        model = prefs.codex_last_model if remember else ""
        effort = prefs.codex_last_effort if model else ""
        # Start with the last subscription choice. A failed read keeps it,
        # just as it keeps a previously loaded list. The first successful
        # read replaces it, even if the model is no longer offered.
        self._codex_models = ()
        if model:
            from ..providers.codex_models import CodexModel
            self._codex_models = (CodexModel(model, f"{model} (remembered)",
                                             (effort,) if effort else (), "", False,
                                             catalog_source="remembered"),)
        # A remembered subscription model must never seed a paid send.
        # Keep the two pickers independent when using remembered choices.
        self._separate_codex_models = remember
        self._shown_billing = "subscription"
        self._saved_choices = {"claude": None,
                               "codex-api": ("", "", 0 if read_only else 1),
                               "codex": (model, effort, 0 if read_only else 1),
                               "copilot": ("", "", 0)}
        self._codex_model_error = False
        self._codex_models_loaded = False
        self._deferred_codex_models = None
        # Muse Code's choices, read in the background when it's chosen: until
        # then Model and Effort offer only Muse's own, and Permission mode its
        # four profiles. Kept by value, so a list read again keeps your place.
        from ..providers.muse import PROFILE_LABELS
        self._load_muse_choices = load_muse_choices
        self._muse_requested = False
        self._muse_models = ()  # (id, label, tiers, default tier) each
        self._muse_profiles = tuple(PROFILE_LABELS.items())
        self._muse_profile_choice = ":ask-me"
        self._muse_status = ""
        self._saved_choices["muse"] = ("", "", 0)
        if len(self._providers) > 1:
            grid.Add(wx.StaticText(self, label="Pro&vider:"), 0, wx.ALIGN_CENTER_VERTICAL)
            # Each provider's own name ("Muse Code", not "Muse"), as the
            # session list's Provider column says it.
            self.provider_choice = wx.Choice(self, choices=[provider_label(p) for p in self._providers])
            self.provider_choice.SetSelection(self._providers.index(self._provider))
            set_accessible_name(self.provider_choice, "Provider")
            grid.Add(self.provider_choice, 1, wx.EXPAND)

        grid.Add(wx.StaticText(self, label="&Folder:"), 0, wx.ALIGN_CENTER_VERTICAL)
        if continue_from:
            # Multi-line, though it looks like a one-line box: Tab went straight
            # past a one-line read-only box. No scroll bar, whose arrows were
            # crammed into the one line: _fit_folder makes it tall enough for
            # the whole path instead. Filled like a button, as a white box of
            # that shape looks like one to type in; the system's own pair of
            # colours, so High Contrast keeps its contrast.
            self.folder = _read_only_text(self, default_folder, "Folder",
                                          style=wx.TE_NO_VSCROLL)
            self.folder.SetBackgroundColour(wx.SystemSettings.GetColour(wx.SYS_COLOUR_BTNFACE))
            self.folder.SetForegroundColour(wx.SystemSettings.GetColour(wx.SYS_COLOUR_BTNTEXT))
        else:
            # Typed, or one of the recent folders (Up and Down, or Alt+Down).
            recent = [f for f in recent if f]
            self.folder = wx.ComboBox(self, value=recent[0] if recent else default_folder,
                                      choices=recent, style=wx.CB_DROPDOWN)
            if recent:
                # Chosen, not just typed in: otherwise the first Down Arrow
                # chooses the folder that's already there.
                self.folder.SetSelection(0)
            set_accessible_name(self.folder, "Folder")
        grid.Add(self.folder, 1, wx.EXPAND)
        # The buttons on a row of their own under the box, which then has
        # the width the other fields have: beside it, they left it a third
        # narrower, showing only the end of a path (#178). Tab still goes
        # from the box to them, as they're made in that order.
        self.browse_btn = wx.Button(self, label="&Browse...")
        self.github_btn = wx.Button(self, label="From &GitHub...")
        # Disabled as well as hidden: on Windows a hidden button still answers
        # its Alt key, so continuing, Alt+B changed a folder the copy ignores
        # and Alt+G offered to clone, then left the focus on a hidden button.
        for button in (self.browse_btn, self.github_btn):
            button.Show(not continue_from)
            button.Enable(not continue_from)
        if not continue_from:
            folder_buttons = wx.BoxSizer(wx.HORIZONTAL)
            folder_buttons.Add(self.browse_btn, 0, wx.RIGHT, 6)
            folder_buttons.Add(self.github_btn, 0)
            grid.Add((0, 0))
            grid.Add(folder_buttons, 0)

        # No access key on these two when continuing: a hidden label still
        # takes its Alt key, which moved the focus on to Title.
        self.work_in_label = wx.StaticText(self, label="Work in:" if continue_from
                                           else "Work &in:")
        grid.Add(self.work_in_label, 0, wx.ALIGN_CENTER_VERTICAL)
        self.work_in = wx.Choice(self, choices=["The folder as it is", "A new worktree"])
        self.work_in.SetSelection(WORK_IN_FOLDER)
        set_accessible_name(self.work_in, "Work in")
        grid.Add(self.work_in, 1, wx.EXPAND)

        self.branch_label = wx.StaticText(
            self, label=("Branch" if continue_from else "B&ranch")
            + " (choose one, or type a new name):")
        grid.Add(self.branch_label, 0, wx.ALIGN_CENTER_VERTICAL)
        self.branch = wx.ComboBox(self, style=wx.CB_DROPDOWN)
        set_accessible_name(self.branch, "Branch (choose one, or type a new name)")
        grid.Add(self.branch, 1, wx.EXPAND)

        # Where a new branch starts (#561). Only for a new branch: an
        # existing one is checked out as it is.
        self.start_label = wx.StaticText(self, label="Start from:" if continue_from
                                         else "St&art from:")
        grid.Add(self.start_label, 0, wx.ALIGN_CENTER_VERTICAL)
        self.start_from = wx.Choice(self, choices=[START_REMOTE_LABEL, START_HERE_LABEL])
        self.start_from.SetSelection(START_FROM_REMOTE)
        set_accessible_name(self.start_from, "Start from")
        grid.Add(self.start_from, 1, wx.EXPAND)
        for control in (self.work_in_label, self.work_in, self.branch_label, self.branch,
                        self.start_label, self.start_from):
            control.Show(not continue_from)
            control.Enable(not continue_from)

        grid.Add(wx.StaticText(self, label="&Title:"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.title_text = wx.TextCtrl(self, value=f"{continue_from} (continued)"
                                      if continue_from else title_text)
        set_accessible_name(self.title_text, "Title (optional)")
        grid.Add(self.title_text, 1, wx.EXPAND)
        if continue_from:
            self.folder.SetMinSize((-1, self.title_text.GetBestSize().height))

        # How a Claude chat is charged (#658), fixed once it's made: offered
        # only once a Claude API key has been added. A choice, not radio
        # buttons, so Tab always stops on it with one chosen (#428). No
        # access key: every letter of "Charge to" is taken in this dialog.
        self._api_key = bool(api_key)
        self._openai_key = bool(openai_key)
        self.charge_label = wx.StaticText(self, label="Charge to:")
        grid.Add(self.charge_label, 0, wx.ALIGN_CENTER_VERTICAL)
        self.charge = wx.Choice(self, choices=[label for _v, label in CHARGE_CHOICES])
        self.charge.SetSelection(0)  # the subscription, always the default
        set_accessible_name(self.charge, "Charge to")
        grid.Add(self.charge, 1, wx.EXPAND)
        self.charge.Bind(wx.EVT_CHOICE, lambda e: self._on_charge())
        if not (self._api_key and self._provider == "claude"):
            for control in (self.charge_label, self.charge):
                control.Hide()
                control.Disable()

        self.model_label = wx.StaticText(self, label="Mo&del:")
        grid.Add(self.model_label, 0, wx.ALIGN_CENTER_VERTICAL)
        self.model = wx.Choice(self)
        set_accessible_name(self.model, "Model")
        self.model.Bind(wx.EVT_CHOICE, self._on_model)
        grid.Add(self.model, 1, wx.EXPAND)
        # L: the form's other fields have every earlier letter of the label.
        self.about_models_btn = wx.Button(self, label="About mode&ls...")
        self.about_models_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_about_models())
        grid.Add((0, 0))
        grid.Add(self.about_models_btn, 0)

        # Effort (#189). What it does is in the note below, with permissions.
        self.effort_label = wx.StaticText(self, label="&Effort:")
        grid.Add(self.effort_label, 0, wx.ALIGN_CENTER_VERTICAL)
        self.effort_choice = wx.Choice(self)
        set_accessible_name(self.effort_choice, "Effort")
        grid.Add(self.effort_choice, 1, wx.EXPAND)
        # Claude Code's own default model and effort to start with.
        self._set_model_entries(self._claude_entries(), "")
        self._set_effort_entries(self._claude_effort_entries(""), "")

        self.mode_label = wx.StaticText(self, label="Permission m&ode:")
        grid.Add(self.mode_label, 0, wx.ALIGN_CENTER_VERTICAL)
        self.mode = wx.Choice(self, choices=[label for _v, label in PERMISSION_MODES])
        set_accessible_name(self.mode, "Permission mode")
        values = [v for v, _l in PERMISSION_MODES]
        self.mode.SetSelection(values.index(DEFAULT_PERMISSION_MODE))
        grid.Add(self.mode, 1, wx.EXPAND)

        # Agent, instructions, output style and more folders (#468), Claude
        # only, in a small dialog of their own so this one stays as it was.
        from ..chat_options import ChatOptions
        self._load_chat_choices = load_chat_choices
        self._chat_options = ChatOptions()
        self._chat_folders = []
        self.chat_options_btn = wx.Button(self, label="C&hat Options...")
        self.chat_options_summary = wx.StaticText(self, label="")
        options_row = wx.BoxSizer(wx.HORIZONTAL)
        options_row.Add(self.chat_options_btn, 0, wx.RIGHT, 8)
        options_row.Add(self.chat_options_summary, 1, wx.ALIGN_CENTER_VERTICAL)
        # The spacer is hidden with the row too: a row with anything shown
        # keeps the grid's gap, 8 pixels too many for Codex and Copilot.
        self._chat_options_spacer = grid.Add((0, 0))
        grid.Add(options_row, 1, wx.EXPAND)
        self._update_chat_options_summary()
        outer.Add(grid, 0, wx.EXPAND | wx.ALL, 10)

        # A read-only text box rather than a static label, so it is in the tab
        # order and a screen reader reaches it.
        about = "About continuing" if continue_from else "About permissions"
        outer.Add(wx.StaticText(self, label=f"{about.replace('About ', 'About &')}:"),
                  0, wx.LEFT, 10)
        note = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2,
                           # Fable's note too, on a plan with it (#722).
                           value=self._claude_note())
        set_accessible_name(note, about)
        self.note = note  # sized to its text once it has its width, below
        outer.Add(note, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        outer.Add(wx.StaticText(self, label="First &message:"), 0, wx.LEFT | wx.TOP, 10)
        # A reply sent on to a new chat (#378) starts here, to read first.
        self.message = TypingBox(self, value=message)
        set_accessible_name(self.message, "First message")
        # Console output goes in as a code block, as in the reply box (#701).
        self.message.Bind(wx.EVT_TEXT_PASTE, self._on_message_paste)
        outer.Add(self.message, 1, wx.EXPAND | wx.ALL, 10)

        buttons = wx.StdDialogButtonSizer()
        ok = wx.Button(self, wx.ID_OK, "&Start")
        ok.SetDefault()
        buttons.AddButton(ok)
        buttons.AddButton(wx.Button(self, wx.ID_CANCEL))
        buttons.Realize()
        outer.Add(buttons, 0, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(outer)
        # Laid out now, before it's shown: the title box was still its small
        # first size (110 pixels) when its text was set, so Continue Here
        # showed only the title's end, "ad test (continued)", though the
        # whole title fits the 540-pixel box (#178).
        self.Layout()
        self._fit_folder()
        self._fit_note()

        self.browse_btn.Bind(wx.EVT_BUTTON, self._on_browse)
        self.chat_options_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_chat_options())
        self.github_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_github())
        ok.Bind(wx.EVT_BUTTON, self._on_ok)
        self.Bind(wx.EVT_BUTTON, self._on_cancel, id=wx.ID_CANCEL)
        self.start_btn = ok
        #: Each field whose control can be turned off, with its label's words.
        self._keyed_labels = (
            (self.branch_label, self.branch, "B&ranch (choose one, or type a new name):"),
            (self.start_label, self.start_from, "St&art from:"),
            (self.model_label, self.model, "Mo&del:"),
            (self.effort_label, self.effort_choice, "&Effort:"),
            (self.mode_label, self.mode, "Permission m&ode:"))
        self._sync_access_keys()
        if not continue_from:
            self.folder.Bind(wx.EVT_COMBOBOX, lambda e: self._folder_chosen())
            self.folder.Bind(wx.EVT_KILL_FOCUS, self._on_folder_left)
            self.folder.Bind(wx.EVT_KEY_DOWN, self._on_folder_key)
            self.work_in.Bind(wx.EVT_CHOICE, lambda e: self._on_work_in())
            self.branch.Bind(wx.EVT_TEXT, lambda e: self._sync_start_from())
            self.branch.Bind(wx.EVT_COMBOBOX, lambda e: self._sync_start_from())
            self.branch.Bind(wx.EVT_COMBOBOX_DROPDOWN, self._on_branch_open)
            self.branch.Bind(wx.EVT_COMBOBOX_CLOSEUP, self._on_branch_shut)
            self.start_from.Bind(wx.EVT_CHOICE, self._on_start_from)
            self.refresh_repo()
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        if self.provider_choice is not None:
            self.provider_choice.Bind(wx.EVT_CHOICE, self._on_provider)
        if self._provider in ("codex", "copilot", "muse"):
            self._on_provider()
        if load_models is not None and "codex" in self._providers:
            wx.CallAfter(self._request_model_catalog, "subscription")
        if load_claude_models is not None and "claude" in self._providers:
            wx.CallAfter(self._request_claude_models, "subscription")
        # Continuing, the folder is fixed: start at the first thing to type.
        # Before showing too: moved only after, JAWS read Folder first and
        # never said the dialog's title.
        if self.continuing:
            self.message.SetFocus()
        wx.CallAfter(self._focus_first)

    def _on_message_paste(self, event):
        if not paste.paste_console_as_code(self.message, self._feedback):
            event.Skip()

    def _focus_first(self):
        if self:
            (self.message if self.continuing else self.provider_choice or self.folder).SetFocus()
            # A backstop for the title's start being in view (#178): the
            # layout before showing is what puts it there.
            self.title_text.SetInsertionPoint(0)
            self.title_text.ShowPosition(0)

    def _fit_folder(self):
        """Continue Here's Folder box tall enough for its whole path, which
        wraps: one line stays one line, but with no scroll bar a long one's end
        would be out of sight for anyone looking. The arrow keys read it by
        character and by wrapped line either way."""
        if not self.continuing:
            return
        self.Layout()
        # As _fit_note: a little narrower than the box draws text.
        width = self.folder.GetClientSize().width - 10
        if width <= 40:
            return
        dc = wx.ClientDC(self.folder)
        dc.SetFont(self.folder.GetFont())
        wide = dc.GetTextExtent(self.folder.GetValue()).width
        if wide > width:
            # One over: it breaks between folder names, short of the edge.
            extra = wide // width + 1
            self.folder.SetMinSize((-1, self.title_text.GetBestSize().height
                                    + extra * self.folder.GetCharHeight()))

    def _fit_note(self):
        """The About box tall enough for its whole note at its width (#178:
        Continue Here's note is two paragraphs, and a fixed four lines cut
        its third line through the middle). Measured, not counted, so a
        bigger font or a narrower window still fits it."""
        from wx.lib.wordwrap import wordwrap
        self.Layout()
        # A little narrower than the box draws text, so it never counts a
        # line short (at some widths it counts one more than there is).
        width = self.note.GetClientSize().width - 10
        if width <= 40:
            return
        dc = wx.ClientDC(self.note)
        dc.SetFont(self.note.GetFont())
        lines = sum(len(wordwrap(paragraph, width, dc).rstrip("\n").split("\n"))
                    for paragraph in self.note.GetValue().split("\n"))
        # Plus the box's own padding, which grows with the scaling (#185).
        padding = dip_width(self, 12)
        char = self.note.GetCharHeight()
        whole = char * lines + padding
        self.note.SetMinSize((-1, whole))
        # First message keeps four lines: the whole note had left it one at
        # 175% (Codex's note, #368). When everything is then taller than the
        # dialog, the dialog grows into the screen's spare height before it's
        # shown (centred again, so its foot stays on screen), and past that
        # the note gives up whole lines, keeping three and scrolling. Only
        # then does First message give way, down to one line, rather than
        # Start and Cancel being pushed out of the window.
        line = self.message.GetCharHeight()
        self.message.SetMinSize((-1, line * 4 + padding))
        self.Layout()
        over = self.GetSizer().GetMinSize().height - self.GetClientSize().height
        if over > 0 and not self.IsShown():
            room = screen_area(self).height - SCREEN_MARGIN - self.GetSize().height
            grow = min(over, max(room, 0))
            if grow:
                self.SetSize(self.GetSize().width, self.GetSize().height + grow)
                self.CentreOnParent(wx.VERTICAL)
                over -= grow
        if over > 0:
            fit = max(3, (whole - over - padding) // char)
            self.note.SetMinSize((-1, char * fit + padding))
            self.Layout()
            over = self.GetSizer().GetMinSize().height - self.GetClientSize().height
            if over > 0:
                self.message.SetMinSize((-1, max(line + padding, line * 4 + padding - over)))
        self.Layout()

    def _on_char_hook(self, event):
        # Only a key pressed in this dialog. One passed up from a dialog open
        # over it (Model Details, From GitHub) would start the session from
        # under that dialog, and the loop noted for the worktree
        # (make_worktree) would be that dialog's, not this one's (#894).
        source = event.GetEventObject()
        if source is not None and wx.GetTopLevelParent(source) is not self:
            event.Skip()
            return
        # Ctrl+Enter starts the session from anywhere, as Send does elsewhere.
        if event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and event.ControlDown():
            self._on_ok(None)
            return
        if (self.continuing and event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
                and self._focus() is self.folder):
            # Says where to go, rather than pressing Start as Enter in another
            # read-only box presses the default button (default_button). It
            # was written when the box kept Enter and said nothing, which
            # sounds like a broken key.
            self._feedback("Tab to Title, or on to Start.")
            return
        if plain_enter(event) and self._focus() is self.note:
            # Start begins work, so reading about permissions never starts it,
            # as in Retry from Here (Kelly, on #785): Enter says where to go.
            self._feedback("Tab to First message, or on to Start.")
            return
        event.Skip()

    def _focus(self):
        return wx.Window.FindFocus()

    def _on_folder_key(self, event):
        # Delete on a recent folder (#215). On the box itself, not the
        # dialog's char hook: with the list open (Alt+Down) the hook never
        # hears a key, and Delete went on to empty the box.
        if event.GetKeyCode() in (wx.WXK_DELETE, wx.WXK_NUMPAD_DELETE) \
                and not event.HasAnyModifiers() and self.remove_recent_folder():
            return
        event.Skip()

    def _recent_under_delete(self) -> int:
        """The recent folder Delete would take off the list (#215), or
        NOT_FOUND. Only when the box holds that folder as it was chosen and
        all selected, as arrowing leaves it, so Delete still edits a folder
        being typed or changed, and does nothing at the end of one, as ever.
        With the list open, the folder it's on is the current selection."""
        index = self.folder.GetCurrentSelection()
        if index == wx.NOT_FOUND:
            index = self.folder.GetSelection()
        if index == wx.NOT_FOUND or index >= self.folder.GetCount():
            return wx.NOT_FOUND
        value = self.folder.GetValue()
        if value != self.folder.GetString(index):
            return wx.NOT_FOUND
        if value and self.folder.GetTextSelection() == (0, len(value)):
            return index
        return wx.NOT_FOUND

    def remove_recent_folder(self) -> bool:
        """Delete on a recent folder: take it off the list, here and for good,
        and go to the next one (the one before, if it was the last)."""
        index = self._recent_under_delete()
        if index == wx.NOT_FOUND or self._remove_recent is None:
            return False
        folder = self.folder.GetString(index)
        if not self._remove_recent(folder):
            return True  # couldn't be saved, and the caller said so
        # Closed first, so the open list isn't changed under it.
        self.folder.Dismiss()
        self.folder.Delete(index)
        name = os.path.basename(folder.rstrip("\\/")) or folder
        count = self.folder.GetCount()
        if count:
            self.folder.SetSelection(min(index, count - 1))
            said = f"Removed {name} from recent folders."
        else:
            self.folder.ChangeValue(self._projects_root)
            said = f"Removed {name} from recent folders. None left."
        self.folder.SelectAll()
        self._folder_chosen()
        # Not the folder now in the box: the screen reader reads that as
        # the box's value changes, and saying it too read it twice.
        self._feedback(said)
        return True

    def _folder_chosen(self):
        # Arrowing through the recent folders chooses each in turn: read the
        # one stopped on, not every one passed (each read runs git a few times).
        if self._folder_timer is not None:
            self._folder_timer.Stop()
        self._folder_timer = wx.CallLater(300, lambda: self and self.refresh_repo())

    def _on_folder_left(self, event):
        event.Skip()
        wx.CallAfter(lambda: self and self.refresh_repo())

    def _sync_access_keys(self):
        """A label's Alt key only while its control is on (#515). A turned-off
        control can't take focus, so Windows gave its key to the next one that
        could: under Copilot, Alt+E and Alt+D went to Permission mode. A screen
        reader also reported the key, from the label before the control.

        IsThisEnabled, not IsEnabled: while About models is open, Windows
        disables this whole dialog, and IsEnabled then says every control is
        off, so a list read meanwhile took Model's and Effort's keys away for
        good (#843, found in acceptance testing of 0.6.6 bld01)."""
        for label, control, text in self._keyed_labels:
            wanted = text if control.IsThisEnabled() else text.replace("&", "")
            if label.GetLabel() != wanted:
                label.SetLabel(wanted)

    def _on_cancel(self, event):
        if self._making:
            # The worktree is half made: let git finish, then Start or
            # Cancel again. Leaving now would leave a worktree nobody uses.
            self._feedback("Still making the worktree.")
            return
        event.Skip()

    # -- the folder's repository and branches (read in the background, #154:
    # git, or a folder on a network drive, can be slow to answer)

    def refresh_repo(self):
        """Read the folder's git repository again, if the folder changed:
        the branches offered, and what Work In says about the folder."""
        self._refresh_rules()
        if self.continuing:
            return
        folder = self.folder.GetValue().strip()
        if folder == self._repo_for:
            return
        self._repo_for, self._repo_known = folder, False
        threading.Thread(target=self._read_repo, args=(folder,), name="repo-info",
                         daemon=True).start()

    def _read_repo(self, folder: str):
        git = workplaces.find_git()
        info = workplaces.repo_info(git, folder) if git else None
        remote = workplaces.default_remote_branch(git, info) if info else ""
        head = claude_settings.worktree_base_ref(folder) == "head"
        wx.CallAfter(self._repo_read, folder, info, remote, head)

    def _repo_read(self, folder: str, info, remote: str = "", head: bool = False):
        if not self or folder != self._repo_for:
            return  # closed, or the folder has changed since
        self._repo, self._repo_known = info, True
        self._start_remote, self._base_ref_head = remote, head
        # Branches checked out somewhere are listed too, last, saying so (#587).
        self._list_branches(workplaces.branch_choices(info))
        if info and info.branch:
            here = f"The folder as it is, on {info.branch}"
        elif info:
            here = "The folder as it is"
        else:
            here = "The folder as it is (not a git repository, so no worktree)"
        self.work_in.SetString(WORK_IN_FOLDER, here)
        self._on_work_in()

    def _on_work_in(self):
        if self.work_in.GetSelection() == WORK_IN_WORKTREE and self._repo_known \
                and self._repo is None:
            self.work_in.SetSelection(WORK_IN_FOLDER)
            self._feedback("That folder isn't in a git repository, so it can't have a "
                           "worktree.")
        worktree = self.work_in.GetSelection() == WORK_IN_WORKTREE
        self.branch.Enable(worktree)
        self.branch_label.Enable(worktree)
        if worktree and self._repo is not None and self._repo_for not in self._fetches:
            self._fetch_remotes()
        self._sync_start_from()

    def _list_branches(self, choices):
        """Branch's items, changed only when they differ, so a list read
        again with nothing new leaves your place alone (#622 review). When
        they differ, the item you were on stays chosen, or the text you were
        typing keeps its caret; with the list open, it waits until it shuts."""
        if list(self.branch.GetStrings()) == list(choices):
            self._pending_branches = None
            return
        if self._branch_open:
            self._pending_branches = list(choices)
            return
        self._pending_branches = None
        typed = self.branch.GetValue()
        point = self.branch.GetInsertionPoint()
        self.branch.Set(choices)
        if typed in choices:
            self.branch.SetSelection(list(choices).index(typed))
        else:
            self.branch.ChangeValue(typed)
            self.branch.SetInsertionPoint(min(point, len(typed)))

    def _on_branch_open(self, event):
        self._branch_open = True
        event.Skip()

    def _on_branch_shut(self, event):
        self._branch_open = False
        event.Skip()
        if self._pending_branches is not None:
            wx.CallAfter(lambda: self and self._pending_branches is not None
                         and self._list_branches(self._pending_branches))

    def _fetch_remotes(self):
        """Fetch the remotes once per folder, in the background, when a new
        worktree is wanted, then list Branch again (#622): its remote
        branches are otherwise only as new as the last fetch, and a branch
        pushed since would be made new and empty rather than tracked."""
        folder, info = self._repo_for, self._repo

        def fetch():
            git = workplaces.find_git()
            if not git:
                return
            try:
                why_not = workplaces.fetch_remotes(git, info)
                fresh = workplaces.repo_info(git, folder)
                remote = workplaces.default_remote_branch(git, fresh) if fresh else ""
            except Exception:  # noqa: BLE001 - Branch keeps what it listed
                return
            wx.CallAfter(self._remotes_fetched, folder, fresh, remote, why_not)
        thread = threading.Thread(target=fetch, name="fetch-remotes", daemon=True)
        self._fetches[folder] = thread
        thread.start()

    def _remotes_fetched(self, folder: str, info, remote: str, why_not: str):
        if not self or folder != self._repo_for:
            return  # closed, or the folder has changed since
        said = [why_not] if why_not else []
        if info is not None:
            # A remote item chosen before the fetch, and pruned by it, would
            # quietly become a new branch: say so, and show the plain name.
            chosen = workplaces.branch_from_choice(self.branch.GetValue())
            was = self.branch.GetValue().strip()
            self._repo_read(folder, info, remote, self._base_ref_head)
            if was != chosen and was not in workplaces.branch_choices(info) \
                    and workplaces.in_use_reason(info, chosen) == "" \
                    and workplaces.is_new_branch(info, chosen):
                self.branch.ChangeValue(chosen)
                self.branch.SetInsertionPointEnd()
                self._sync_start_from()
                said.append(f"{chosen} is no longer on the remote, so it would be a new branch.")
        for text in said:
            self._feedback(text)

    def _on_start_from(self, _event=None):
        self._start_chosen = True
        self._sync_start_from()

    def _sync_start_from(self):
        """Start from (#561): on only for a new branch in a new worktree,
        with its choices named, and why it's off in its name when it is."""
        if self.continuing:
            return
        info = self._repo
        here = (info.branch if info and info.branch else "the folder's current commit")
        remote = self._start_remote
        if info is None:
            # Not a repository (or not read yet): the choices in general terms.
            choices = [START_REMOTE_LABEL, START_HERE_LABEL]
        else:
            choices = [f"{remote}, fetched first" if remote else "No remote to start from",
                       f"{here}, what the folder has checked out"]
        for index, text in enumerate(choices):
            if self.start_from.GetString(index) != text:
                self.start_from.SetString(index, text)
        worktree = self.work_in.GetSelection() == WORK_IN_WORKTREE
        chosen = workplaces.branch_from_choice(self.branch.GetValue())
        new = bool(worktree and info is not None and workplaces.is_new_branch(info, chosen))
        in_use = workplaces.in_use_reason(info, chosen) if worktree and info else ""
        if info is not None and (not self._start_chosen or not remote):
            # Claude Code's own worktrees start where its baseRef says, so a
            # Claude chat here starts there too unless you choose.
            prefer_here = not remote or (self._base_ref_head and self.provider() == "claude")
            self.start_from.SetSelection(START_FROM_HERE if prefer_here else START_FROM_REMOTE)
        on = new and bool(remote)
        self.start_from.Enable(on)
        self.start_label.Enable(on)
        if on:
            name = "Start from"
        elif not worktree:
            name = "Start from (for a new branch in a new worktree)"
        elif info is None:
            name = "Start from (not a git repository)"
        elif in_use:
            local = workplaces.local_branch(info, chosen)  # origin/main typed means main
            name = f"Start from (not used: {local} is {in_use}, so a new worktree can't use it)"
        elif not new:
            name = ("Start from (not used: that branch exists, so it's used as it is, or "
                    "tracked if only the remote has it)")
        else:
            name = f"Start from (no remote, so {here})"
        set_accessible_name(self.start_from, name)
        self._sync_access_keys()

    def start_point(self) -> str:
        """``workplaces.START_REMOTE`` or ``START_HERE``, as chosen."""
        return (workplaces.START_HERE if self.start_from.GetSelection() == START_FROM_HERE
                else workplaces.START_REMOTE)

    # -- choosing the folder

    def set_folder(self, folder: str):
        self.folder.SetValue(folder)
        self.refresh_repo()

    def _on_browse(self, _event):
        start = self.folder.GetValue().strip()
        with wx.DirDialog(self, "Choose the folder for this session",
                          defaultPath=start if os.path.isdir(start) else self._projects_root,
                          style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                self.set_folder(dlg.GetPath())
        self.folder.SetFocus()

    def on_github(self):
        gh = workplaces.find_gh()
        if not gh:
            wx.MessageBox(workplaces.GH_MISSING, "From GitHub", wx.OK | wx.ICON_WARNING, self)
            self.github_btn.SetFocus()
            return
        dialog = GitHubRepoDialog(self, gh, self._clone_root, self._feedback)
        try:
            chosen = dialog.folder if dialog.ShowModal() == wx.ID_OK else None
        finally:
            dialog.Destroy()
        if chosen:
            self.set_folder(str(chosen))
            self.folder.SetFocus()
        else:
            self.github_btn.SetFocus()

    # -- Start

    def _warn(self, text: str, control):
        wx.MessageBox(text, self.GetTitle(), wx.OK | wx.ICON_WARNING, self)
        control.SetFocus()

    def _on_ok(self, _event):
        if self._making:
            return
        if self.model.GetSelection() == wx.NOT_FOUND:
            if self.provider() == "codex" and self.billing() == "subscription" and not self._codex_models_loaded:
                reason = "The model list hasn't arrived yet. Wait or choose Codex's default."
            elif self.provider() == "codex" and self.billing() == "subscription" and self._codex_model_error:
                reason = "The model list couldn't be read. Refresh in About models or choose Codex's default."
            else:
                reason = "Choose a model before starting. The previous model is no longer in the list."
            self._warn(reason, self.model)
            return
        folder = self.folder.GetValue().strip()
        if not folder or not os.path.isdir(folder):
            self._warn("That folder doesn't exist. Choose an existing folder.", self.folder)
            return
        if not self.message.GetValue().strip():
            self._warn("Type the first message for this session.", self.message)
            return
        if not self._muse_profile_confirmed():
            self.mode.SetFocus()
            return
        if not self.continuing and self.work_in.GetSelection() == WORK_IN_WORKTREE:
            self.make_worktree()  # Start finishes when it's made
            return
        _end_modal(self, wx.ID_OK)

    def make_worktree(self):
        """Make the worktree Work In asks for, last, once everything else
        is filled in, in the background (a large repository takes a while
        to check out). The dialog closes when it's made, or says why not."""
        git = workplaces.find_git()
        if not git:
            self._warn("Git isn't installed, or The Chat Place can't find it, so there can't "
                       "be a worktree. Choose The folder as it is, or install Git.", self.work_in)
            return
        folder = self.folder.GetValue().strip()
        branch = workplaces.branch_from_choice(self.branch.GetValue())
        start, remote = self.start_point(), self._start_remote
        self._making = True
        self._making_loop = running_loop()  # this dialog's own: Start was pressed in it
        self.start_btn.Enable(False)
        branch_fetch = self._fetches.get(folder)
        has_remote = bool(self._repo is not None and self._repo.remotes)

        def make():
            # Branch's fetch first (#622): two fetches at once can fail on
            # git's locks, and a branch pushed since is then tracked, not new.
            # Every git call in it has a time limit, so the wait ends. Said
            # only with a remote: with none, there's nothing to get.
            if branch_fetch is not None and branch_fetch.is_alive():
                if has_remote:
                    wx.CallAfter(self._say_making,
                                 "Getting the remote branches, then making the worktree.")
                branch_fetch.join()
            # The repository is read again here, not taken from when the
            # dialog opened: a worktree removed (or made) since then changes
            # which branches are free (#587).
            focus, info = self.branch, None
            try:
                info = workplaces.repo_info(git, folder)
                if info is None:
                    focus = self.work_in
                    made, error = None, ("That folder isn't in a git repository, so it can't "
                                         "have a worktree. Choose The folder as it is, or "
                                         "another folder.")
                else:
                    if workplaces.local_branch(info, branch) not in info.busy:
                        fetching = (start == workplaces.START_REMOTE and remote
                                    and workplaces.is_new_branch(info, branch))
                        wx.CallAfter(self._say_making,
                                     f"Fetching {remote}, then making the worktree."
                                     if fetching else "Making the worktree.")
                    made, error = workplaces.create_worktree(git, info, branch, start,
                                                             start_remote=remote), ""
            except workplaces.BranchInUse as exc:
                # Checked out somewhere: where, and what to do instead (#587).
                made, error = None, str(exc)
            except workplaces.ToolError as exc:
                made, error = None, f"Couldn't make the worktree. {exc}"
            except Exception as exc:  # noqa: BLE001 - always come back to the dialog
                made, error = None, f"Couldn't make the worktree: {exc}"
            wx.CallAfter(self._worktree_made, made, error, focus, folder, info)
        threading.Thread(target=make, name="worktree", daemon=True).start()

    def _say_making(self, text: str):
        if self:
            self._feedback(text)

    def _worktree_made(self, made, error: str, focus=None, folder: str = "", info=None):
        if not self:
            return
        self._making = False
        self.start_btn.Enable(True)
        if made is None:
            if self._deferred_codex_models is not None:
                models, self._deferred_codex_models = self._deferred_codex_models, None
                self._models_received("subscription", models, False)
            if info is not None and folder == self._repo_for:
                # Branch lists what git says now, as the refusal does.
                self._repo_read(folder, info, self._start_remote, self._base_ref_head)
            self._warn(error, focus or self.branch)
            return
        self._worktree = str(made.folder)
        self.worktree_said = made.said()
        # Not under More Options or From GitHub, which stay usable meanwhile.
        _end_modal_on_top(self, wx.ID_OK, getattr(self, "_making_loop", None))

    def values(self):
        folder = self._worktree or os.path.abspath(self.folder.GetValue().strip())
        message = self.message.GetValue().strip()
        title = " ".join(self.title_text.GetValue().split())
        if not title:
            words = message.split()
            title = " ".join(words[:8]) + ("…" if len(words) > 8 else "")
        index = self.mode.GetSelection()
        mode = PERMISSION_MODES[index][0] if 0 <= index < len(PERMISSION_MODES) \
            else DEFAULT_PERMISSION_MODE
        model = self._model_id() or ""
        if self.provider() != "claude":
            mode = DEFAULT_PERMISSION_MODE  # Codex's are codex_policy; Copilot always asks; Muse's is muse_profile()
        return folder, title, mode, message, model

    def copilot_mode(self) -> str:
        """Copilot's mode to start in, agent or plan, asked for even when it's
        agent: Copilot's own default needn't be (#424). "" for another provider."""
        if self.provider() != "copilot":
            return ""
        index = max(self.mode.GetSelection(), 0)
        return self._copilot_modes[min(index, len(self._copilot_modes) - 1)][0]

    def muse_profile(self) -> str:
        """The Muse Code permission profile to start on, such as ":ask-me";
        "" for another provider."""
        return self._muse_profile_shown() if self.provider() == "muse" else ""

    def _muse_profile_shown(self) -> str:
        """The profile Permission mode shows while it lists Muse Code's."""
        index = self.mode.GetSelection()
        profiles = self._muse_profiles
        return profiles[index][0] if 0 <= index < len(profiles) else ":ask-me"

    def _muse_profile_confirmed(self) -> bool:
        """Start on a profile you don't review yourself only after Yes in
        the same warning Change Permission Mode gives, No the default."""
        from ..ui_text import MUSE_MODE_WARNINGS
        warning = MUSE_MODE_WARNINGS.get(self.muse_profile())
        if not warning:
            return True
        return ask_yes_no(warning.format(title="the new chat"), self.GetTitle(), self, warning=True)

    def _muse_entries(self):
        """Muse Code's Model items: its own default first (a copy's: the
        original's), then the models it listed."""
        first = MUSE_SAME_AS_ORIGINAL if self.continuing else MUSE_DEFAULT_MODEL
        return [("", first)] + [(m[0], m[1]) for m in self._muse_models]

    def _muse_effort_entries(self, model):
        """Effort's items for Muse Code ``model``: that model's tiers, after
        its default. For Muse Code's own model, which isn't known until the
        chat starts, only the tiers every listed model has, so whichever it
        is takes the one chosen."""
        from ..providers.muse import EFFORT_LABELS
        found = next((m for m in self._muse_models if m[0] == model), None) if model else None
        if found is not None:
            tiers, default = found[2], found[3]
        else:
            tiers = tuple(t for t in EFFORT_LABELS
                          if self._muse_models and all(t in m[2] for m in self._muse_models))
            default = ""
        first = f"The model's default ({EFFORT_LABELS[default]})" if default else "The model's default"
        if self.continuing:
            # A copy keeps the original's effort; with another model that
            # doesn't offer it, that model's default, and you hear so (#701).
            first = MUSE_SAME_AS_ORIGINAL
        return [("", first)] + [(t, EFFORT_LABELS[t]) for t in tiers]

    def _show_muse_profiles(self, profile):
        """Permission mode: Muse Code's profiles, ``profile`` chosen (Ask me
        when it isn't offered)."""
        values = [p for p, _label in self._muse_profiles]
        _refill(self.mode, [label for _p, label in self._muse_profiles])
        index = (values.index(profile) if profile in values
                 else values.index(":ask-me") if ":ask-me" in values else 0)
        if self.mode.GetSelection() != index:
            self.mode.SetSelection(index)
        self.mode.Enable()

    def _show_muse_controls(self, model, effort):
        """Model and Effort for Muse Code, kept by value, all on so Tab stops
        on each (a turned-off one is skipped)."""
        self._set_model_entries(self._muse_entries(), model)
        self.model.Enable()
        self._set_effort_entries(self._muse_effort_entries(self._model_id() or ""), effort)

    def _set_muse_choices(self, choices, error):
        """Muse Code's models and profiles, read in the background. May come
        after Cancel, so it touches nothing then."""
        if not self or self.IsBeingDeleted():
            return
        if not error and isinstance(choices, dict):
            self._muse_models = tuple(choices.get("models") or ())
            self._muse_profiles = tuple(choices.get("profiles") or ()) or self._muse_profiles
            self._muse_status = (f"Muse Code's list, read at {_clock()}. It lists the models your "
                                 "Meta account can use now.")
        else:
            self._muse_status = ("Muse Code's list couldn't be read, so only its default "
                                 "model is here.")
        active = self.provider() == "muse"
        if active:
            self._show_muse_profiles(self.muse_profile())
        self._after_list_read(active, not error)
        if active and self.IsShown() and self._model_details_dialog is None:
            self._feedback("Muse Code model choices are available." if self._muse_models else
                           "Muse Code's models couldn't be listed. Its default model is used.")

    def codex_policy(self):
        from .permission_hosts import CODEX_REVIEW_MODES
        sandbox, approval, reviewer = CODEX_REVIEW_MODES[max(0, self.mode.GetSelection())][0]
        options = {'sandbox': sandbox, 'approval_policy': approval}
        if reviewer != 'user':
            options['approvals_reviewer'] = reviewer
        return options

    def provider(self):
        return (self._providers[self.provider_choice.GetSelection()]
                if self.provider_choice is not None else self._provider)

    def billing(self) -> str:
        """How the new chat is charged (#658): "api" only for a Claude chat
        with API credits chosen; otherwise the subscription."""
        if not self._charge_available():
            return "subscription"
        index = self.charge.GetSelection()
        return CHARGE_CHOICES[index][0] if 0 <= index < len(CHARGE_CHOICES) else "subscription"

    def _sync_charge(self):
        """Charge to is there only for Claude, once a key exists (#658).
        Disabled too when hidden, as the other fields are."""
        shown = self._charge_available()
        selected = self.charge.GetSelection()
        labels = ['ChatGPT subscription' if self.provider() in ('codex', 'codex-api') else 'Claude subscription', 'API credits']
        if list(self.charge.GetStrings()) != labels:
            self.charge.Set(labels)
            self.charge.SetSelection(max(0, selected))
        if self.charge.IsShown() != shown or self.charge_label.IsShown() != shown:
            for control in (self.charge_label, self.charge):
                control.Show(shown)
                control.Enable(shown)
            self.Layout()

    def _charge_available(self):
        return (self._api_key if self.provider() == 'claude' else
                self._openai_key if self.provider() in ('codex', 'codex-api') else False)

    def _codex_route_models(self):
        if self.billing() == 'api':
            from ..openai_prices import model_choices
            if self._load_api_models is not None and not self._api_models_requested:
                self._api_models_requested = True
                wx.CallAfter(self._request_model_catalog, "api")
            return model_choices(self._api_models)
        return self._codex_models

    def _set_api_models(self, models, error):
        self._models_received("api", models, error)

    def _claude_note(self) -> str:
        note = (CONTINUE_NOTE + "\n\n" + permission_note()) if self.continuing \
            else permission_note()
        if self.billing() == "api":
            note = API_CREDITS_NOTE + "\n\n" + note
        elif fable_in_plan(self._claude_plan):
            note = FABLE_PLAN_NOTE + "\n\n" + note
        return note

    def _claude_models(self) -> list:
        """The Claude models offered: Fable on API credits (#658), and on a
        subscription whose plan includes it (#722)."""
        return models_for(self.billing(), self._claude_plan)

    def _on_charge(self):
        """API credits offer Fable; the subscription does on a plan with it
        (#658, #722). The model chosen stays chosen if it's on both lists."""
        old, effort = self._model_id(), self._effort_value()
        # Rebuilt from the same choices, kept by value: a model on both
        # routes' lists stays chosen.
        self._on_provider()
        if old == self._model_id():
            self._say_effort_change(effort)
        if (self._model_id() is None and self._model_entries
                and not (self._separate_codex_models and self.provider() == "codex"
                         and self.billing() == "subscription")):
            # Not on this route's list (Fable leaving with API credits, a
            # subscription-only Codex model): the first choice instead.
            self.model.SetSelection(0)
            self._on_model()
        if old is not None and self._model_id() not in (None, old):
            # Codex's default isn't on the API list either: said, as any change.
            self._feedback('Model changed to ' + self.model.GetStringSelection() + '.')
        if self.provider() == "claude" and self.billing() not in self._claude_requests:
            self._request_claude_models(self.billing())

    def _on_provider(self, _event=None):
        wx.CallAfter(self._refresh_rules)
        provider = self.provider()
        from ..chat_options import ChatOptions
        saved = self._options_by_provider = getattr(self, '_options_by_provider', {})
        previous = self._control_provider
        if previous != provider:
            self.charge.SetSelection(0)
        if previous in ('claude', 'codex'):
            saved[previous] = (self._chat_options, list(self._chat_folders))
        if previous != provider:
            self._chat_options, self._chat_folders = saved.get(provider, (ChatOptions(), []))
            self._update_chat_options_summary()
        if self._control_provider == "muse":
            self._muse_profile_choice = self._muse_profile_shown()
        # Kept by value: a list read again meanwhile may have moved them.
        def choices_key(name, billing):
            if name not in ("codex", "codex-api"):
                return name
            return "codex-api" if self._separate_codex_models and billing == "api" else "codex"

        kept = choices_key(previous, self._shown_billing)
        model = self._model_id()
        kept_effort = self._effort_value()
        if model is None:
            # A model that's gone stays the one asked for, so coming back
            # still asks for a replacement rather than quietly taking another.
            model = (self._saved_choices.get(kept) or (None,))[0]
            # Keep the effort too, in case a later refresh restores it.
            if kept == "codex" and model:
                kept_effort = self._saved_choices[kept][1]
        mode = max(self.mode.GetSelection(), 0)
        self._saved_choices[kept] = (model, kept_effort, mode)
        if kept in ("codex", "codex-api"):
            # File access belongs to the chat even when each billing route
            # has a different model. Keep it when visiting another provider.
            other = "codex-api" if kept == "codex" else "codex"
            self._saved_choices[other] = (*self._saved_choices[other][:2], mode)
        self._shown_billing = self.billing()
        current = choices_key(provider, self._shown_billing)
        model, effort, mode_index = self._saved_choices[current] or ("", "", None)
        if provider == "copilot":
            # The models Copilot last offered; effort is Copilot's own. Shown,
            # not hidden, so the dialog keeps its shape and says so.
            self._set_effort_entries([("", "Copilot's own setting")], "", enabled=False)
            found = self._set_model_entries(
                [("", "Copilot's configured model")] + list(self._copilot_models), model)
            self.model.Enable(bool(self._copilot_models) or not found)
            # Agent or plan mode; both ask before acting (copilot_runtime).
            self.mode.Set([label for _value, label in self._copilot_modes])
            self.mode.SetSelection(min(mode_index, len(self._copilot_modes) - 1))
            self.mode.Enable(len(self._copilot_modes) > 1)
            self.note.SetValue(COPILOT_NOTE)
            if self.continuing:
                note = COPILOT_CONTINUE_NOTE
                if self._source_state in (WORKING, NEEDS_YOU, STATUS_UNAVAILABLE):
                    note = "This chat may still be working in Copilot CLI. " + note
                self.note.SetValue(note + "\n\n" + COPILOT_NOTE)
        elif provider == "muse":
            # Muse's own models, efforts and profiles, read once when Muse
            # is first chosen; its own model and Ask me until they arrive.
            self._show_muse_controls(model, effort)
            self._show_muse_profiles(self._muse_profile_choice)
            if not self._muse_requested and self._load_muse_choices is not None:
                self._muse_requested = True
                wx.CallAfter(self._load_muse_choices, self._set_muse_choices)
            self.note.SetValue(muse_note())
            if self.continuing:
                note = MUSE_CONTINUE_NOTE
                if self._source_state in (WORKING, NEEDS_YOU, STATUS_UNAVAILABLE):
                    note = "This chat may still be working in Muse Code. " + note
                self.note.SetValue(note + "\n\n" + muse_note())
        elif provider in ('codex', 'codex-api'):
            # "Codex's default", as Change Effort and Properties say it (#596).
            paid = self.billing() == 'api'
            found = self._set_model_entries(self._codex_entries(), model)
            self.model.Enable(bool(self._codex_route_models()) or not found)
            entries = self._codex_effort_entries(self._model_id())
            self._set_effort_entries(entries, effort, enabled=len(entries) > 1)
            from .permission_hosts import CODEX_REVIEW_MODES, CODEX_REVIEW_NOTE
            modes = CODEX_REVIEW_MODES[:2] if paid else CODEX_REVIEW_MODES
            self.mode.Set([label for value, label in modes])
            if paid:
                previous = CODEX_REVIEW_MODES[min(mode_index, len(CODEX_REVIEW_MODES)-1)][0]
                selected = next((i for i, (value, label) in enumerate(modes) if value[:2] == previous[:2]), 0)
            else:
                selected = min(mode_index, len(modes)-1)
            self.mode.SetSelection(selected)
            self.mode.Enable()
            self.note.SetValue("Codex uses your ChatGPT sign-in. Choose a model and effort level, "
                "or leave them on Codex's default. "
                "Choose read-only or allow edits in this folder, with human or automatic approval review. "
                "Human requests appear in Answer. Permissions are verified before sending. " + CODEX_REVIEW_NOTE + ' ' + self._saved_rules_note() +
                (" Model choices could not be loaded; configured defaults remain available." if self._codex_model_error else
                 " Model choices load in the background." if not self._codex_models_loaded else ""))
            if self.continuing:
                note = "The copy starts from the last saved point with the permissions selected here. Your saved always-allow commands still apply."
                if self._source_state in (WORKING, NEEDS_YOU, STATUS_UNAVAILABLE):
                    note = "This chat may still be working in Codex. " + note
                self.note.SetValue(note + "\n\n" + self.note.GetValue())
            if paid:
                self.note.SetValue('API credits charge your OpenAI key, with estimated costs from a dated price table. '
                    'Limits are separate from Claude and can be passed by one request. '
                    'Models without a dated price say price unknown and require confirmation; dollar limits cannot stop those messages. '
                    'Their per-message allowance stays held. Long-context prices use conservative surcharge rates. '
                    'Human approval review is available. Hosted search, connected services, '
                    'subagents, background goals and native compaction are unavailable. Billing is fixed for this chat.')
                if self.continuing:
                    self.note.SetValue('The first message sends a text copy of the earlier conversation.\n\n' + self.note.GetValue())
        else:
            self._set_model_entries(self._claude_entries(), model)
            if self._model_id() is None:
                self.model.SetSelection(0)  # never nothing: the default is always there
            self.model.Enable()
            entries = self._claude_effort_entries(self._model_id())
            self._set_effort_entries(entries, effort, enabled=len(entries) > 1)
            self.mode.Set([label for value, label in PERMISSION_MODES])
            self.mode.SetSelection(
                [v for v, _l in PERMISSION_MODES].index(DEFAULT_PERMISSION_MODE)
                if mode_index is None else min(mode_index, len(PERMISSION_MODES) - 1))
            self.mode.Enable()
            self.note.SetValue(self._claude_note())
        self._control_provider = provider
        self._sync_charge()
        self._sync_access_keys()
        if not self.continuing:
            self._sync_start_from()  # Claude's own worktree.baseRef can change its default
        claude = provider in ("claude", "codex")
        if self.chat_options_btn.IsShown() != claude:
            # Disabled too: hidden, Alt+H still opened Claude's Chat Options
            # for another provider's chat, and left the focus on the button.
            self.chat_options_btn.Enable(claude)
            self.chat_options_btn.Show(claude)
            self.chat_options_summary.Show(claude)
            self._chat_options_spacer.Show(claude)
            self.Layout()
        self._fit_note()

    def _update_chat_options_summary(self):
        """What Chat Options holds, beside its button, for anyone looking."""
        parts = []
        if bool(self._chat_options):
            parts.append(self._chat_options.summary())
        if self._chat_folders:
            count = len(self._chat_folders)
            parts.append(f"{count} more folder" + ("s" if count != 1 else ""))
        self.chat_options_summary.SetLabel("; ".join(parts) if parts else "None chosen")

    def on_chat_options(self):
        """Chat Options (#468): agent, instructions, output style and more
        folders for the new Claude chat."""
        folder = self.folder.GetValue().strip()
        dialog = ChatOptionsDialog(self, self.title_text.GetValue().strip(), folder,
                                   options=self._chat_options, folders=self._chat_folders,
                                   load_choices=self._load_chat_choices,
                                   feedback=self._feedback, model=self.values()[4], provider=self.provider(),
                                   billing=self.billing())  # #658
        try:
            if dialog.ShowModal() == wx.ID_OK:
                self._chat_options = dialog.options()
                self._chat_folders = dialog.chosen_folders()
                self._update_chat_options_summary()
                self.Layout()
                said = self.chat_options_summary.GetLabel()
                self._feedback("Chat options: " + (said if said != "None chosen" else "none")
                               + ".")
        finally:
            dialog.Destroy()
        self.chat_options_btn.SetFocus()

    def chat_options(self):
        """(ChatOptions, more folders) for a Claude chat; nothing otherwise."""
        from ..chat_options import ChatOptions
        if self.provider() not in ("claude", "codex"):
            return ChatOptions(), []
        options = self._chat_options
        if self.provider() in ('codex', 'codex-api'):
            options = ChatOptions(instructions=options.instructions)
        return options, list(self._chat_folders)

    def effort(self) -> str:
        """The ``--effort`` chosen, "" for Claude Code's own setting (#189)."""
        if self.provider() == "copilot":
            return ""
        return self._effort_value()

    # -- Model and Effort, by value (#843)

    def _set_model_entries(self, entries, selected):
        """Fill Model with ``entries`` ((value, label), …) and choose
        ``selected`` in it. A value no longer offered leaves nothing chosen,
        so Start asks for a replacement rather than starting on another
        model; "" (the provider's default) falls back to the first entry."""
        self._model_entries = list(entries)
        _refill(self.model, [label for _value, label in self._model_entries])
        values = [value for value, _label in self._model_entries]
        if selected in values:
            index = values.index(selected)
        elif not selected and values:
            index = 0
        else:
            index = wx.NOT_FOUND
        if self.model.GetSelection() != index:
            self.model.SetSelection(index)
        return index != wx.NOT_FOUND

    def _set_effort_entries(self, entries, selected, enabled=True):
        """Fill Effort, keeping ``selected`` if it's still offered."""
        self._effort_entries = list(entries)
        _refill(self.effort_choice, [label for _value, label in self._effort_entries])
        values = [value for value, _label in self._effort_entries]
        index = values.index(selected) if selected in values else 0
        if self.effort_choice.GetSelection() != index:
            self.effort_choice.SetSelection(index)
        if self.effort_choice.IsThisEnabled() != enabled:
            self.effort_choice.Enable(enabled)

    def _refresh_model_controls(self):
        """Model and Effort again from the lists as they are now, keeping the
        choices by value, and nothing else: a list that arrives while you're
        in the form leaves its other fields, and the note, as they are."""
        provider, model, effort = self.provider(), self._model_id(), self._effort_value()
        if model is None:
            model = (self._saved_choices.get(provider) or (None,))[0]
        if provider == "claude":
            self._set_model_entries(self._claude_entries(), model)
            if self._model_id() is None:
                self.model.SetSelection(0)
            entries = self._claude_effort_entries(self._model_id())
            self._set_effort_entries(entries, effort, enabled=len(entries) > 1)
        elif provider == "copilot":
            found = self._set_model_entries(
                [("", "Copilot's configured model")] + list(self._copilot_models), model)
            self.model.Enable(bool(self._copilot_models) or not found)
        elif provider == "muse":
            self._show_muse_controls(model, effort)
        self._sync_access_keys()

    def _say_effort_change(self, before):
        """Said when Effort had to leave the level chosen (#843): the model
        chosen doesn't take it, or another route's list arrived."""
        after = self._effort_value()
        if before and after != before:
            old = (codex_effort_label(before) if self.provider() in ('codex', 'codex-api')
                   else EFFORT_LABELS.get(before, before))
            self._feedback(f"Effort changed to {self.effort_choice.GetStringSelection()}: "
                           f"{self.model.GetStringSelection()} doesn't offer {old}.")

    def _model_id(self):
        """The chosen model's value ("" for the provider's default), or None
        when nothing is chosen."""
        index = self.model.GetSelection()
        return self._model_entries[index][0] if 0 <= index < len(self._model_entries) else None

    def _effort_value(self) -> str:
        index = self.effort_choice.GetSelection()
        return self._effort_entries[index][0] if 0 <= index < len(self._effort_entries) else ""

    def _claude_catalog(self, billing=None):
        return self._claude_catalogs.get(billing or self.billing(), ())

    def _claude_entries(self):
        """Claude's Model items: the family aliases this billing and plan
        offer (#658, #722), each with the version Claude Code says it is
        now, and a pinned version chosen in About models (#843)."""
        by_value = {m.value: m for m in self._claude_catalog()}
        entries = []
        for value, label in self._claude_models():
            found = by_value.get(value)
            version = model_spoken(found.resolved) if found is not None and found.resolved else ""
            if version and value:
                label = f"{label} (currently {version})"
            elif version:
                label = f"Default (your Claude Code setting, currently {version})"
            entries.append((value, label))
        pinned = self._claude_pinned
        if pinned and pinned not in dict(entries) and \
                model_offered(pinned, self.billing(), self._claude_plan):
            entries.append((pinned, model_spoken(pinned)))
        return entries

    def _claude_effort_entries(self, model):
        """Effort's items for Claude ``model``: the levels Claude Code says it
        takes, or every level when it hasn't said (#843)."""
        found = next((m for m in self._claude_catalog() if m.value == model), None)
        if found is None:
            return list(EFFORTS)
        if not found.efforts:
            return [("", "Not offered for this model")]
        return [EFFORTS[0]] + [(value, EFFORT_LABELS[value]) for value in found.efforts]

    def _codex_entries(self):
        paid = self.billing() == 'api'
        return ([] if paid else [("", CODEX_DEFAULT)]) + \
            [(choice.model, choice.label) for choice in self._codex_route_models()]

    def _codex_effort_entries(self, model):
        found = next((m for m in self._codex_route_models() if m.model == model), None)
        efforts = found.efforts if found is not None else ()
        return [("", CODEX_DEFAULT)] + [(value, codex_effort_label(value)) for value in efforts]

    def _on_model(self, _event=None):
        """A model chosen: Effort offers what that model takes, keeping the
        level chosen if it's still there."""
        provider, model, effort = self.provider(), self._model_id(), self._effort_value()
        if provider in ('codex', 'codex-api'):
            entries = self._codex_effort_entries(model)
            self._set_effort_entries(entries, effort, enabled=len(entries) > 1)
        elif provider == "claude":
            entries = self._claude_effort_entries(model or "")
            self._set_effort_entries(entries, effort, enabled=len(entries) > 1)
        elif provider == "muse":
            # The chosen model's efforts, keeping yours if it has it (#701).
            self._set_effort_entries(self._muse_effort_entries(model or ""), effort)
        self._say_effort_change(effort)
        self._sync_access_keys()

    def _saved_rules_note(self):
        from ..ui_text import codex_saved_rules_text
        return self._rules_error or codex_saved_rules_text(self._rule_count)

    def _refresh_rules(self):
        if not self or self.IsBeingDeleted():
            return
        if self._load_rules is None or self.provider() not in ('codex', 'codex-api'):
            return
        if self.billing() == 'api':
            return  # never read the ChatGPT home's rules for an API chat
        folder = self.folder.GetValue().strip()
        if folder == self._rules_for:
            return
        self._rules_for, self._rule_count, self._rules_error = folder, None, ''
        self._on_provider()  # Stop displaying the previous folder's count immediately.
        def done(count, error):
            if not self or self.IsBeingDeleted() or folder != self._rules_for:
                return
            self._rule_count = None if error else count
            self._rules_error = (count or 'Saved command rules could not be checked.') if error else ''
            self._on_provider()
        self._load_rules(folder, done)

    def _set_codex_models(self, models, error):
        self._models_received("subscription", models, error)

    # -- About models (#843)

    def _model_info_choices(self):
        """What About models lists for the chosen provider and billing: the
        Model items, and for Claude the pinned versions Claude Code lists
        that this billing and plan may use (#722)."""
        from ..model_details import describe_models
        from ..providers.codex_models import CodexModel
        provider, billing = self.provider(), self.billing()
        if provider in ("codex", "codex-api"):
            choices = tuple(self._codex_route_models())
            if billing != "api":
                choices = (CodexModel("", CODEX_DEFAULT, (), "", False),) + choices
            return describe_models(provider, billing, choices)
        if provider == "copilot":
            return describe_models(provider, billing,
                                   (("", "Copilot's configured model"),) + self._copilot_models)
        if provider == "muse":
            first = self._muse_entries()[0]
            return describe_models(provider, billing,
                                   ((first[0], first[1], (), ""),) + self._muse_models)
        catalog = self._claude_catalog()
        # The family names, then the pinned versions in Claude Code's order:
        # one chosen with Use selected model keeps its place, so the list
        # reads the same each time it opens (bld01's acceptance test).
        model_entries = self._claude_entries()
        entries = [(value, label) for value, label in model_entries if not is_pinned_model(value)]
        offered = dict(entries)
        pinned = [m.value for m in catalog if m.value and m.value not in offered
                  and model_offered(m.value, billing, self._claude_plan)]
        if self._claude_pinned and self._claude_pinned in dict(model_entries) \
                and self._claude_pinned not in pinned:
            pinned.append(self._claude_pinned)
        entries += [(value, model_spoken(value)) for value in pinned]
        return describe_models("claude", billing, entries, catalog=catalog)

    def _model_info_status(self):
        provider, billing = self.provider(), self.billing()
        if provider == "claude":
            return self._claude_status.get(billing) or (
                "Asking Claude Code for its models. The built-in choices are here meanwhile."
                if self._load_claude_models is not None and billing in self._claude_requests
                else "The built-in choices. Claude Code's own list isn't available here.")
        if provider == "copilot":
            if not self._copilot_models:
                return ("No Copilot model list is saved yet, so only Copilot's configured model "
                        "is offered. Copilot lists its models when a chat starts: start a "
                        "Copilot chat, then Refresh here.")
            return ("The models Copilot offered its latest chat here. Refresh reads that list "
                    "again; it doesn't start a chat.")
        if provider == "muse":
            return self._muse_status or (
                "Asking Muse Code for its models. Its default model is here meanwhile."
                if self._load_muse_choices is not None
                else "Muse Code's own list isn't available here.")
        loader = self._load_api_models if billing == "api" else self._load_models
        return self._model_fetch_status.get(billing,
            "Asking Codex for its models. Codex's default is here meanwhile." if loader
            else "Codex's own list isn't available here.")

    def _models_received(self, billing, models, error):
        """A Codex list arrived. A failed read keeps the list there was; the
        choices are kept by value, so a reordered list keeps them."""
        if not self or self.IsBeingDeleted():
            return
        if not error and billing == "subscription" and (self._making or self._worktree):
            # Start already accepted this choice. Keep the displayed catalog
            # stable through any redraw while git works. Only apply a late
            # replacement if creating the worktree returns us to the form.
            self._deferred_codex_models = tuple(models)
            return
        if not error:
            if billing == "api":
                self._api_models = tuple(models)
            else:
                self._codex_models = tuple(models)
            self._model_fetch_status[billing] = (
                f"Codex's list, read at {_clock()}. Codex may send a list it saved earlier. "
                "A model missing here may need a newer Codex, or isn't offered to this account.")
        else:
            self._model_fetch_status[billing] = (
                "Codex's list couldn't be read, so the list from before is still here.")
        if billing == "subscription":
            self._codex_models_loaded = True
            self._codex_model_error = bool(error)
        # Rebuilt after a failure too, for the note's word on it.
        self._after_list_read(self.provider() in ("codex", "codex-api")
                              and self.billing() == billing, True)
        if (self.provider() in ("codex", "codex-api") and self.billing() == billing
                and self.IsShown() and self._model_details_dialog is None
                and (error or self._model_id() is not None)):
            self._feedback("Codex model choices are available." if not error
                           else "Codex's model list couldn't be read. Previous choices remain available.")

    def _after_list_read(self, active, changed):
        """Show a list just read, if it's for what the form shows now, and
        keep About models in step with it."""
        if not active:
            return
        before, effort = self._model_id(), self._effort_value()
        if (before is None and self.provider() == "codex" and self.billing() == "subscription"
                and not self._codex_model_error):
            before, effort, _mode = self._saved_choices["codex"]
        if changed:
            if self.provider() in ("codex", "codex-api"):
                self._on_provider()  # its note says whether the list loaded
            else:
                self._refresh_model_controls()
            if before and self._model_id() is None:
                self._feedback("The chosen model is no longer offered. "
                               "Choose another before starting.")
            else:
                self._say_effort_change(effort)
        dialog = self._model_details_dialog
        if dialog:
            dialog.update_models(self._model_info_choices(), dialog.browsing(),
                                 self._model_info_status())

    def _request_model_catalog(self, billing, done=None):
        loader = self._load_api_models if billing == "api" else self._load_models
        if loader is None:
            if done:
                done(self._model_info_choices(), self._model_info_status())
            return
        generation = self._model_requests.get(billing, 0) + 1
        self._model_requests[billing] = generation

        def received(models, error):
            if not self or self.IsBeingDeleted() or self._model_requests.get(billing) != generation:
                return
            self._models_received(billing, models, error)
            if done:
                done(self._model_info_choices(), self._model_info_status())
        loader(received)

    def _request_claude_models(self, billing, done=None, use_kept=True):
        """Ask Claude Code which models a chat charged ``billing`` has (#843):
        no turn, nothing sent. ``done`` (About models' Refresh) hears only
        the fresh answer, not a kept one."""
        generation = self._claude_requests.get(billing, 0) + 1
        self._claude_requests[billing] = generation
        if self._load_claude_models is None:
            if done:
                done(self._model_info_choices(), self._model_info_status())
            return

        def received(models, read_at, error):
            if not self or self.IsBeingDeleted() or self._claude_requests.get(billing) != generation:
                return
            if models:
                self._claude_catalogs[billing] = tuple(models)
                stamp = _clock(read_at) if read_at else _clock()
                self._claude_status[billing] = (
                    f"Claude Code's own list, read at {stamp}. The versions and effort levels "
                    "are what Claude Code reported.")
            if error:
                self._claude_status[billing] = (
                    "Claude Code's list couldn't be read just now. " +
                    ("The list from before is still here." if models else
                     "The built-in choices are here instead."))
            self._after_list_read(self.provider() == "claude" and self.billing() == billing,
                                  bool(models))
            if done and (error or not use_kept):
                done(self._model_info_choices(), self._model_info_status())
        folder = self.folder.GetValue().strip()
        self._load_claude_models(billing, folder, received, use_kept)

    def _refresh_model_info(self, done):
        provider, billing = self.provider(), self.billing()
        if provider in ("codex", "codex-api"):
            self._request_model_catalog(billing, done)
        elif provider == "claude":
            self._request_claude_models(billing, done, use_kept=False)
        elif provider == "muse" and self._load_muse_choices is not None:
            def received(choices, error):
                if not self or self.IsBeingDeleted():
                    return
                self._set_muse_choices(choices, error)
                if self.provider() == "muse":
                    done(self._model_info_choices(), self._model_info_status())
            self._load_muse_choices(received)
        elif provider == "copilot" and self._load_copilot_models is not None:
            self._copilot_model_request += 1
            generation = self._copilot_model_request

            def received(models, error):
                if not self or self.IsBeingDeleted() or generation != self._copilot_model_request:
                    return
                if not error:
                    self._copilot_models = tuple(models)
                self._after_list_read(self.provider() == "copilot", not error)
                if self.provider() == "copilot":
                    done(self._model_info_choices(),
                         ("Copilot's saved list couldn't be read. " if error else "")
                         + self._model_info_status())
            self._load_copilot_models(received)
        else:
            done(self._model_info_choices(), self._model_info_status())

    def on_about_models(self):
        """About models (#843): every model the chosen provider offers, with
        what it's for and what it takes; Use selected model chooses it."""
        name = "Muse Code" if self.provider() == "muse" else self.provider().capitalize()
        dialog = ModelDetailsDialog(self, name, self._model_info_choices(),
                                    self._model_id(), self._model_info_status(),
                                    self._refresh_model_info, self._feedback)
        self._model_details_dialog = dialog
        try:
            if dialog.ShowModal() == wx.ID_OK and dialog.chosen is not None:
                self._choose_model(dialog.chosen)
        finally:
            self._model_details_dialog = None
            dialog.Destroy()
        self.about_models_btn.SetFocus()

    def _choose_model(self, model):
        """Put ``model``, chosen in About models, in Model: a pinned Claude
        version is added to Model's list for it."""
        if self.provider() == "claude" and model not in dict(self._model_entries):
            self._claude_pinned = model
            self._on_provider()
        values = [value for value, _label in self._model_entries]
        if model not in values:
            return
        changed = model != self._model_id()
        self.model.SetSelection(values.index(model))
        if changed:
            self._on_model()
        self._feedback("Model selected: " + self._model_entries[values.index(model)][1] + ".")


class GitHubRepoDialog(wx.Dialog):
    """New Session, From GitHub (#154): your repositories from ``gh repo
    list``. Type to filter, or type owner/name (or a GitHub address) for any
    repository. Use takes its folder under the GitHub folder, cloning it
    there first if it isn't there yet. ``folder`` is the result."""

    def __init__(self, parent, gh: str, root: str, feedback=None):
        super().__init__(parent, title="From GitHub", size=dialog_size(parent, 720, 520),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._gh, self._root = gh, root
        self._feedback = feedback or (lambda text: None)
        self._all = []
        self._shown = []
        self._loaded = False
        self._error = ""  # why the list couldn't be had
        self._clone = None
        self.folder = None
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="&Search your repositories:"), 0,
                  wx.LEFT | wx.TOP, 8)
        self.search = wx.TextCtrl(self, style=wx.TE_PROCESS_ENTER)
        # Only its name: what else can be typed, and where a clone goes, are
        # the dialog's text, below the list.
        set_accessible_name(self.search, "Search your repositories")
        sizer.Add(self.search, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        self.list_label = wx.StaticText(self, label="&Repositories:")
        sizer.Add(self.list_label, 0, wx.LEFT | wx.TOP, 8)
        self.list = wx.ListBox(self, style=wx.LB_SINGLE)
        set_accessible_name(self.list, "Repositories")
        sizer.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        sizer.Add(WrappingText(self, "For any other repository, type owner/name in the search box."),
                  0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.status = wx.StaticText(self, label=f"Cloned into {root}, if it isn't there yet.")
        sizer.Add(self.status, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.use_btn = wx.Button(self, wx.ID_OK, "&Use")
        self.use_btn.SetDefault()
        row.Add(self.use_btn, 0, wx.RIGHT, 6)
        self.cancel_btn = wx.Button(self, wx.ID_CANCEL)
        row.Add(self.cancel_btn, 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.search.Bind(wx.EVT_TEXT, lambda e: self._filter())
        self.search.Bind(wx.EVT_TEXT_ENTER, lambda e: self.choose())
        self.search.Bind(wx.EVT_KEY_DOWN, self._on_search_key)
        self.list.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.choose())
        self.use_btn.Bind(wx.EVT_BUTTON, lambda e: self.choose())
        self.Bind(wx.EVT_BUTTON, self._on_cancel, id=wx.ID_CANCEL)
        self.Bind(wx.EVT_CLOSE, lambda e: self._on_cancel(None))
        self._filter()
        threading.Thread(target=self._load, name="gh-repos", daemon=True).start()
        wx.CallAfter(lambda: self and self.search.SetFocus())

    def _load(self):
        try:
            repos, error = workplaces.list_github_repos(self._gh), ""
        except workplaces.ToolError as exc:
            repos, error = [], str(exc)
        wx.CallAfter(self.loaded, repos, error)

    def loaded(self, repos, error: str = ""):
        if not self:
            return
        self._all, self._loaded, self._error = list(repos), True, error
        if error:
            self.status.SetLabel(f"Couldn't list your repositories: {error} You can still "
                                 "type owner/name.")
            self._feedback("Couldn't list your repositories. You can still type owner/name.")
        else:
            count = len(self._all)
            self._feedback(f"{count} repositor{'y' if count == 1 else 'ies'}.")
        self._filter()

    def _filter(self):
        typed = workplaces.parse_repo(self.search.GetValue())
        if typed:
            # owner/name means that repository, not one that mentions it.
            self._shown = [r for r in self._all if r.name.lower() == typed.lower()]
        else:
            words = self.search.GetValue().lower().split()
            self._shown = [r for r in self._all
                           if all(w in (r.name + " " + r.description).lower() for w in words)]
        if self._shown:
            self.list.Set([r.row() for r in self._shown])
        elif not self._loaded:
            self.list.Set(["Loading your repositories…"])
        elif workplaces.parse_repo(self.search.GetValue()):
            self.list.Set([f"Not one of yours: {key_name('Enter')} uses {workplaces.parse_repo(self.search.GetValue())}."])
        elif self._error:
            # In the list, where Tab and the arrows reach it: the status
            # line below isn't in the tab order.
            self.list.Set([f"Couldn't list your repositories. {self._error}"])
        else:
            self.list.Set(["Nothing matches."])
        self.list.SetSelection(0)
        count = len(self._shown)
        self.list_label.SetLabel(f"&Repositories ({count} of {len(self._all)}):")
        set_accessible_name(self.list, f"Repositories, {count} of {len(self._all)}")

    def _on_search_key(self, event):
        if event.GetKeyCode() in (wx.WXK_DOWN, wx.WXK_UP) and self._shown:
            self.list.SetFocus()
            self.list.SetSelection(0)
            return
        event.Skip()

    def chosen_repo(self):
        """owner/name: the selected repository, or else what was typed."""
        index = self.list.GetSelection()
        if self._shown and 0 <= index < len(self._shown):
            return self._shown[index].name
        return workplaces.parse_repo(self.search.GetValue())

    def choose(self):
        if self._clone is not None:
            return  # one clone at a time
        repo = self.chosen_repo()
        if not repo:
            self._feedback("Type owner/name, or choose one of your repositories.")
            self.search.SetFocus()
            return
        target = workplaces.clone_target(Path(self._root), repo)
        if target.exists():
            git = workplaces.find_git()
            if target.is_dir() and git and workplaces.is_clone_of(git, target, repo):
                self._feedback(f"{repo} is already in {target}.")
                self.folder = target
                _end_modal(self, wx.ID_OK)
                return
            wx.MessageBox(f"{target} already exists and isn't a clone of {repo}, so it "
                          "wasn't changed. Browse to it, or clone it yourself somewhere "
                          "else.", self.GetTitle(), wx.OK | wx.ICON_WARNING, self)
            self.search.SetFocus()
            return
        self._clone_loop = running_loop()  # this dialog's own: Use was pressed in it
        self.status.SetLabel(f"Cloning {repo} into {target}… Cancel stops it.")
        self._feedback(f"Cloning {repo} into {target}. Cancel stops it.")
        # Onto Cancel before the rest are disabled, so focus doesn't wander
        # through them (each read aloud) as they go.
        self.cancel_btn.SetFocus()
        for control in (self.search, self.list, self.use_btn):
            control.Enable(False)
        self._clone = workplaces.Clone(self._gh, repo, target,
                                       lambda folder, error: wx.CallAfter(
                                           self.cloned, repo, folder, error)).start()

    def cloned(self, repo: str, folder, error: str):
        if not self:
            return
        self._clone = None
        for control in (self.search, self.list, self.use_btn):
            control.Enable(True)
        if folder is not None:
            self._feedback(f"Cloned {repo}.")
            self.folder = folder
            _end_modal_on_top(self, wx.ID_OK, getattr(self, "_clone_loop", None))
            return
        self.status.SetLabel(error or "Cancelled.")
        if error:
            wx.MessageBox(error, self.GetTitle(), wx.OK | wx.ICON_WARNING, self)
        self.search.SetFocus()

    def _on_cancel(self, _event):
        if self._clone is not None:
            self._clone.cancel()
            self._clone = None
        _end_modal(self, wx.ID_CANCEL)


#: The Changed Files styles whose marks a screen reader may not speak (#174).
_SYMBOL_MARKS = (difftext.SYMBOLS, difftext.CHANGED)


def _book_frame(book) -> wx.Size:
    """The room ``book`` takes around its page: its tab strip and border.
    wx works it out for the book's best size (its widest and tallest page's,
    plus this), so it's that less the pages'. wxPython 4.2 has no
    CalcSizeFromPage to ask directly."""
    book.InvalidateBestSize()
    best = book.GetBestSize()
    pages = [book.GetPage(i).GetBestSize() for i in range(book.GetPageCount())]
    if not pages:
        return wx.Size(0, 0)
    return wx.Size(max(best.width - max(size.width for size in pages), 0),
                   max(best.height - max(size.height for size in pages), 0))


def _label_key(label: str) -> str:
    """The access key of ``label``, lower case, or ""."""
    match = re.search(r"&([^&\s])", label.replace("&&", ""))
    return match.group(1).lower() if match else ""


#: Settings' tabs, in order: (key, title). The key opens Settings on that tab
#: (``SettingsDialog(page=...)``, the visual probe's surfaces); the title is
#: the tab's, read by a screen reader as "Reading tab, 2 of 7" or the like.
SETTINGS_PAGES = (("speech", "Speech"), ("reading", "Reading"), ("chats", "Chats"),
                  ("claude", "Claude"), ("api-credits", "API Credits"), ("updates", "Updates"),
                  ("codex", "Codex"))

#: Each tab's label with its access key, as a Windows property sheet's tabs
#: have (#939): Alt and the letter go to that tab from any tab. Chats is
#: C&hats, as GTK's Cancel takes C. No setting on any tab shares a tab's
#: letter, so the letter always means the tab.
SETTINGS_TAB_LABELS = {"speech": "&Speech", "reading": "&Reading", "chats": "C&hats",
                       "claude": "C&laude", "api-credits": "&API Credits",
                       "updates": "&Updates", "codex": "Code&x"}

#: The room between the dialog's edge and its tabs, and between the tabs and
#: OK and Cancel.
_SETTINGS_EDGE = 8


def page_switch_step(event, pages: int, platform=None):
    """("by", ±1) for the next or previous page of a dialog with pages (a
    tab, a kind), ("to", n) for page n, or None. wx's ControlDown is Command
    on a Mac and Ctrl elsewhere.

    Ctrl+Tab is Windows' tab key. On a Mac, Control+Tab is the system's
    own "next group of controls" key, and a list takes it before the
    dialog sees it, so it's left to macOS everywhere rather than working
    only sometimes (tested with real keys, #280); Cmd+Shift+] and [ are
    the Mac's tab keys. Ctrl+1 and on go straight to a page on Windows and
    Linux, up to ``pages``."""
    key = event.GetKeyCode()
    command = event.ControlDown() and not event.AltDown()
    if ((platform or sys.platform) != "darwin" and command and key == wx.WXK_TAB):
        return ("by", -1 if event.ShiftDown() else 1)
    if command and not event.ShiftDown() and key in (wx.WXK_PAGEDOWN, wx.WXK_PAGEUP):
        return ("by", 1 if key == wx.WXK_PAGEDOWN else -1)
    if command and event.ShiftDown() and key in (ord("]"), ord("}")):
        return ("by", 1)
    if command and event.ShiftDown() and key in (ord("["), ord("{")):
        return ("by", -1)
    # On a Mac, Cmd+1 to Cmd+4 are the main window's Go To keys, and the
    # menu bar takes them before the dialog (real keys, #282), so none are
    # used there.
    if ((platform or sys.platform) != "darwin" and command and not event.ShiftDown()
            and ord("1") <= key < ord("1") + min(pages, 9)):
        return ("to", key - ord("1"))
    return None


class SettingsDialog(wx.Dialog):
    """Tools, Settings (Ctrl+Comma), in tabs, as QuickMail's are: Speech,
    Reading, Chats, Claude, API Credits, Updates and Codex (``SETTINGS_PAGES``).
    Until 0.6.8 they were one long page that scrolled at large text sizes;
    each setting keeps its name, where it's saved and what it does.

    Ctrl+Tab and Ctrl+Shift+Tab, or Ctrl+Page Down and Ctrl+Page Up, go to
    the next or previous tab from anywhere in the dialog, as in Lists, and
    Ctrl+1 to Ctrl+7 straight to one (on a Mac, Cmd+Shift+] and Cmd+Shift+[
    or Cmd+Page Down and Cmd+Page Up), and so does a tab's own access key
    (``SETTINGS_TAB_LABELS``), except on a Mac. They go into the new tab's
    page, to its first setting; on Windows, from the tab strip itself, they
    stay on the strip (``show_page``). Settings opens on Speech's
    Announcements, as it always has, or with ``page`` on that tab's first
    setting, or with ``focus`` (an attribute's name, such as "agent_auto")
    on that setting, on its tab. A setting's access key need only be
    different on its own tab, and reaches only the tab that's showing.
    dev-notes/settings-focus.md has the design."""

    def __init__(self, parent, speech: SpeechSettings, options, clear_recent=None, say=None,
                 page=None, focus=None):
        super().__init__(parent, title="Settings", size=dialog_size(parent, 680, 560))
        self._options = list(options)
        # Settings kept elsewhere (the session list's sort order) pass through.
        self._original = speech
        self._say = say
        #: Which platform's keys switch tabs (tests choose either).
        self.platform = sys.platform
        self.book = wx.Notebook(self)
        # The tab list has no name of its own: a screen reader reads the tab
        # ("Chats page tab"). Named, Orca took it for context and no longer
        # said "Settings" as the dialog opened.
        #: key -> the tab's page. Each scrolls when the screen is too short
        #: for it, so OK and Cancel stay in view (#231); where it fits, no
        #: scroll bar shows.
        self.pages = {}
        for key, title in SETTINGS_PAGES:
            tab = wx.ScrolledWindow(self.book, style=wx.VSCROLL)
            tab.SetScrollRate(0, 20)
            # On Windows a property page named as its tab, as a Windows
            # property sheet's page is, so a screen reader says which tab is
            # showing as Settings opens ("Settings dialog, tab control,
            # Speech property page", #939's second review), and never wx's
            # "panel" (#829).
            make_property_page(tab, title)
            # A Mac has no access keys, and would show the "&".
            self.book.AddPage(tab, title if sys.platform == "darwin"
                              else SETTINGS_TAB_LABELS[key])
            self.pages[key] = tab
        #: The room the tabs take around a page: the tab strip and border.
        self._frame = _book_frame(self.book)
        # A long check box label is wrapped to the tab's width (#176): the
        # dialog's, less the room around the tabs and the tabs' own frame.
        self._glyph = _check_box_glyph(self)
        self._wrap_width = (self.GetClientSize().width - 2 * _SETTINGS_EDGE
                            - self._frame.width - 20 - self._glyph)
        self._wrapped_boxes = []
        self._build_speech(self.pages["speech"], speech)
        self._build_reading(self.pages["reading"], speech)
        self._build_chats(self.pages["chats"], speech, clear_recent)
        self._build_claude(self.pages["claude"], speech)
        self._build_api_credits(self.pages["api-credits"], speech)
        self._build_updates(self.pages["updates"], speech)
        self._build_codex(self.pages["codex"], speech)

        buttons = wx.StdDialogButtonSizer()
        ok = wx.Button(self, wx.ID_OK)
        ok.SetDefault()
        buttons.AddButton(ok)
        buttons.AddButton(wx.Button(self, wx.ID_CANCEL))
        buttons.Realize()
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(self.book, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, _SETTINGS_EDGE)
        layout.Add(buttons, 0, wx.EXPAND | wx.ALL, _SETTINGS_EDGE)
        self.SetSizer(layout)
        self._fit_pages()

        selected = 0
        for i, option in enumerate(self._options):
            if option.engine == speech.engine and option.voice == speech.voice:
                selected = i
                break
        self.engine_choice.SetSelection(selected)
        try:
            self.rate_choice.SetSelection(RATE_PRESET_LABELS.index(speech.rate_preset))
        except ValueError:
            self.rate_choice.SetSelection(0)
        self.engine_choice.Bind(wx.EVT_CHOICE, lambda e: self._update_rate_state())
        self._update_rate_state()
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        #: The window a key or a page change last sent the focus to (tests
        #: read it: a hidden dialog may report no focus at all).
        self.focus_asked = None
        self._start = self._start_control(page, focus)
        start = list(self.pages.values()).index(self._start.GetParent())
        if start:
            self.book.ChangeSelection(start)
        # Where focus starts: here, before the dialog shows, and once more
        # (_settle_focus) when it's first activated, which is
        # after GTK has given it to its first control (now the tab strip, so
        # Orca said only "Settings", #939) and Windows has restored its own.
        # Once a key is pressed or the tab changes, it does nothing.
        self._keyed = False
        self._activated = False
        # Before it shows, wherever the toolkit has put focus so far (GTK may
        # already have chosen a control of its own): its start, always.
        self._focus(self._start)
        self.Bind(wx.EVT_ACTIVATE, self._on_activate)

    def _start_control(self, page, focus):
        """The control Settings opens on: ``focus`` (an attribute's name) if
        it's a setting here; else the first on tab ``page``; else, as it
        always has, Speech's Announcements."""
        control = getattr(self, focus, None) if focus else None
        if isinstance(control, wx.Window) and control.GetParent() in self.pages.values():
            return control
        if page in self.pages and page != "speech":
            return self._first_control(self.pages[page]) or self.level
        return self.level

    def _settle_focus(self):
        """Put the focus where Settings opens, unless a key has been pressed
        or the tab changed since: a late activation (a slow window manager)
        mustn't pull it off where you've gone."""
        if not self or self._keyed or self.book.GetCurrentPage() is not self._start.GetParent():
            return
        focus = wx.Window.FindFocus()
        if focus is self._start:
            return
        # Only where the toolkit put it: nothing, the dialog or a tab's page
        # itself, the tab strip, or another window. A click that brought
        # Settings to the front on a setting stays there (#939's second
        # review).
        if (focus is not None and focus is not self and focus is not self.book
                and focus not in self.pages.values()
                and wx.GetTopLevelParent(focus) is self):
            return
        self._focus(self._start)

    def _on_activate(self, event):
        if event.GetActive() and not self._activated:
            self._activated = True
            wx.CallAfter(self._settle_focus)
        event.Skip()

    def _focus(self, window):
        self.focus_asked = window
        window.SetFocus()

    def _forget_gtk_labels(self, control):
        """On Linux, take away the label wxGTK gives ``control`` from the
        group box or radio box before it (``gtk_a11y.forget_labels``), so
        Orca reads the control's own name. wxGTK links it at idle time, so
        this tries at idle, a few times at most: a wxGTK that never links it
        would otherwise keep it running for as long as Settings is open."""
        if not gtk_a11y.IS_LINUX:
            return
        tries = [0]

        def unlink(event):
            event.Skip()
            tries[0] += 1
            if gtk_a11y.forget_labels(control) or tries[0] >= 20:
                self.Unbind(wx.EVT_IDLE, handler=unlink)
        self.Bind(wx.EVT_IDLE, unlink)

    def _wrapping_check_box(self, page, text: str) -> wx.CheckBox:
        """A check box whose long label wraps onto several lines: as one it
        ran past the dialog's edge (#176). A check box's label is its spoken
        name, so screen readers hear the sentence as one."""
        box = wx.CheckBox(page, label=_wrapped(self, text, self._wrap_width))
        self._wrapped_boxes.append(box)
        return box

    # -- the tabs ------------------------------------------------------------

    def _build_speech(self, page, speech):
        """What's said, and how: announcements, the speech engine and rate,
        and notifications while The Chat Place isn't the active window."""
        outer = wx.BoxSizer(wx.VERTICAL)
        self.level = wx.RadioBox(
            page, label="Announcements",
            choices=[ANNOUNCE_LABELS[level] for level in ANNOUNCE_LEVELS],
            majorDimension=1, style=wx.RA_SPECIFY_COLS)
        self.level.SetSelection(ANNOUNCE_LEVELS.index(speech.announce)
                                if speech.announce in ANNOUNCE_LEVELS else 0)
        outer.Add(self.level, 0, wx.EXPAND | wx.ALL, 10)

        self.all_sessions = wx.CheckBox(
            page, label="Announce &when any listed session finishes a turn, "
                        "not just the open one")
        self.all_sessions.SetValue(speech.announce_all_sessions)
        outer.Add(self.all_sessions, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        # wxGTK makes a radio box's label the label of the control after it,
        # so Orca read this as "Announcements, Announce when...". It isn't one
        # of Announcements' choices.
        self._forget_gtk_labels(self.all_sessions)

        self.own_messages = wx.CheckBox(
            page, label="Read your own &messages back when they're sent")
        self.own_messages.SetValue(speech.announce_own)
        outer.Add(self.own_messages, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        grid = wx.FlexGridSizer(cols=2, vgap=8, hgap=8)
        grid.AddGrowableCol(1, 1)
        grid.Add(wx.StaticText(page, label="Speech &engine:"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.engine_choice = wx.Choice(page, choices=[o.label for o in self._options])
        set_accessible_name(self.engine_choice, "Speech engine")
        grid.Add(self.engine_choice, 1, wx.EXPAND)
        grid.Add(wx.StaticText(page, label="Speaking ra&te:"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.rate_choice = wx.Choice(
            page, choices=[label.capitalize() for label in RATE_PRESET_LABELS])
        set_accessible_name(self.rate_choice, "Speaking rate")
        rate_row = wx.BoxSizer(wx.HORIZONTAL)
        rate_row.Add(self.rate_choice, 0)
        self.rate_note = wx.StaticText(page, label="")
        rate_row.Add(self.rate_note, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 10)
        grid.Add(rate_row, 0)

        # Why the last announcement wasn't spoken, while that's still so
        # (#98): a read-only box, so Tab reaches it and a screen reader reads
        # it, as static text under a disabled choice never is. Under the
        # speech choices it explains, in the grid's second column.
        from .. import speech as speech_module
        problem = speech_module.speaker.last_problem
        self.speech_problem = None
        if problem:
            self.speech_problem = wx.TextCtrl(
                page, value=f"Last announcement {problem}.",
                style=wx.TE_READONLY | wx.TE_MULTILINE | wx.TE_NO_VSCROLL, size=dip(self, -1, 44))
            set_accessible_name(self.speech_problem, "Speech problem")
            grid.AddSpacer(0)
            grid.Add(self.speech_problem, 0, wx.EXPAND)

        grid.Add(wx.StaticText(page, label=NOTIFY_SETTING_LABEL), 0, wx.ALIGN_CENTER_VERTICAL)
        self.notify_choice = wx.Choice(page, choices=[NOTIFY_LABELS[n] for n in NOTIFY_LEVELS])
        set_accessible_name(self.notify_choice, f"{NOTIFY_SETTING_NAME}, while The Chat Place "
                                                "isn't the active window")
        self.notify_choice.SetSelection(NOTIFY_LEVELS.index(speech.notifications)
                                        if speech.notifications in NOTIFY_LEVELS else 0)
        grid.Add(self.notify_choice, 0)
        outer.Add(grid, 0, wx.EXPAND | wx.ALL, 10)
        page.SetSizer(outer)

    def _build_reading(self, page, speech):
        """How messages read: full messages, the messages list's rows, and
        Changed Files' marks."""
        outer = wx.BoxSizer(wx.VERTICAL)
        # Siblings of the group box on purpose (see QuestionDialog); wx's note
        # about that is kept out of the log.
        with wx.LogNull():
            messages = wx.StaticBoxSizer(wx.VERTICAL, page, "Reading messages")
            self.formatted = wx.CheckBox(
                page, label="Open full messages as a formatted &page (headings, lists and "
                            "tables), not plain text")
            self.formatted.SetValue(speech.formatted_messages)
            # Orca read it by its group's label alone, "Reading messages check
            # box" (#939's Orca step): wxGTK made the group box's label its
            # label.
            self._forget_gtk_labels(self.formatted)
            messages.Add(self.formatted, 0, wx.ALL, 6)
            self.whole_in_list = wx.CheckBox(
                page, label="Read the &whole message on each item in the messages list "
                            "(otherwise just its first line)")
            self.whole_in_list.SetValue(speech.full_messages_in_list)
            messages.Add(self.whole_in_list, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        outer.Add(messages, 0, wx.EXPAND | wx.ALL, 10)

        # How Changed Files marks each line of a change (#174). Symbols can be
        # silent at a screen reader's lower punctuation levels, so moving the
        # choice onto one says so, spoken as it's chosen. Only someone using a
        # screen reader needs that, and static text would never be read to
        # them (#98), so there's no note on screen; nor is it in the choice's
        # name, which on Windows comes from its label, not SetName.
        marks_row = wx.BoxSizer(wx.HORIZONTAL)
        marks_row.Add(wx.StaticText(page, label="&Mark changed lines with:"), 0,
                      wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        self.marks_choice = wx.Choice(page, choices=[difftext.LABELS[style]
                                                     for style in difftext.STYLES])
        set_accessible_name(self.marks_choice, "Mark changed lines with")
        self.marks_choice.SetSelection(difftext.STYLES.index(speech.change_marks)
                                       if speech.change_marks in difftext.STYLES else 0)
        self._marks_symbols = self._marks_style() in _SYMBOL_MARKS
        self.marks_choice.Bind(wx.EVT_CHOICE, lambda e: self._on_marks_choice())
        marks_row.Add(self.marks_choice, 0)
        outer.Add(marks_row, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        page.SetSizer(outer)

    def _build_chats(self, page, speech, clear_recent):
        """The session list and New Session: Express, recent folders, which
        providers' chats are listed, agent conversations, and history kept."""
        outer = wx.BoxSizer(wx.VERTICAL)
        # Express (#737), off until turned on, and how many chats it shows.
        # No access keys: their letters are taken elsewhere in Settings.
        express_row = wx.BoxSizer(wx.HORIZONTAL)
        self.express = wx.CheckBox(page, label="Show Express at the top of the session list")
        self.express.SetValue(speech.express_enabled)
        express_row.Add(self.express, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 16)
        express_row.Add(wx.StaticText(page, label="Chats Express shows at most:"), 0,
                        wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        self.express_count = number_box(page, min=EXPRESS_COUNT_MIN, max=EXPRESS_COUNT_MAX,
                                        initial=speech.express_count)
        set_accessible_name(self.express_count, "Chats Express shows at most")
        express_row.Add(self.express_count, 0)
        outer.Add(express_row, 0, wx.ALL, 10)

        # New Session's recent folders (#215): how many, and clearing them,
        # which is asked first and then done at once, not on OK: Cancel
        # can't take it back, so it isn't made to look as if it could.
        recent_row = wx.BoxSizer(wx.HORIZONTAL)
        recent_row.Add(wx.StaticText(page, label="Recent &folders New Session offers:"), 0,
                       wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        self.recent_limit = number_box(page, min=0, max=workplaces.RECENT_MAX,
                                       initial=speech.recent_folder_limit)
        # On a Mac its text box and stepper are named too (set_accessible_name).
        set_accessible_name(self.recent_limit, "Recent folders New Session offers")
        recent_row.Add(self.recent_limit, 0, wx.RIGHT, 8)
        self.clear_recent_btn = None
        if clear_recent is not None:
            self.clear_recent_btn = wx.Button(page, label="Cl&ear Recent Folders")
            self.clear_recent_btn.Bind(wx.EVT_BUTTON,
                                       lambda e: self._on_clear_recent(clear_recent))
            recent_row.Add(self.clear_recent_btn, 0)
        outer.Add(recent_row, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        # Only where Copilot CLI has saved a session or is installed (or the
        # preview is already on, so it can be turned off): elsewhere there is
        # nothing to read (#352).
        self._copilot_choice = speech.copilot_enabled
        self.copilot_enabled = None
        if (speech.copilot_enabled or platform_paths.copilot_has_sessions()
                or platform_paths.find_copilot() is not None):
            self.copilot_enabled = self._wrapping_check_box(
                page, "&Include GitHub Copilot CLI chats (preview; restart required)")
            self.copilot_enabled.SetValue(speech.copilot_enabled)
            outer.Add(self.copilot_enabled, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        # Muse Code's preview (#701): off until turned on, as Copilot's was,
        # and shown only once Muse Code is installed (or while on, so it can
        # be turned off).
        self._muse_choice = speech.muse_enabled
        self.muse_enabled = None
        if speech.muse_enabled or platform_paths.find_muse().path:
            self.muse_enabled = self._wrapping_check_box(page, MUSE_PREVIEW_SETTING_LABEL)
            self.muse_enabled.SetValue(speech.muse_enabled)
            outer.Add(self.muse_enabled, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        # Muse Code chats run commands as a sandbox account with no Windows
        # profile, where git's Windows TLS fails; OpenSSL works. On unless
        # turned off, for someone whose organization's certificates are only in
        # Windows' store, running chats outside the sandbox. Shown where it
        # can matter, or once off so it can be turned on again; never while
        # the preview is off, as nothing of Muse Code's runs then (#701).
        # Hidden, it keeps its saved choice.
        self._muse_openssl_choice = speech.muse_git_openssl
        self.muse_git_openssl = None
        if sys.platform == "win32" and speech.muse_enabled and (
                not speech.muse_git_openssl or platform_paths.offers_muse_git_options()):
            self.muse_git_openssl = self._wrapping_check_box(page, MUSE_OPENSSL_SETTING_LABEL)
            self.muse_git_openssl.SetValue(speech.muse_git_openssl)
            outer.Add(self.muse_git_openssl, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        # Agent conversations (#248): automatic hand-offs are off until
        # turned on here; each conversation then chooses it, and its limit.
        self.agent_auto = self._wrapping_check_box(
            page, "Let a&gent conversations hand replies across automatically")
        self.agent_auto.SetValue(speech.agent_auto_mode)
        outer.Add(self.agent_auto, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        from ..retention import describe as describe_retention
        outer.Add(wx.StaticText(page, label="Histor&y retention and kept copies:"),
                  0, wx.LEFT | wx.RIGHT | wx.TOP, 10)
        self.retention = wx.TextCtrl(page, value=describe_retention(),
                                    size=(-1, self.FromDIP(110)),
                                    style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
        set_accessible_name(self.retention, "History retention and kept copies")
        self.retention.SetInsertionPoint(0)
        outer.Add(self.retention, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        self.retention_settings = wx.Button(page, label="Open Claude's retention settings")
        self.retention_settings.Bind(wx.EVT_BUTTON, self._open_retention_settings)
        outer.Add(self.retention_settings, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        page.SetSizer(outer)

    def _build_claude(self, page, speech):
        """What Claude chats started here get: Remote Control and how long a
        chat stays online, the chats kept open for Claude's checks, the task
        list, Claude in Chrome and prompt suggestions."""
        outer = wx.BoxSizer(wx.VERTICAL)
        self.remote_control = self._wrapping_check_box(
            page, "&Turn on Remote Control for The Chat Place's sessions")
        self.remote_control.SetValue(speech.remote_control)
        outer.Add(self.remote_control, 0, wx.ALL, 10)
        # What it means, in a box of its own to Tab to: in the check box's
        # name it was read on every visit (#974).
        outer.Add(wx.StaticText(page, label=f"{ABOUT_REMOTE_CONTROL_NAME}:"), 0,
                  wx.LEFT | wx.RIGHT, 10)
        self.about_remote_control = _read_only_text(page, ABOUT_REMOTE_CONTROL,
                                                    ABOUT_REMOTE_CONTROL_NAME, min_height=60)
        outer.Add(self.about_remote_control, 0,
                  wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        # #749: how many Claude chats may stay open at once for the checks
        # Claude sets for later, or online for Remote Control. Its label is
        # its name on Windows; set again for the Mac's text box and stepper.
        waits_row = wx.BoxSizer(wx.HORIZONTAL)
        waits_row.Add(wx.StaticText(page, label=WAIT_LIMIT_LABEL), 0,
                      wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        self.wait_limit = number_box(page, min=0, max=scheduled_waits.MAX_WAIT_LIMIT,
                                     initial=speech.wait_limit)
        set_accessible_name(self.wait_limit, WAIT_LIMIT_LABEL.replace("&", "").rstrip(":"))
        waits_row.Add(self.wait_limit, 0, wx.RIGHT, 16)
        # #118: how long a chat on Remote Control stays online after each
        # turn, so a message from claude.ai or the Claude app starts one.
        # 0 keeps none online between turns. On the limit's row, as before
        # the tabs, so Tab goes from one to the other. Named as the limit's
        # box is.
        waits_row.Add(wx.StaticText(page, label=ONLINE_HOURS_LABEL), 0,
                      wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        self.online_hours = number_box(page, min=0, max=scheduled_waits.MAX_ONLINE_HOURS,
                                       initial=speech.online_hours)
        set_accessible_name(self.online_hours, ONLINE_HOURS_LABEL.replace("&", "").rstrip(":"))
        waits_row.Add(self.online_hours, 0)
        outer.Add(waits_row, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        # #231: Claude Code gives newer models no task list unless asked.
        self.task_list = self._wrapping_check_box(
            page, "Let Claude &keep a task list in The Chat Place's sessions, as it does in "
                  "the desktop app, so Tools, Tasks shows how far along it is "
                  "(from the next turn)")
        self.task_list.SetValue(speech.task_list)
        outer.Add(self.task_list, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        # Claude in Chrome (#319). Until it's changed here it follows whether
        # Claude Code has found the extension, so only a change is kept.
        self.chrome = self._wrapping_check_box(page, CHROME_SETTING_LABEL)
        self._chrome_choice = speech.claude_in_chrome
        self._initial_chrome = speech.chrome_on()
        self.chrome.SetValue(self._initial_chrome)
        outer.Add(self.chrome, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        # Prompt suggestions (#474), off until turned on. Its label says
        # when Claude Code isn't offering them to this account (#709).
        offered = platform_paths.claude_offers_prompt_suggestions()
        self.suggestions = self._wrapping_check_box(
            page, SUGGESTIONS_SETTING_LABEL + (SUGGESTIONS_NOT_OFFERED if offered is False else ""))
        self.suggestions.SetValue(speech.prompt_suggestions)
        outer.Add(self.suggestions, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        page.SetSizer(outer)

    def _build_api_credits(self, page, speech):
        """Chats on API credits (#658): how each send says so, the question
        before a chat's first one, and each reply's cost."""
        from .. import sound_events
        outer = wx.BoxSizer(wx.VERTICAL)
        self.api_notice = None
        if sound_events.has_api_sent_sound():
            # Only once Sounds has the API credits sound: until then
            # every send on API credits is said.
            row = wx.BoxSizer(wx.HORIZONTAL)
            row.Add(wx.StaticText(page, label="On API credits, say each se&nd by:"), 0,
                    wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
            self.api_notice = wx.Choice(page, choices=[API_NOTICE_LABELS[n]
                                                       for n in API_NOTICES])
            set_accessible_name(self.api_notice, "On API credits, say each send by")
            self.api_notice.SetSelection(API_NOTICES.index(speech.api_send_notice)
                                         if speech.api_send_notice in API_NOTICES else 0)
            row.Add(self.api_notice, 0)
            outer.Add(row, 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)
        self.api_confirm = wx.CheckBox(
            page, label="Ask &before the first API-credit message in each chat")
        self.api_confirm.SetValue(speech.api_confirm_first)
        outer.Add(self.api_confirm, 0, wx.ALL, 10)
        self.api_cost = wx.CheckBox(page, label="Gi&ve the cost of each API-credit reply")
        self.api_cost.SetValue(speech.api_say_cost)
        outer.Add(self.api_cost, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        page.SetSizer(outer)

    def _build_codex(self, page, speech):
        outer = wx.BoxSizer(wx.VERTICAL)
        self.codex_enabled = self._wrapping_check_box(page, "Include Codex chats (restart required)")
        self._codex_choice = speech.codex_enabled
        self._codex_changed = False
        self._initial_codex_effective = speech.includes_codex()
        self.codex_enabled.SetValue(self._initial_codex_effective)
        self.codex_enabled.Bind(wx.EVT_CHECKBOX, self._on_codex_choice)
        outer.Add(self.codex_enabled, 0, wx.ALL, 10)

        self.codex_read_only = self._wrapping_check_box(
            page, "Start new Codex chats read-onl&y")
        self.codex_read_only.SetValue(speech.codex_read_only)
        outer.Add(self.codex_read_only, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        self.codex_remember_model = self._wrapping_check_box(
            page, "Remember the &model and effort for new Codex chats on my ChatGPT subscription")
        self.codex_remember_model.SetValue(speech.codex_remember_model)
        outer.Add(self.codex_remember_model, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        self.codex_install = None
        if not platform_paths.find_codex():
            outer.Add(wx.StaticText(page, label="Installing Codex:"), 0, wx.LEFT | wx.RIGHT, 10)
            self.codex_install = wx.TextCtrl(
                page, value="Codex isn't installed on this computer. Install the Codex app or CLI, then restart.",
                size=(-1, self.FromDIP(72)), style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
            set_accessible_name(self.codex_install, "Installing Codex")
            self.codex_install.SetInsertionPoint(0)
            outer.Add(self.codex_install, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        page.SetSizer(outer)

    def _build_updates(self, page, speech):
        """Updates: the look for a newer release at start, and the note once
        one is installed."""
        outer = wx.BoxSizer(wx.VERTICAL)
        # The look for a newer release a few seconds after starting (0.4.1).
        # Off, only Help, Check for Updates looks: someone who went back to an
        # older release isn't offered the newer one at every start.
        self.check_updates = wx.CheckBox(
            page, label="Check for up&dates when The Chat Place starts")
        self.check_updates.SetValue(speech.check_updates_at_start)
        outer.Add(self.check_updates, 0, wx.ALL, 10)

        # #141: the dialog at the first start after an update.
        self.update_notice = wx.CheckBox(
            page, label="&Tell me when an update has been installed, with a link to what's new")
        self.update_notice.SetValue(speech.update_installed_notice)
        outer.Add(self.update_notice, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        page.SetSizer(outer)

    # -- moving between tabs -------------------------------------------------

    def current_page(self) -> str:
        """The key of the tab that's showing (``SETTINGS_PAGES``)."""
        index = self.book.GetSelection()
        return SETTINGS_PAGES[index][0] if 0 <= index < len(SETTINGS_PAGES) else ""

    def _on_char_hook(self, event):
        self._keyed = True
        step = page_switch_step(event, self.book.GetPageCount(), self.platform)
        if step is None:
            if not self._tab_letter(event):
                event.Skip()
            return
        kind, value = step
        self.show_page(value if kind == "to" else self.book.GetSelection() + value)

    def show_page(self, index: int):
        """Show tab ``index`` (wrapping around) and go into it, to its first
        setting, as a Windows property sheet's Ctrl+Tab does: a screen reader
        says the page's name (a property page, ``make_property_page``) and
        then the setting (#939's decision). On Windows, from the tab strip
        itself the focus stays on the strip, which then says the new tab, as
        Windows' does. dev-notes/settings-focus.md has the whole path."""
        index %= self.book.GetPageCount()
        # Windows only: on Linux a tab key pressed on the strip went into the
        # page all the same (#939's Orca step; wxGTK's FindFocus doesn't
        # report the strip), so there, as on a Mac, it always goes in.
        on_strip = self.platform == "win32" and wx.Window.FindFocus() is self.book
        page = self.book.GetPage(index)
        first = self._first_control(page)
        if self.book.GetSelection() != index:
            if first is not None and not on_strip and self.platform != "darwin":
                # wxMSW gives the new page the focus when it was in the old
                # one, and a page gives it to the control it last had, which
                # a screen reader said before the first setting. A page
                # learns that control from this event, so it's told the
                # first. GtkNotebook does the same from a record of its own,
                # so there the focus is taken off first, and then it leaves
                # the focus alone. A Mac's notebook moves none (with the
                # event, CI's Mac then lost the focus altogether).
                page.GetEventHandler().ProcessEvent(wx.ChildFocusEvent(first))
                if self.platform.startswith("linux"):
                    gtk_a11y.clear_focus(self)
            self.book.SetSelection(index)
        if on_strip:
            return
        self._focus(first or self.book)

    def _tab_letter(self, event) -> bool:
        """Alt and a tab's letter (``SETTINGS_TAB_LABELS``) goes to that tab
        from any tab, as Ctrl+Tab does, into its page (#939's decision). No
        setting on any tab has a tab's letter, so it always means the tab.
        Settings' own letters are left to Windows' dialog keys and GTK, which
        reach only the tab showing (tests/test_settings_focus.py measures
        Windows'): they change a check box, put the focus in a label's box
        with its text selected, and move between two controls with one
        letter. A Mac has no access keys. True if it was a tab's letter."""
        if self.platform == "darwin" or not event.AltDown() or event.ControlDown():
            return False
        code = event.GetKeyCode()
        if not (0 < code < 128 and chr(code).isalnum()):
            return False
        letter = chr(code).lower()
        for index, (key, _title) in enumerate(SETTINGS_PAGES):
            if _label_key(SETTINGS_TAB_LABELS[key]) == letter:
                self.show_page(index)
                return True
        return False

    def _first_control(self, page):
        """The first control on ``page`` a key could reach; failing that (a
        Mac with keyboard access to controls off may count none), its first
        shown, enabled control, so focus never stays on a hidden tab."""
        if not page:
            return None
        shown = [child for child in page.GetChildren()
                 if child.IsShown() and child.IsEnabled()]
        for child in shown:
            if child.CanAcceptFocusFromKeyboard():
                return child
        for child in shown:
            if child.AcceptsFocus():
                return child
        return None

    def _open_retention_settings(self, _event):
        path = platform_paths.claude_home() / 'settings.json'
        if not path.is_file():
            wx.MessageBox("Claude's settings.json does not exist yet. Set cleanupPeriodDays "
                          "in Claude Code's user settings; The Chat Place never creates or edits it.",
                          "History Retention", wx.OK | wx.ICON_INFORMATION, self)
            return
        try:
            platform_paths.edit_file(path)
        except OSError:
            wx.MessageBox("Couldn't open Claude's settings in your editor.",
                          "History Retention", wx.OK | wx.ICON_ERROR, self)

    def _on_clear_recent(self, clear_recent):
        if ask_yes_no("Clear all of New Session's recent folders? Each comes back when a "
                      "session works in it again.", "Clear Recent Folders", self):
            clear_recent()

    def _selected_option(self):
        index = self.engine_choice.GetSelection()
        if index == wx.NOT_FOUND or index >= len(self._options):
            return self._options[0]
        return self._options[index]

    def _update_rate_state(self):
        option = self._selected_option()
        self.rate_choice.Enable(option.has_rate)
        if option.is_screen_reader:
            self.rate_note.SetLabel("Voice and rate follow your screen reader's own settings.")
        elif option.has_rate:
            self.rate_note.SetLabel("")
        else:
            self.rate_note.SetLabel("This engine uses its default rate.")
        self.pages["speech"].Layout()
        self.Layout()

    def _marks_style(self) -> str:
        index = self.marks_choice.GetSelection()
        return difftext.STYLES[index] if 0 <= index < len(difftext.STYLES) \
            else difftext.DEFAULT

    def _on_marks_choice(self):
        """Say the punctuation note once on moving from words to symbols,
        not again between the two symbol styles."""
        symbols = self._marks_style() in _SYMBOL_MARKS
        if symbols and not self._marks_symbols and self._say is not None:
            self._say(difftext.SYMBOLS_NOTE)
        self._marks_symbols = symbols

    def _fit_pages(self):
        """As tall as the tallest tab needs, up to the screen; past that a tab
        scrolls above OK and Cancel, and its wrapped check box labels are
        wrapped again short of the scroll bar, so their ends aren't hidden
        under it. As wide as the widest tab needs, too. As in QuestionDialog,
        the tabs' minimum is their contents' only while fitting."""
        def size_book():
            needed = [page.GetSizer().GetMinSize() for page in self.pages.values()]
            self.book.SetMinSize(wx.Size(max(size.width for size in needed) + self._frame.width,
                                         max(size.height for size in needed)
                                         + self._frame.height))
        size_book()
        _fit_width(self)
        # A tab wider than the labels were wrapped for (a row of controls)
        # widens the dialog: wrap them again to the room there is, or long
        # ones stop short of the tab's edge (#939's review).
        self.book.SetMinSize((-1, -1))
        self.Layout()
        wider = (self.book.GetSize().width - self._frame.width - 20 - self._glyph)
        if wider > self._wrap_width:
            self._wrap_width = wider
            for box in self._wrapped_boxes:
                box.SetLabel(_wrapped(self, box.GetLabel().replace("\n", " "), wider))
            for page in self.pages.values():
                page.Layout()
        size_book()  # again: the tallest tab may be shorter now, and _fit_height needs it
        _fit_height(self)
        self.book.SetMinSize((-1, -1))
        self.Layout()
        scroll_bar = wx.SystemSettings.GetMetric(wx.SYS_VSCROLL_X, self)
        # The height a page gets, from the tabs' own size: before the dialog
        # shows, GTK hasn't sized the pages themselves yet.
        room = self.book.GetSize().height - self._frame.height
        for page in self.pages.values():
            page.Layout()
            if page.GetSizer().GetMinSize().height > room:
                for box in self._wrapped_boxes:
                    if box.GetParent() is page:
                        box.SetLabel(_wrapped(self, box.GetLabel().replace("\n", " "),
                                              self._wrap_width - scroll_bar))
                page.Layout()
            page.FitInside()

    def _on_codex_choice(self, event):
        self._codex_changed = True
        event.Skip()

    def get_settings(self) -> SpeechSettings:
        option = self._selected_option()
        index = self.rate_choice.GetSelection()
        preset = RATE_PRESET_LABELS[index] if 0 <= index < len(RATE_PRESET_LABELS) else "default"
        level_index = self.level.GetSelection()
        level = ANNOUNCE_LEVELS[level_index] if 0 <= level_index < len(ANNOUNCE_LEVELS) \
            else ANNOUNCE_LEVELS[0]
        return dataclasses.replace(self._original, announce=level,
                                   announce_all_sessions=self.all_sessions.GetValue(),
                                   announce_own=self.own_messages.GetValue(),
                                   engine=option.engine, voice=option.voice,
                                   rate_preset=preset,
                                   formatted_messages=self.formatted.GetValue(),
                                   full_messages_in_list=self.whole_in_list.GetValue(),
                                   notifications=NOTIFY_LEVELS[max(
                                       self.notify_choice.GetSelection(), 0)],
                                   remote_control=self.remote_control.GetValue(),
                                   task_list=self.task_list.GetValue(),
                                   prompt_suggestions=self.suggestions.GetValue(),
                                   claude_in_chrome=(
                                       self.chrome.GetValue()
                                       if self.chrome.GetValue() != self._initial_chrome
                                       else self._chrome_choice),
                                   codex_read_only=self.codex_read_only.GetValue(),
                                   codex_remember_model=self.codex_remember_model.GetValue(),
                                   codex_last_model=(self._original.codex_last_model
                                                     if self.codex_remember_model.GetValue() else ""),
                                   codex_last_effort=(self._original.codex_last_effort
                                                      if self.codex_remember_model.GetValue() else ""),
                                   codex_enabled=(self.codex_enabled.GetValue() if self._codex_changed
                                       or self.codex_enabled.GetValue() != self._initial_codex_effective
                                       else self._codex_choice),
                                   copilot_enabled=(self.copilot_enabled.GetValue()
                                                    if self.copilot_enabled is not None
                                                    else self._copilot_choice),
                                   muse_enabled=(self.muse_enabled.GetValue()
                                                 if self.muse_enabled is not None
                                                 else self._muse_choice),
                                   muse_git_openssl=(
                                       self.muse_git_openssl.GetValue()
                                       if self.muse_git_openssl is not None
                                       else self._muse_openssl_choice),
                                   update_installed_notice=self.update_notice.GetValue(),
                                   check_updates_at_start=self.check_updates.GetValue(),
                                   agent_auto_mode=self.agent_auto.GetValue(),
                                   change_marks=self._marks_style(),
                                   recent_folder_limit=self.recent_limit.GetValue(),
                                   express_enabled=self.express.GetValue(),
                                   express_count=min(max(self.express_count.GetValue(),
                                                         EXPRESS_COUNT_MIN), EXPRESS_COUNT_MAX),
                                   wait_limit=self.wait_limit.GetValue(),
                                   online_hours=min(max(self.online_hours.GetValue(), 0),
                                                    scheduled_waits.MAX_ONLINE_HOURS),
                                   # API credits (#658)
                                   api_send_notice=(
                                       API_NOTICES[max(self.api_notice.GetSelection(), 0)]
                                       if self.api_notice is not None
                                       else self._original.api_send_notice),
                                   api_confirm_first=self.api_confirm.GetValue(),
                                   api_say_cost=self.api_cost.GetValue())


class MessageDialog(wx.Dialog):
    """One message's full text, read-only, to read by line, word and character.

    A RichEdit, like the reply box: checked in the vmtest VM, a RichEdit takes
    its accessible name from the label before it, where a plain multiline
    EDIT reports its contents instead. Escape (or Close) returns to the list,
    on the same message.
    """

    def __init__(self, parent, speaker_label: str, text: str, title: str = "",
                 start_tail: str = ""):
        """``title``: the window's, when it isn't one message's. ``start_tail``:
        the end of ``text`` to put the caret at the start of."""
        super().__init__(parent, title=title or (speaker_label if speaker_label == "User Guide"
                                                 else f"Message: {speaker_label}"),
                         size=dialog_size(parent, 720, 520), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        sizer = wx.BoxSizer(wx.VERTICAL)
        label = f"{speaker_label}:"
        sizer.Add(wx.StaticText(self, label="&" + label), 0, wx.LEFT | wx.TOP, 8)
        self.text = wx.TextCtrl(self, value=text,
                                style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
        set_accessible_name(self.text, label.rstrip(":"))
        sizer.Add(self.text, 1, wx.EXPAND | wx.ALL, 8)
        close = wx.Button(self, wx.ID_CANCEL, "&Close")
        sizer.Add(close, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        position = 0
        if start_tail:
            from ..aside import answer_start
            position = answer_start(self.text.GetValue(), start_tail, self.text.GetLastPosition())
        self.text.SetInsertionPoint(position)
        self.text.ShowPosition(position)
        wx.CallAfter(self.text.SetFocus)


class MuseLoginDialog(wx.Dialog):
    """Accessible device-code sign-in instructions for Muse Code.

    The address and code are read-only text controls so a screen-reader user
    can review them by character and copy either value.  Opening the browser
    is deliberately a separate button: displaying a device code never starts
    an external process by itself.
    """

    def __init__(self, parent, url: str, code: str, open_browser):
        super().__init__(parent, title="Muse Code Sign-in",
                         size=dialog_size(parent, 620, 300),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        outer = wx.BoxSizer(wx.VERTICAL)
        intro = wx.StaticText(
            self,
            label="Muse Code is ready for sign-in. Open the address, then enter the device code.")
        outer.Add(intro, 0, wx.EXPAND | wx.ALL, 10)

        outer.Add(wx.StaticText(self, label="&Browser address"), 0,
                   wx.LEFT | wx.RIGHT | wx.TOP, 10)
        self.url = wx.TextCtrl(self, value=url,
                               style=wx.TE_READONLY | wx.TE_RICH2)
        set_accessible_name(self.url, "Browser address")
        outer.Add(self.url, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        outer.Add(wx.StaticText(self, label="&Device code"), 0,
                   wx.LEFT | wx.RIGHT | wx.TOP, 10)
        self.code = wx.TextCtrl(self, value=code,
                                style=wx.TE_READONLY | wx.TE_RICH2)
        set_accessible_name(self.code, "Device code")
        outer.Add(self.code, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.open_button = wx.Button(self, wx.ID_ANY, "Open Browser")
        self.cancel_button = wx.Button(self, wx.ID_CANCEL, "Cancel")
        def open():
            # It stays on: turned off while focused, it left the focus on
            # nothing usable, and the page may be wanted again (#701).
            try:
                open_browser()
            except Exception:  # noqa: BLE001 - the caller reports a fixed error
                pass
        self.open_button.Bind(wx.EVT_BUTTON, lambda _event: open())
        buttons.Add(self.open_button, 0, wx.RIGHT, 8)
        buttons.Add(self.cancel_button, 0)
        outer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 10)
        self.SetSizerAndFit(outer)
        self.SetEscapeId(wx.ID_CANCEL)
        wx.CallAfter(self.url.SetFocus)


#: The longest typed answer Muse Code accepts (the provider refuses more).
MUSE_ANSWER_MAX = 500


def muse_answer_labels(number: int, total: int, options: bool) -> tuple:
    """The labels of question ``number`` of ``total`` in Muse Code's Answer
    dialog: its text, its choices and the box for an answer of your own. Each
    is shown before its control and is its name (#701): short, as the
    question has its own box, with a number only when there are several."""
    typed = "Your own answer" if options else "Your answer"
    if total < 2:
        return "Question", "Choices", typed
    return (f"Question {number}", f"Choices for question {number}",
            f"{typed} to question {number}")


class MuseApprovalDialog(wx.Dialog):
    """Review native permissions or answer Muse questions without guessing consent."""

    def __init__(self, parent, title, summary, details, kind, *, choices=None, questions=(),
                 heading=""):
        question = kind == "question"
        # A request's own heading says what it would do and with which tool
        # (providers.muse.request_heading, #701); not "wants to run" for all.
        heading = heading or {"question": "Muse Code asks"}.get(kind, "Muse Code asks permission")
        size = dialog_size(parent, 660, 520)
        super().__init__(parent, title=f"{'Question' if question else 'Permission'}: {title}",
                         size=size, style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.decision = None
        self.answers = None
        self.answer_controls = []
        self.question_texts = []  # each question's text box, in order
        self._questions = tuple(questions)
        outer = wx.BoxSizer(wx.VERTICAL)
        body = wx.ScrolledWindow(self, style=wx.VSCROLL)
        body.SetScrollRate(0, 12)
        content = wx.BoxSizer(wx.VERTICAL)
        # Wrapped to the dialog, as a tool's name in it can be long (#701):
        # to the width it's made at, which GTK and macOS may not report yet,
        # and again whenever its size changes.
        self._heading_label = f"{heading}:"
        self.heading = wx.StaticText(body)
        self._wrap_heading(size.width)
        self.Bind(wx.EVT_SIZE, self._on_resize)
        content.Add(self.heading, 0, wx.ALL, 10)
        self.summary = wx.TextCtrl(body, value=summary,
                                   style=wx.TE_READONLY | wx.TE_RICH2 | wx.TE_MULTILINE)
        self.summary.SetMinSize(dip(self, -1, 65))
        # Named by the heading it sits under: on Linux, Orca reads that label,
        # not a name of its own (#701), so every screen reader says the same.
        set_accessible_name(self.summary, heading)
        content.Add(self.summary, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        if details:
            content.Add(wx.StaticText(body, label="&Details"), 0, wx.LEFT | wx.RIGHT, 10)
            self.details = wx.TextCtrl(body, value=details,
                                       style=wx.TE_READONLY | wx.TE_RICH2 | wx.TE_MULTILINE)
            self.details.SetMinSize(dip(self, -1, 80))
            set_accessible_name(self.details, "Details")
            content.Add(self.details, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        from ..providers.muse import shown as muse_shown
        self._body, self._drop_downs, self._last_focus = body, {}, None

        def labelled(label):
            shown_label = wx.StaticText(body, label=label)
            content.Add(shown_label, 0, wx.LEFT | wx.RIGHT, 10)
            return shown_label
        for number, prompt in enumerate(self._questions, start=1):
            options = prompt.get("options", ())
            question_label, choices_label, typed_label = muse_answer_labels(
                number, len(self._questions), bool(options))
            labelled(question_label)
            # Shown escaped: it comes from the model (#701). Answers use the
            # options by position, so their labels go back as they came.
            question_text = wx.TextCtrl(body, value=muse_shown(prompt["question"]),
                style=wx.TE_READONLY | wx.TE_RICH2 | wx.TE_MULTILINE)
            question_text.SetMinSize(dip(self, -1, 60))
            set_accessible_name(question_text, question_label)
            self.question_texts.append(question_text)
            content.Add(question_text, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
            shown = [muse_shown(option["label"] + (" - " + option["description"]
                                if option.get("description") else "")) for option in options]
            multiple = prompt.get("selection", {}).get("mode") == "multiple"
            pick = None
            if shown:
                pick_label = labelled(choices_label)
                if multiple:
                    # The filter dialog's checked list: wx's CheckListBox
                    # doesn't tell a screen reader on Windows its rows can be
                    # checked, and on a Mac ignores Space (_on_key) (#701).
                    from types import SimpleNamespace
                    from .filter_dialog import CheckedList
                    pick = CheckedList(body, choices_label,
                                       [SimpleNamespace(id=str(index), name=text)
                                        for index, text in enumerate(shown)],
                                       [False] * len(shown), lambda: None,
                                       # No wider than the body, which scrolls only up
                                       # and down: a row is an option and its description.
                                       max_width=size.width - self.FromDIP(60))
                    control = pick.control
                else:
                    pick = control = wx.Choice(body, choices=shown)
                    pick.SetSelection(wx.NOT_FOUND)
                    self._drop_downs[pick] = pick_label
                    set_accessible_name(pick, choices_label)
                content.Add(control, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
            labelled(typed_label)
            # No SetMaxLength: GTK's multi-line box has none (it asserts, so
            # the dialog never opened on Linux), and on Windows it silently
            # drops the end of a paste. Send Answers says it's too long.
            text = wx.TextCtrl(body, style=ANSWER_BOX_STYLE)
            set_accessible_name(text, typed_label)
            content.Add(text, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
            self.answer_controls.append((pick, text))
        body.SetSizer(content)
        outer.Add(body, 1, wx.EXPAND)
        buttons = wx.WrapSizer(wx.HORIZONTAL)
        self.choice_buttons = []
        if question:
            self.allow_button = wx.Button(self, wx.ID_ANY, "&Send Answers")
            self.deny_button = wx.Button(self, wx.ID_ANY, "Cancel &Question")
            self.allow_button.Enable(bool(self._questions))
            self.allow_button.Bind(wx.EVT_BUTTON, self._send_answers)
            self.deny_button.Bind(wx.EVT_BUTTON, lambda _event: self._end("deny"))
            self.choice_buttons.extend((self.allow_button, self.deny_button))
        else:
            for choice in choices or ():
                button = wx.Button(self, wx.ID_ANY, choice["label"])
                button.Bind(wx.EVT_BUTTON, lambda _event, value=choice["choiceId"]: self._end(value))
                self.choice_buttons.append(button)
            if choices is None:
                # Synthetic probes and older callers use the narrow once/deny form.
                self.allow_button = wx.Button(self, wx.ID_ANY, "Allow &Once")
                self.deny_button = wx.Button(self, wx.ID_ANY, "&Deny")
                self.allow_button.Bind(wx.EVT_BUTTON, lambda _event: self._end("allow"))
                self.deny_button.Bind(wx.EVT_BUTTON, lambda _event: self._end("deny"))
                self.choice_buttons.extend((self.allow_button, self.deny_button))
            elif not choices:
                content.Add(wx.StaticText(body, label=
                    "No decision supported by The Chat Place is available. "
                    "Leave this pending or stop the turn."), 0, wx.ALL, 10)
        for button in self.choice_buttons:
            buttons.Add(button, 0, wx.RIGHT | wx.BOTTOM, 8)
        self.cancel_button = wx.Button(self, wx.ID_CANCEL, "Not &Yet")
        buttons.Add(self.cancel_button, 0, wx.BOTTOM, 8)
        outer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 10)
        self.SetSizer(outer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.Bind(wx.EVT_IDLE, self._show_focused_drop_down)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        wx.CallAfter(self.summary.SetFocus)

    def _on_key(self, event):
        """Space ticks or clears a choice of a question with several answers
        on a Mac, where wx's list doesn't take it, as in the filter dialog
        (#701). Windows' and GTK's lists take it themselves. Ctrl+Enter sends
        a question's answers, as in the reply box and Claude's questions
        (Kelly's December 30 review); Enter alone is a new line in Your own
        answer. A permission request has no such key: its buttons choose."""
        if (self._questions and event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
                and event.ControlDown() and not event.AltDown()):
            self._send_answers(None)
            return
        if (wx.Platform == "__WXMAC__" and event.GetKeyCode() == wx.WXK_SPACE
                and not event.HasAnyModifiers()):
            focus = wx.Window.FindFocus()
            checked = next((pick for pick, _text in self.answer_controls
                            if getattr(pick, "control", None) is focus), None)
            if checked is not None:
                if mac_a11y.key_is_repeating():
                    return  # held down: once per press, as a native box changes
                if checked.toggle_selected():
                    return
        event.Skip()

    def _show_focused_drop_down(self, event):
        """Scroll a drop-down that has just got the focus into view, with its
        label. wx does it for every control on Windows and a Mac; on Linux GTK
        sends wx no focus event for a drop-down, so it stayed out of sight
        (#701). Once for each arrival, so the mouse wheel still works."""
        event.Skip()
        focused = wx.Window.FindFocus()
        if focused is self._last_focus:
            return
        self._last_focus = focused
        label = self._drop_downs.get(focused)
        if label is None:
            return
        top = label.GetPosition().y
        bottom = focused.GetPosition().y + focused.GetSize().height
        below = bottom - self._body.GetClientSize().height
        move = top if top < 0 else max(0, below)
        if move:
            unit = self._body.GetScrollPixelsPerUnit()[1]
            units = move // unit if move < 0 else -(-move // unit)  # past it, not short of it
            self._body.Scroll(-1, self._body.GetViewStart()[1] + units)

    def _wrap_heading(self, width):
        """Wrap the heading to a dialog ``width`` wide, less its margins, the
        scroll bar and the frame: from its whole text each time, so a wider
        dialog unwraps it too (#701)."""
        # Our own wrap, as wx's breaks only at spaces and a tool's name is
        # one long word; measured in the heading's own font. As plain text:
        # an "&" in a tool's name isn't a shortcut marker.
        from ..ui_text import wrap_to_width
        self.heading.SetLabelText(wrap_to_width(
            self._heading_label, max(200, width - self.FromDIP(60)),
            lambda part: self.heading.GetTextExtent(part).width))

    def _on_resize(self, event):
        event.Skip()  # the sizers lay it out after, with the new wrap
        width = event.GetSize().width
        if width > 0:  # a size not known yet leaves the wrap as it is
            self._wrap_heading(width)

    def _send_answers(self, _event):
        answers = []
        for prompt, (pick, text) in zip(self._questions, self.answer_controls):
            answer = {"questionId": prompt["id"]}
            typed = text.GetValue().strip()
            if len(typed) > MUSE_ANSWER_MAX:
                wx.MessageBox(f"A typed answer can be at most {MUSE_ANSWER_MAX} characters; "
                              f"this one has {len(typed)}. Shorten it, or choose an option.",
                              self.GetTitle(), wx.OK | wx.ICON_INFORMATION, self)
                text.SetFocus()
                return
            multiple = prompt.get("selection", {}).get("mode") == "multiple" and pick is not None
            selected = ([index for index in range(len(pick.items)) if pick.is_checked(index)]
                        if multiple else [])
            chosen = (bool(selected) if multiple
                      else pick is not None and pick.GetSelection() != wx.NOT_FOUND)
            if typed and chosen:
                # Muse Code takes a note with a chosen option, so both go:
                # neither the choice nor what's typed is dropped (#701).
                answer["note"] = typed
            if typed and not chosen:
                answer["freeText"] = typed
            elif multiple:
                limits = prompt["selection"]
                minimum, maximum = limits.get("minSelections", 1), limits.get("maxSelections", len(prompt["options"]))
                if not minimum <= len(selected) <= maximum:
                    wx.MessageBox(f"Choose between {minimum} and {maximum} options, or type an answer.",
                                  self.GetTitle(), wx.OK | wx.ICON_INFORMATION, self)
                    pick.control.SetFocus()
                    return
                answer["selectedLabels"] = [prompt["options"][index]["label"] for index in selected]
            elif pick is not None and pick.GetSelection() != wx.NOT_FOUND:
                answer["selectedLabel"] = prompt["options"][pick.GetSelection()]["label"]
            else:
                wx.MessageBox("Answer each question before sending. Not Yet leaves it waiting.",
                              self.GetTitle(), wx.OK | wx.ICON_INFORMATION, self)
                (pick or text).SetFocus()
                return
            answers.append(answer)
        self.answers = answers
        self._end("answer")

    def _end(self, decision):
        self.decision = decision
        self.EndModal(wx.ID_OK)


class UpdateInstalledDialog(wx.Dialog):
    """The first start after an update (#141), as QuickMail's: says which
    version is now running, offers its release notes, and closes.

    The message is the dialog's text, which JAWS and NVDA read when it
    opens. Focus starts on See What's New, whose label names the version
    too, so VoiceOver (which reads the window title and the focused
    control, not the text beside it) hears the whole of it. See What's New
    opens the notes in the browser and closes the dialog; Close or Escape
    just closes it."""

    TITLE = "The Chat Place Update Installed"

    def __init__(self, parent, version: str, open_notes):
        super().__init__(parent, title=self.TITLE)
        self._open_notes = open_notes
        sizer = wx.BoxSizer(wx.VERTICAL)
        self.message = wx.StaticText(self, label=f"The Chat Place was updated to {version}.")
        sizer.Add(self.message, 0, wx.ALL, 16)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.whats_new = wx.Button(self, label=f"See &what's new in {version}")
        set_accessible_name(self.whats_new, f"See what's new in {version}")
        row.Add(self.whats_new, 0, wx.RIGHT, 8)
        self.close_button = wx.Button(self, wx.ID_CANCEL, "&Close")
        row.Add(self.close_button, 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM, 16)
        self.SetSizerAndFit(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.whats_new.Bind(wx.EVT_BUTTON, lambda e: self.see_whats_new())
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        self.CentreOnParent()
        self.whats_new.SetFocus()
        wx.CallAfter(self._focus_first)

    def _focus_first(self):
        if self:
            self.whats_new.SetFocus()

    def _on_char_hook(self, event):
        if press_focused_button_on_a_mac(event):
            return
        event.Skip()

    def see_whats_new(self):
        # The caller's open_notes reports its own failures, so this always
        # gets back to the app.
        self._open_notes()
        if self.IsModal():
            self.EndModal(wx.ID_OK)
        else:
            self.Hide()


# -- a message as a formatted page (#190) -----------------------------------------------

#: EndModal code for "Read as Plain Text": the caller opens MessageDialog.
ID_PLAIN_TEXT = wx.NewIdRef()

#: Escape is pressed inside the page, where wx never sees it, so a script
#: added to the page posts it back. Added with AddUserScript, which runs
#: whatever the page's Content-Security-Policy says. Edge reaches the "hub"
#: handler as window.hub, WebKit as window.webkit.messageHandlers.hub (#119).
#: P is matched by its key code: on a Mac, Option+P types "π".
_KEY_RELAY = """
document.addEventListener('keydown', function (e) {
  var hub = (window.webkit && window.webkit.messageHandlers &&
             window.webkit.messageHandlers.hub) || window.hub;
  if (!hub) { return; }
  if (e.key === 'Escape') { e.preventDefault(); hub.postMessage('escape'); }
  else if (e.altKey && e.code === 'KeyP') {
    e.preventDefault(); hub.postMessage('plain'); }
}, true);
"""

#: Linux: WebKitGTK puts the focus on its own widget, not in the page, and
#: Orca then has nowhere to start reading. Focusing the message's first
#: element (a heading, a paragraph) puts Orca in the page, in browse mode,
#: with its caret on the first line. Focusing the page's main element
#: instead left Orca's caret after the last line.
_FOCUS_PAGE = """
document.addEventListener('DOMContentLoaded', function () {
  var main = document.querySelector('main') || document.body;
  var first = main.firstElementChild || main;
  first.setAttribute('tabindex', '-1');
  first.focus();
  window.getSelection().collapse(first, 0);
});
"""


def _webview_backend():
    """The engine for the formatted page: Edge WebView2 on Windows, the
    system's WebKit on a Mac (#119), and on Linux WebKitGTK, which Orca reads
    like a web page in a browser."""
    import wx.html2
    if sys.platform == "win32":
        return wx.html2.WebViewBackendEdge
    return wx.html2.WebViewBackendWebKit


def whole_chat_page_path():
    """Where a whole chat too long to pass to WebView2 goes while it's open."""
    from .. import platform_paths
    return platform_paths.app_data_dir() / platform_paths.WHOLE_CHAT_PAGE_FILE


def remove_whole_chat_page() -> None:
    """A page left by a run that ended before closing it: it holds a chat."""
    try:
        whole_chat_page_path().unlink()
    except OSError:
        pass


#: Set once a formatted page died in this run (#693). WebView2 157 crashed its
#: browser process again and again on Kelly's ARM64 PC (msedge.dll+0xe5e3dc),
#: and every page shown after that was blank, with Escape (relayed by the
#: page's own script) doing nothing. Pages open as plain text from then on.
_FORMATTED_BROKEN = False
#: How long a page may take to show its first sign of life (navigation
#: committed, a heartbeat, or loaded) before it's taken as dead, and how long
#: it then has to finish: a whole long chat is a big file to read in.
FORMATTED_START_TIMEOUT_MS = 10000
FORMATTED_NAVIGATED_TIMEOUT_MS = 30000
#: The page says it's alive this often (_HEARTBEAT), and is taken as dead
#: after this long without a word while its window is active. A crashed
#: browser carries no messages, so the heartbeat stops with it. Generous:
#: the heartbeat runs on the page's main thread, which also builds what a
#: screen reader reads, and a long chat on a slow PC can keep it busy for a
#: while. One false alarm turns formatted pages off until restart (#693
#: second-opinion review).
FORMATTED_HEARTBEAT_MS = 2000
FORMATTED_SILENCE_MS = 30000
#: Said once, when that happens, after the plain text has opened.
FORMATTED_BROKEN_TEXT = ("The formatted view stopped working. Showing plain text until you "
                         "restart The Chat Place.")

#: The page's heartbeat (#693), through the same "hub" handler as the keys.
_HEARTBEAT = """
(function () {
  function hub() {
    return (window.webkit && window.webkit.messageHandlers &&
            window.webkit.messageHandlers.hub) || window.hub;
  }
  function beat(word) { var h = hub(); if (h) { h.postMessage(word); } }
  document.addEventListener('DOMContentLoaded', function () { beat('alive'); });
  setInterval(function () { beat('alive'); }, %d);
})();
""" % FORMATTED_HEARTBEAT_MS


def formatted_view_broken() -> bool:
    return _FORMATTED_BROKEN


def formatted_view_available() -> bool:
    """Whether this computer's web view (Edge WebView2 on Windows, WebKit on
    a Mac, WebKitGTK on Linux) can show the formatted page."""
    if _FORMATTED_BROKEN:
        return False
    try:
        import wx.html2
        return bool(wx.html2.WebView.IsBackendAvailable(_webview_backend()))
    except Exception:  # noqa: BLE001 - no html2, no runtime: plain text
        return False


def _prepare_webview_data_folder() -> None:
    """WebView2 keeps a profile folder. Its default is beside the program,
    which for an installed copy is the folder Velopack replaces on update, and
    for a source run may be Python's own folder. Put it in local app data
    instead, before the first WebView is made. Windows only: a Mac's WebKit
    keeps no such folder.

    Linux: WebKitGTK's DMA-BUF renderer draws a blank page with some
    graphics drivers (seen on ARM boards and in virtual machines); a page of
    text loses nothing without it."""
    if sys.platform.startswith("linux"):
        os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")
        return
    if sys.platform != "win32" or os.environ.get("WEBVIEW2_USER_DATA_FOLDER"):
        return
    local = os.environ.get("LOCALAPPDATA")
    if local:
        os.environ["WEBVIEW2_USER_DATA_FOLDER"] = os.path.join(local, "TheChatPlace WebView2")


class FormattedMessageDialog(wx.Dialog):
    """One message as a web page: the screen reader's browse mode moves by
    heading, table, list and code block. Escape closes it; Read as Plain Text
    (Alt+P; Option+P on a Mac) switches to the text box, to read by character.

    Raises RuntimeError if the WebView can't be made; the caller falls back to
    MessageDialog.
    """

    def __init__(self, parent, title: str, page_html: str, start_at: str = "",
                 reusable: bool = False):
        """``start_at``: the heading to open on (``export.message_anchor``).
        ``reusable``: kept by ``show_formatted_page`` and loaded again for each
        message (#693), so its heading is found on loading, not by a script
        fixed into the page."""
        import wx.html2
        from .. import platform_paths
        self._start_at = start_at
        self._reusable = reusable
        self._page_file = None
        super().__init__(parent, title=title, size=dialog_size(parent, 820, 620),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        _prepare_webview_data_folder()
        self._open_url = platform_paths.open_url
        self._loaded = False
        #: The page never loaded, or stopped beating (#693): the caller shows
        #: the message as plain text, and says why, once.
        self.failed = False
        self._beats = False  # the heartbeat script went in
        self._watchdog = None
        # The watchdog's state, set on every platform: the page's events
        # touch it even where nothing watches (Mac and Linux, #693).
        import time
        self._clock = time.monotonic
        self._heard = False
        self._deadline = 0.0
        self._last_tick = 0.0
        self._focus_on_show = False  # loaded while still hidden (#693)
        self._parked = False  # hidden between messages, holding PARKED_PAGE
        self.app_link = None  # a thechatplace:// link chosen in the page (#144)
        try:
            self.view = wx.html2.WebView.New(self, backend=_webview_backend())
        except Exception as exc:  # noqa: BLE001
            self.Destroy()
            raise RuntimeError(f"Couldn't show the formatted page: {exc}") from exc
        if sys.platform == "win32":
            # wx titles the web view's own window "wxWebView", and screen
            # readers said it on the way into the page every time (#693).
            self.view.SetLabel("")
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.view, 1, wx.EXPAND | wx.ALL, 4)
        row = wx.BoxSizer(wx.HORIZONTAL)
        plain = wx.Button(self, ID_PLAIN_TEXT, "Read as &Plain Text")
        row.Add(plain, 0, wx.RIGHT, 6)
        close = wx.Button(self, wx.ID_CANCEL, "&Close")
        row.Add(close, 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        plain.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(ID_PLAIN_TEXT))
        #: The kept page's own modal loop (#693), while it runs; see run_kept.
        self._own_loop = None
        self._own_result = wx.ID_CANCEL
        if reusable:
            # Run by run_kept, not wx's ShowModal: every way out ends it here.
            close.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_CANCEL))
            self.Bind(wx.EVT_CLOSE, self._on_close_kept)
            self.Bind(wx.EVT_CHAR_HOOK, self._on_key_kept)
        if wx.Platform == "__WXMAC__":
            # A Mac button has no Alt mnemonic, so Option+P works from the
            # buttons too, and Command+W closes, as in any Mac window (#119).
            close_id = wx.NewIdRef()
            self.SetAcceleratorTable(wx.AcceleratorTable([
                (wx.ACCEL_ALT, ord("P"), ID_PLAIN_TEXT),
                (wx.ACCEL_CTRL, ord("W"), close_id),
            ]))
            self.Bind(wx.EVT_MENU, lambda e: self.EndModal(ID_PLAIN_TEXT), id=ID_PLAIN_TEXT)
            self.Bind(wx.EVT_MENU, lambda e: self.EndModal(wx.ID_CANCEL), id=close_id)
        try:
            self.view.EnableAccessToDevTools(False)
            self.view.AddScriptMessageHandler("hub")
            self.view.AddUserScript(_KEY_RELAY)
            from ..rendering import go_to_script
            start_script = go_to_script(start_at)
            if start_script and not reusable:
                # A reused page (Windows) finds its heading on loading instead:
                # a user script stays for every later page.
                # As well as on loading, below: WebKit may refuse RunScript's eval
                # under the page's rules, and this needs none. RunScript was seen
                # working on WebView2; Mac and Linux haven't been run.
                self.view.AddUserScript("document.addEventListener('DOMContentLoaded',"
                                        f"function(){{{start_script}}});")
            if wx.Platform == "__WXGTK__":
                self.view.AddUserScript(_FOCUS_PAGE)
            if _watch_pages():
                # Last, so a page that beats has its other scripts too (#693).
                self.view.AddUserScript(_HEARTBEAT)
                self._beats = True
        except Exception:  # noqa: BLE001 - Escape still works from the buttons
            pass
        self.view.Bind(wx.html2.EVT_WEBVIEW_SCRIPT_MESSAGE_RECEIVED, self._on_script_message)
        self.view.Bind(wx.html2.EVT_WEBVIEW_NAVIGATING, self._on_navigating)
        self.view.Bind(wx.html2.EVT_WEBVIEW_NEWWINDOW, self._on_new_window)
        self.view.Bind(wx.html2.EVT_WEBVIEW_LOADED, self._on_loaded)
        self.view.Bind(wx.html2.EVT_WEBVIEW_ERROR, self._on_error)
        self.view.Bind(wx.html2.EVT_WEBVIEW_NAVIGATED, self._on_navigated)
        if reusable:
            # Gone with this window, however it goes, so a loop never outlives it.
            self.Bind(wx.EVT_WINDOW_DESTROY, self._on_destroy_kept)
        self._load(page_html)
        # A dead web view never loads, or stops beating, and is a blank page
        # in which Escape does nothing (#693). The watchdog gives it up.
        # Windows only, where WebView2 crashed; Mac and Linux are as before.
        if _watch_pages():
            self._start_watchdog()

    # -- is the page alive? (#693) ------------------------------------------------

    def _start_watchdog(self, clock=None):
        """Watch the page from now: it has FORMATTED_START_TIMEOUT_MS to show
        a sign of life, then must keep beating while its window is active."""
        import time
        self._clock = clock or time.monotonic
        if self._watchdog is None:
            self._watchdog = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, lambda e: self._tick(), self._watchdog)
        self._heard = False
        self._deadline = self._clock() + FORMATTED_START_TIMEOUT_MS / 1000
        self._last_tick = self._clock()
        self._watchdog.Start(1000)

    def reload(self, title: str, page_html: str, start_at: str = ""):
        """The next message in this same window and web view (#693): its
        web view is never closed during the run, because closing one is what
        crashed WebView2 157 on Kelly's PCs. Raises RuntimeError, leaving
        the page parked and whole, if the message can't be loaded."""
        self._drop_page_file()
        self._start_at = start_at
        self._loaded = False
        self._focus_on_show = False
        self.failed = False
        self.app_link = None
        self.SetTitle(title)
        self._parked = False
        try:
            self._load(page_html, first=False)
        except RuntimeError:
            self.park()
            raise
        if _watch_pages():
            self._start_watchdog(getattr(self, "_clock", None))

    def park(self):
        """Hidden between messages (#693): an empty page in place of the last
        message, so none of it is read or shown when the window opens again,
        nothing from it is counted for the next one, and a whole chat's file
        goes now rather than at the next start."""
        self.stop_watching()
        self._drop_page_file()
        self._parked = True
        self._loaded = False
        try:
            self.view.SetPage(PARKED_PAGE, "")
        except Exception:  # noqa: BLE001 - the next reload replaces it anyway
            pass

    def _from_parked_page(self) -> bool:
        """Whether an event is the parked page's, not the message's: while
        parked, or while the parked page is still the one showing."""
        if getattr(self, "_parked", False):
            return True
        try:
            return self.view.GetCurrentTitle() == PARKED_TITLE
        except Exception:  # noqa: BLE001
            return False

    # -- the kept page's own modal loop (#693) -------------------------------------
    #
    # wx's ShowModal ended at once (2 ms, return code unchanged) every time
    # the kept page was shown again on Kelly's PCs, so the page runs a loop of
    # its own: the rest of The Chat Place disabled while it's open, as a modal
    # dialog's would be, and Escape, Close, Alt+F4 and Read as Plain Text all
    # ending it through EndModal below.
    #
    # The loop is told to end with ScheduleExit, never Exit: wx refuses Exit
    # (an assertion) on a loop that isn't the one running, and another may be
    # running above this one, a dialog of ours opened over the page (a
    # permission request, from CallAfter). The watchdog giving up a dead page
    # then left it open, with every other window disabled. Told this way, the
    # page closes as soon as the dialog over it does (#870's review).

    def run_kept(self, came_from=None) -> int:
        """Show the page and wait until it's closed; the result, as ShowModal's.
        A parked page (nothing loaded into it) is never shown: it would be
        a blank window. ``came_from``: the control to go back to afterwards,
        taken before the page was loaded (show_formatted_page): the page's
        owner is the main window, which may be disabled behind a dialog (the
        Plan, a subagent's conversation), and Windows activates only an
        enabled owner."""
        self._own_result = wx.ID_CANCEL
        if self._parked or self._own_loop is not None:
            return wx.ID_CANCEL
        if came_from is None:
            came_from = wx.Window.FindFocus()
        try:
            if came_from and wx.GetTopLevelParent(came_from) is self:
                came_from = None  # never back into this page once it's hidden
        except Exception:  # noqa: BLE001
            came_from = None
        disabler = wx.WindowDisabler(self)
        try:
            self.Show()
            self.Raise()
            if self._focus_on_show:
                # It loaded while hidden: into it now that it can be read.
                self._focus_on_show = False
                wx.CallAfter(lambda: self and self.IsModal() and self._into_page())
            loop = wx.GUIEventLoop()
            self._own_loop = loop
            loop.Run()
        finally:
            self._own_loop = None
            del disabler
            if self:
                self.Hide()
            _return_to(came_from)
        return self._own_result

    def _on_destroy_kept(self, event):
        event.Skip()
        if event.GetEventObject() is self and self._own_loop is not None:
            self._own_loop.ScheduleExit()

    def IsModal(self):
        if getattr(self, "_own_loop", None) is not None:
            return True
        return super().IsModal()

    def EndModal(self, retCode):
        loop = getattr(self, "_own_loop", None)
        if loop is not None:
            self._own_result = retCode
            loop.ScheduleExit()
            return
        if super().IsModal():
            super().EndModal(retCode)

    def _on_close_kept(self, event):
        # Alt+F4 or the title bar: hidden like Close, never destroyed (the
        # main window takes it at exit).
        if event.CanVeto():
            event.Veto()
        self.EndModal(wx.ID_CANCEL)

    def _on_key_kept(self, event):
        if event.GetKeyCode() == wx.WXK_ESCAPE and self._own_loop is not None:
            self.EndModal(wx.ID_CANCEL)
            return
        event.Skip()

    def stop_watching(self):
        """Hidden between messages: nothing to watch until the next one."""
        if self._watchdog is not None:
            self._watchdog.Stop()

    def _drop_page_file(self):
        if self._page_file is not None:
            try:
                self._page_file.unlink()
            except OSError:
                pass  # the next run removes it
            self._page_file = None

    def _on_navigated(self, _event):
        # Committed: a big page now has longer to finish reading in.
        if self._from_parked_page():
            return
        if not self._heard and not self._loaded:
            self._deadline = max(self._deadline,
                                 self._clock() + FORMATTED_NAVIGATED_TIMEOUT_MS / 1000)

    def _heard_from_page(self):
        self._heard = True
        silence = self._clock() + FORMATTED_SILENCE_MS / 1000
        if self._loaded:
            self._deadline = silence
        else:
            # Still reading in: a first beat on DOMContentLoaded mustn't cut a
            # big page's time to finish (a long chat, a slow PC, a screen
            # reader building its view of the page).
            self._deadline = max(self._deadline, silence)

    def _tick(self):
        if not self or self.IsBeingDeleted() or self.failed or self._parked:
            return
        now = self._clock()
        last, self._last_tick = getattr(self, "_last_tick", now), now
        if now - last > 3:
            # Ticks a second apart came far apart: the PC slept, or was too
            # busy to run them. The page hasn't had its chance to speak.
            self._deadline = max(self._deadline, now + FORMATTED_SILENCE_MS / 1000)
            return
        if self._loaded and not self._beats:
            return  # no heartbeat script could be added: nothing to listen for
        if self._heard and not self.IsActive():
            # Not in front: the page's timers may be slowed, so only an
            # active window's silence counts.
            self._deadline = now + FORMATTED_SILENCE_MS / 1000
            return
        if now > self._deadline:
            self._give_up()

    def _check_loaded(self):
        """For the tests: as if the watchdog's time had run out."""
        if self and not self.IsBeingDeleted() and not self._loaded:
            self._give_up()

    def _load(self, page_html: str, first: bool = True):
        from ..rendering import needs_page_file, page_file_bytes
        if sys.platform == "win32" and needs_page_file(page_html):
            # WebView2's limit for a page passed in. The file holds the chat, so
            # it's in the app's own folder and goes when the page does.
            path = whole_chat_page_path()
            try:
                path.write_bytes(page_file_bytes(page_html))
            except OSError as exc:
                # Passed in, it would be a blank page where Escape doesn't work.
                # A kept page is left whole, hidden, to go with the main
                # window: destroying its web view is the crash it's kept to
                # avoid (#693).
                if first and not self._reusable:
                    self.Destroy()
                raise RuntimeError("Couldn't show the formatted page: "
                                   f"{exc.strerror or exc}") from exc
            self._page_file = path
            self.view.LoadURL(path.as_uri())
            return
        self.view.SetPage(page_html, "")

    def _on_error(self, event):
        """Only a failure of the page itself: not a link (vetoed anyway), and
        not the first about:blank being replaced by the page, which engines
        report as a cancelled navigation."""
        import wx.html2
        if (self._loaded or event is None or self._from_parked_page()
                or not _watch_pages()):
            return
        if event.GetInt() == wx.html2.WEBVIEW_NAV_ERR_USER_CANCELLED:
            return
        url = event.GetURL() or ""
        page = self._page_file.as_uri() if self._page_file is not None else ""
        if url in ("", "about:blank", page) or (page and url.rstrip("/") == page):
            self._give_up()

    def _give_up(self):
        """The web view couldn't show the page (#693): plain text instead,
        here and for the rest of this run."""
        global _FORMATTED_BROKEN
        _FORMATTED_BROKEN = True
        if self.failed:
            return
        self.failed = True
        if self.IsModal():
            self.EndModal(ID_PLAIN_TEXT)
        else:
            wx.CallAfter(lambda: self and self.IsModal() and self.EndModal(ID_PLAIN_TEXT))

    def Destroy(self):
        watchdog = getattr(self, "_watchdog", None)
        if watchdog is not None:
            watchdog.Stop()
        self._drop_page_file()
        # A window is destroyed later, at idle time, which a running loop of
        # its own may never reach: end the loop now (#693). Destroyed with its
        # parent instead, EVT_WINDOW_DESTROY ends it (_on_destroy_kept).
        loop = getattr(self, "_own_loop", None)
        if loop is not None:
            loop.ScheduleExit()
        return super().Destroy()

    def _on_loaded(self, _event):
        if not self or self.IsBeingDeleted():
            return  # the page file couldn't be written, and the view's still finishing
        if self._from_parked_page():
            # The hidden page's own load, or one closed before it loaded. A
            # message that loads before its window shows still counts (#693).
            return
        if not self._loaded:
            self._loaded = True
            self._heard_from_page()
            if not self.IsShown():
                # Loaded before its window showed (a short message in a
                # running web view): focusing a hidden window would take
                # focus off the list into nothing. run_kept does it on showing.
                self._focus_on_show = True
                return
            self._into_page()

    def _into_page(self):
        """Into the page, so the screen reader starts reading it, at the
        heading it opens on."""
        self.view.SetFocus()
        gtk_a11y.focus_web_view(self.view)  # Linux: past wx's wrapper, into the page
        from ..rendering import go_to_script
        script = go_to_script(self._start_at)
        # Windows only: wx waits for its answer, and WebKit may never give one
        # under the page's rules. The user script does it there.
        if script and sys.platform == "win32":
            try:
                self.view.RunScript(script)
            except Exception:  # noqa: BLE001 - it's still open, at the top
                pass

    def _on_script_message(self, event):
        message = event.GetString()
        if self._from_parked_page():
            return  # the hidden page's, or the last message's: not this one's
        # Any word from the page shows its browser is still alive (#693).
        self._heard_from_page()
        if message == "alive":
            return
        if message == "escape":
            wx.CallAfter(self.EndModal, wx.ID_CANCEL)
        elif message == "plain":
            wx.CallAfter(self.EndModal, ID_PLAIN_TEXT)

    def _on_navigating(self, event):
        url = event.GetURL()
        if not self._loaded and _is_the_page_itself(url, self._page_file):
            return  # the page itself. A long one can be followed from before it's all in.
        # A link: never in here. http, https and mailto go to the browser.
        event.Veto()
        self._follow(event.GetURL())

    def _on_new_window(self, event):
        self._follow(event.GetURL())

    def _follow(self, url: str):
        """A link to a session (#144) closes the page and is opened by the
        window itself (``app_link``), never handed to the shell, which would
        only start The Chat Place again."""
        from ..links import is_app_link
        from ..local_files import local_path
        from .. import platform_paths
        if local_path(url):
            try:
                platform_paths.open_local_file(url)
            except (OSError, ValueError) as exc:
                wx.MessageBox(f"Couldn't open the file: {exc}\n\n"
                              f"Close this view, then use Links ({key_name(your_key('Ctrl+L'))}) "
                              "for file actions and Copy.", self.GetTitle(),
                              wx.OK | wx.ICON_INFORMATION, self)
        elif is_app_link(url):
            self.app_link = url
            wx.CallAfter(self.EndModal, wx.ID_CANCEL)
        elif url.lower().startswith(("http:", "https:", "mailto:")):
            self._open_url(url)


#: The one formatted page kept for the run on Windows (#693), or None.
_SHARED_PAGE = None


#: What the kept page holds while hidden (#693): nothing to read, and a
#: title that marks its events as not the next message's.
PARKED_TITLE = "The Chat Place, nothing open"
PARKED_PAGE = f"<html><head><title>{PARKED_TITLE}</title></head><body></body></html>"


def _is_the_page_itself(url: str, page_file) -> bool:
    """Whether a navigation before the page has loaded is the page loading,
    not a link. WebView2 loads a page passed in (SetPage) as a
    ``data:text/html`` address, not about:blank (seen on WebView2 157), and
    turning that away left every short message blank (#697 review). A long
    chat loads from its page file; any other file: address is a link (#253)."""
    if url == "about:blank" or url.startswith("data:text/html"):
        return True
    return page_file is not None and url == page_file.as_uri()


def _reuse_pages() -> bool:
    """Windows only: there, destroying a WebView2 crashed its browser while
    JAWS ran (WebView2 157; Kelly's x64 and ARM64 PCs), and on ARM64 left
    every later page blank. Kept open and loaded again, a page closed only as
    The Chat Place exits. Mac and Linux make a page per message, as before."""
    return sys.platform == "win32"


def _watch_pages() -> bool:
    """Whether a page is watched for a dead web view (#693): Windows only,
    where WebView2 crashed. Mac and Linux are left as they were."""
    return sys.platform == "win32"


#: A formatted page is being shown (#693), from loading to closing: another
#: request in that time (one run while waiting keys are let through) gets
#: plain text, never the kept page loaded over this one.
_PAGE_BUSY = False


def _return_to(window) -> None:
    """Back to the control you were on before the page opened, with its
    window in front."""
    try:
        if not window:
            return
        top = wx.GetTopLevelParent(window)
        if top and top.IsEnabled():
            top.Raise()
        window.SetFocus()
    except Exception:  # noqa: BLE001 - gone meanwhile: the caller moves focus anyway
        pass


def _let_waiting_keys_through() -> None:
    """Deliver keystrokes already waiting (#693) before a modal page opens."""
    try:
        wx.SafeYield(None, True)
    except Exception:  # noqa: BLE001 - nothing to deliver, or no event loop (tests)
        pass


def show_formatted_page(parent, title: str, page_html: str, start_at: str = "",
                        factory=None):
    """Show a formatted page modally and return (result, app_link, failed).
    ``factory``: what makes a page (FormattedMessageDialog unless a test
    passes its own). The real one is kept and reused on Windows (#693);
    anything else is made and destroyed each time. Raises RuntimeError if the
    page can't be made, as FormattedMessageDialog does."""
    global _PAGE_BUSY
    factory = factory or FormattedMessageDialog
    options = {"start_at": start_at} if start_at else {}
    if factory is not FormattedMessageDialog or not _reuse_pages():
        dialog = factory(parent, title, page_html, **options)
        try:
            result = dialog.ShowModal()
            return result, getattr(dialog, "app_link", None), getattr(dialog, "failed", False)
        finally:
            dialog.Destroy()
    # Owned by the main window, which lives the whole run: a page owned by a
    # dialog would be destroyed with it, and that is the crash to avoid.
    owner = wx.GetTopLevelParent(parent) if parent is not None else None
    while owner is not None and owner.GetParent() is not None:
        owner = wx.GetTopLevelParent(owner.GetParent())
    page = _SHARED_PAGE
    if _PAGE_BUSY or (page and not page.IsBeingDeleted() and page.IsModal()):
        # Already open, or opening: plain text this once. Never a second web
        # view, which would be destroyed after, and that is the crash.
        raise RuntimeError("The formatted page is already open")
    _PAGE_BUSY = True
    try:
        return _show_kept_page(page, owner, title, page_html, start_at)
    finally:
        _PAGE_BUSY = False


def _run_kept(page, came_from):
    run = getattr(page, "run_kept", None)
    return run(came_from) if run is not None else page.ShowModal()


def _show_kept_page(page, owner, title, page_html, start_at):
    global _SHARED_PAGE
    # Where you are now, before anything below can move focus: to go back to.
    try:
        came_from = wx.Window.FindFocus()
    except Exception:  # noqa: BLE001 - no app (tests): nowhere to go back to
        came_from = None
    if page and not page.IsBeingDeleted() and page.GetParent() is owner:
        page.reload(title, page_html, start_at)  # RuntimeError: plain text instead
    else:
        page = FormattedMessageDialog(owner, title, page_html, start_at, reusable=True)
        _SHARED_PAGE = page
    # The key that opened this (Enter in the messages list) still has its
    # character to come. Shown at once, a kept page took it on its Close
    # button and closed in 0 ms (Kelly's log, #693), so let it go to the
    # list first, and start the page with its web view focused, not Close.
    _let_waiting_keys_through()
    view = getattr(page, "view", None)
    if view is not None:
        wx.CallAfter(lambda: page and page.IsModal() and view.SetFocus())
    import time
    opened = time.monotonic()
    result = _run_kept(page, came_from)
    if (time.monotonic() - opened < 0.3 and result == wx.ID_CANCEL
            and not getattr(page, "_loaded", True) and not page.failed
            and page and not page.IsBeingDeleted()):
        # Closed before anything could happen: a stray key, not you. Once more.
        _let_waiting_keys_through()
        if view is not None:
            wx.CallAfter(lambda: page and page.IsModal() and view.SetFocus())
        result = _run_kept(page, came_from)
    link, failed = page.app_link, page.failed
    page.park()
    if failed:
        # Its web view died: never shown again this run (plain text from now
        # on). Not destroyed either; it goes with the main window.
        _SHARED_PAGE = None
    return result, link, failed


# -- Claude is waiting for an answer (#187, #188) ---------------------------------------
#
# Shared rules: Escape (Answer Later) closes without answering, so the turn
# keeps waiting and Ctrl+Shift+A comes back to it. Nothing refuses or approves
# by accident: Enter's default button is always the harmless choice.

ALLOW, ALLOW_SESSION, DENY = "allow", "session", "deny"
ID_ALLOW = wx.NewIdRef()
ID_ALLOW_SESSION = wx.NewIdRef()
ID_DENY = wx.NewIdRef()


def _fit_height(dialog, max_height: Optional[int] = None) -> None:
    """Make ``dialog`` the height its controls need, keeping its width: no
    band of empty space (#176: Settings and Question had them), and no
    controls cut off, up to ``max_height`` (the screen's height by
    default)."""
    dialog.Layout()
    width, height = dialog.GetSize()
    chrome = height - dialog.GetClientSize().height
    limit = max_height if max_height is not None else screen_area(dialog).height
    target = min(dialog.GetSizer().GetMinSize().height + chrome, limit)
    if target != height:
        dialog.SetSize((width, target))
        dialog.Layout()


def _fit_width(dialog) -> None:
    """Make ``dialog`` at least as wide as its controls need, up to the
    screen's width. A row of buttons that fits on Windows can need more
    room in another system's font (Prompts' seven, on Linux)."""
    dialog.Layout()
    width, height = dialog.GetSize()
    chrome = width - dialog.GetClientSize().width
    target = min(dialog.GetSizer().GetMinSize().width + chrome, screen_area(dialog).width)
    if target > width:
        dialog.SetSize((target, height))
        dialog.Layout()


def _check_box_glyph(window) -> int:
    """The room a check box's square and its gap take beside its label, at
    this screen's scaling: 22 pixels at 100%, 46 at 200% (#185)."""
    probe = wx.CheckBox(window, label="Ag")
    try:
        return probe.GetBestSize().width - probe.GetTextExtent("Ag").width
    finally:
        probe.Destroy()


def _wrapped(window, text: str, width: int) -> str:
    """``text`` with line breaks so no line is wider than ``width`` in
    ``window``'s font. For a control whose label can't wrap itself (a check
    box), where the breaks are part of the label (#176)."""
    from wx.lib.wordwrap import wordwrap
    dc = wx.ClientDC(window)
    dc.SetFont(window.GetFont())
    # Without the space wordwrap leaves at each line's end, which a braille
    # display would show.
    lines = wordwrap(text, width, dc).rstrip("\n").split("\n")
    return "\n".join(line.rstrip() for line in lines)


class WrappingText(wx.StaticText):
    """A paragraph that wraps to the width its sizer gives it, and wraps
    again when that changes (#176). Add it with wx.EXPAND. A plain StaticText
    is one line as long as its text, and a long one ran past the dialog's
    edge: Report a Bug hid the support address that way. Screen readers read
    the label as written, without the line breaks.

    It's a paragraph, never a control's label, so an "&" in it is shown as
    written rather than taken for an access key: a chat titled "Salt &
    pepper" lost its "&" in the heading above the messages (#539)."""

    def __init__(self, parent, label: str = ""):
        # Not resized to its label: its width is the sizer's to give.
        super().__init__(parent, label=wx.Control.EscapeMnemonics(label),
                         style=wx.ST_NO_AUTORESIZE)
        self._text = label
        self._width = 0
        self._laying_out = False
        self._again = False
        self.SetMinSize((1, -1))  # its width comes from the sizer, never the text
        self.Bind(wx.EVT_SIZE, self._on_size)

    def set_text(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self._width = 0
            self._rewrap(self.GetSize().width)

    # The label as written, without the line breaks: what callers compare.
    # Set it with set_text.
    def GetLabel(self):
        return self._text

    def SetLabel(self, label):
        self.set_text(label)

    def _on_size(self, event):
        event.Skip()
        self._rewrap(event.GetSize().width)

    def _rewrap(self, width: int):
        # Nothing to lay out in a window that's going.
        if (width <= 40 or width == self._width or self.IsBeingDeleted()
                or self.GetParent().IsBeingDeleted()):
            return
        self._width = width
        # Measured with the control's own font in its own pixels: on a PC at
        # 150%, while the app wasn't DPI aware (#185), wx's Wrap left a
        # heading 50 pixels too wide unwrapped.
        wx.StaticText.SetLabel(self, wx.Control.EscapeMnemonics(_wrapped(self, self._text, width)))
        # Measured with no minimum, which would hold the old height.
        self.SetMinSize((1, -1))
        self.InvalidateBestSize()
        self.SetMinSize((1, self.GetBestSize().height))
        # Laid out again with the new height. If that changes the width (a
        # column whose share depends on its contents), it wraps once more
        # and is laid out again; a few rounds settle it.
        if self._laying_out:
            self._again = True
            return
        self._laying_out = True
        try:
            for _round in range(4):
                self._again = False
                self.GetParent().Layout()
                if not self._again:
                    break
        finally:
            self._laying_out = False


def _read_only_text(parent, value: str, name: str, min_height: int = 160,
                    style: int = 0) -> wx.TextCtrl:
    """A box of text to read by line. Put a label just before it: with none,
    a rich edit box is "RichEdit Control" to UI Automation, and JAWS says the
    dialog's title, whatever ``name`` is (0.6.9 bld11)."""
    text = wx.TextCtrl(parent, value=value,
                       style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2 | style)
    set_accessible_name(text, name, read_only_box=True)
    text.SetMinSize(dip(parent, -1, min_height))
    text.SetInsertionPoint(0)
    return text


#: A box to type an answer in, of a few lines (answer_box_key). A plain
#: multi-line edit box, not a rich one: Windows' rich edit box gives UI
#: Automation its own name ("RichEdit Control") instead of the name
#: set_accessible_name gives it, and these boxes have no label just before
#: them for it to take one from. The plain box's name comes from MSAA, as the
#: one-line box's did.
ANSWER_BOX_STYLE = wx.TE_MULTILINE
#: How tall it is, in design pixels: two or three lines.
ANSWER_BOX_HEIGHT = 50


class PermissionDialog(wx.Dialog):
    """Claude wants to use a tool: Allow, Allow for This Chat, Deny.

    The request is in a read-only box to read by line (the whole command, or
    the file and what would change). Deny is the default button, so a stray
    Enter refuses; a reason typed for Deny goes back to Claude.
    """

    def __init__(self, parent, session_title: str, request):
        super().__init__(parent, title=f"Claude needs permission: {session_title}",
                         size=dialog_size(parent, 700, 540), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.choice = ""
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="&Request:"), 0, wx.LEFT | wx.TOP, 8)
        from ..billing import scrub
        self.request_text = _read_only_text(self, scrub(request.detail()), "Request")
        sizer.Add(self.request_text, 1, wx.EXPAND | wx.ALL, 8)
        sizer.Add(wx.StaticText(self, label="&Reason to give Claude if you deny (optional):"),
                  0, wx.LEFT, 8)
        # A few lines: Enter starts a new one, Ctrl+Enter presses Deny
        # (answer_box_key).
        self.reason = wx.TextCtrl(self, style=ANSWER_BOX_STYLE)
        self.reason.SetMinSize(dip(self, -1, ANSWER_BOX_HEIGHT))
        set_accessible_name(self.reason, "Reason to give Claude if you deny (optional)")
        sizer.Add(self.reason, 0, wx.EXPAND | wx.ALL, 8)

        row = wx.BoxSizer(wx.HORIZONTAL)
        allow = wx.Button(self, ID_ALLOW, "&Allow")
        row.Add(allow, 0, wx.RIGHT, 6)
        session_label = request.allow_for_session_label()
        if session_label:
            self.session_button = wx.Button(self, ID_ALLOW_SESSION, "Allow for This &Chat")
            # Its description says what it keeps, in full (#941).
            describe_button(self.session_button, session_label)
            row.Add(self.session_button, 0, wx.RIGHT, 6)
        else:
            self.session_button = None
        deny = wx.Button(self, ID_DENY, "&Deny")
        deny.SetDefault()
        row.Add(deny, 0, wx.RIGHT, 6)
        row.Add(wx.Button(self, wx.ID_CANCEL, "Answer &Later"), 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        for button_id, choice in ((ID_ALLOW, ALLOW), (ID_ALLOW_SESSION, ALLOW_SESSION),
                                  (ID_DENY, DENY)):
            self.Bind(wx.EVT_BUTTON, lambda e, c=choice: self._choose(c), id=button_id)
        self.deny_button = deny
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        wx.CallAfter(self.request_text.SetFocus)

    def _on_char_hook(self, event):
        if not answer_box_key(event, [self.reason], self.deny_button):
            event.Skip()

    def _choose(self, choice: str):
        self.choice = choice
        self.EndModal(wx.ID_OK)

    def reason_text(self) -> str:
        return self.reason.GetValue().strip()


#: Why a Codex request has no Allow for This Chat (#307).
CODEX_NOT_KEPT = ("Allow for This Chat isn't offered for this request, so approving it keeps "
                  "nothing in Chat Permissions. The Chat Place can keep only some Git commands, "
                  "with their usual options: status, switch, add, commit, push, fetch, diff and log.")


#: Each runtime provider's one-time decisions: allowing, and denying (#352).
ALLOW_DECISIONS = ("accept", "allow_once")
DENY_DECISIONS = ("decline", "reject_once")


class CodexPermissionDialog(wx.Dialog):
    """A runtime provider's decisions: only the one-time ones it listed
    (#284). Codex's, and Copilot's (``provider``), whose requests have the
    same methods (copilot_runtime.CopilotRequest).

    The request text says everything being asked for, including extra access
    (folders, network) beyond the chat's own folder. Deny is the default
    button when offered; otherwise Answer Later is, so a stray Enter never
    allows anything or stops the turn.
    """
    def __init__(self, parent, session_title, request, file_detail="", *, chat_rule=None,
                 provider="Codex"):
        super().__init__(parent, title=f"{provider} needs permission: {session_title}",
                         size=dialog_size(parent, 700, 540),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.choice = ""
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="&Request:"), 0, wx.LEFT | wx.TOP, 8)
        from ..billing import scrub
        detail = scrub(request.detail(file_detail))
        if chat_rule is not None and provider != "Codex":
            # Copilot's (#426): The Chat Place keeps the command and answers
            # Allow Once each time; Copilot's own "always" is never sent.
            detail += ('\n\nAllow for This Chat runs ' + chat_rule.description
                       + ', again without asking, in this chat only, while every path in it '
                       "stays inside the folder. It can run what's in the folder, which Copilot "
                       "may change first. Chat, Chat Settings, Chat Permissions lists it, to remove.")
        elif chat_rule is not None:
            from ..providers.codex_permissions import NOTICE
            from ..providers.codex_requests import SAVED_RULE_NOTE
            detail = detail.replace(SAVED_RULE_NOTE, 'Codex offered to keep a native approval. '
                                    'If you choose Allow for This Chat, The Chat Place remembers it only in this chat. '
                                    'Allow Once keeps no approval. Codex keeps no approval with either choice.')
            detail += '\n\nRemember for this chat: ' + chat_rule.description + '\n\n' + NOTICE
        else:
            # Say why there's no Allow for This Chat, so approving and then
            # finding Chat Permissions empty isn't a surprise (#307).
            from ..providers.codex_requests import SAVED_RULE_NOTE
            detail = detail.replace(SAVED_RULE_NOTE, SAVED_RULE_NOTE + ' ' + CODEX_NOT_KEPT)
        self.request_text = _read_only_text(self, detail, "Request")
        sizer.Add(self.request_text, 1, wx.EXPAND | wx.ALL, 8)
        self.chat_rule_button = None
        if chat_rule is not None:
            self.chat_rule_button = wx.Button(self, label='Allow for This &Chat')
            # Its description says what it keeps, in full (#941).
            kept = chat_rule.description
            describe_button(self.chat_rule_button, kept[:1].upper() + kept[1:])
            self.chat_rule_button.Enable(request.reviewable(file_detail))
            self.chat_rule_button.Bind(wx.EVT_BUTTON, lambda event: self._choose('tcp_chat_rule'))
            sizer.Add(self.chat_rule_button, 0, wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        reviewable = request.reviewable(file_detail)
        self.buttons = {}
        for decision in request.offered():
            button = wx.Button(self, label=request.choice_text(decision))
            if decision in ALLOW_DECISIONS:
                # Nothing to review means nothing to allow.
                button.Enable(reviewable)
            row.Add(button, 0, wx.RIGHT, 6)
            button.Bind(wx.EVT_BUTTON, lambda event, choice=decision: self._choose(choice))
            self.buttons[decision] = button
        self.allow = next((self.buttons[d] for d in ALLOW_DECISIONS if d in self.buttons), None)
        later = wx.Button(self, wx.ID_CANCEL, "Answer &Later")
        row.Add(later, 0)
        next((self.buttons[d] for d in DENY_DECISIONS if d in self.buttons), later).SetDefault()
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        wx.CallAfter(self.request_text.SetFocus)

    def _choose(self, choice):
        self.choice = choice
        self.EndModal(wx.ID_OK)


class ChatPermissionsDialog(wx.Dialog):
    """Chat, Chat Settings, Chat Permissions (#307, #329): what this chat may do without
    asking. The permission mode in words with Change, then one row per kept
    rule, read in full, with Remove (or Delete) and Remove All, each after one
    confirmation that names what goes.

    The window does the work through ``host`` (an object with ``load(done)``,
    ``change_mode(done)``, ``mode_text()``, ``can_change_mode()``, ``note()``,
    ``empty_text`` and ``can_remove``, with ``remove(rule_id, done)`` when it can;
    a host may add ``native(done)`` and ``native_pending`` for a read-only note:
    Codex's rule files, or Claude Code's own settings), whose ``done(rows, error)`` comes back on the
    UI thread, after the work is finished: a removal is never said to be done
    before it is. A host that keeps nothing (Codex, #307) gets no Remove buttons.
    A host with ``restart(done)`` and ``restart_warning(done)`` (Copilot, #426)
    gets Restart Copilot, which says itself what it did: the same way out of
    what makes its commands ask on every platform.
    """

    def __init__(self, parent, title: str, host):
        super().__init__(parent, title=f"Chat Permissions: {title}",
                         size=dialog_size(parent, 680, 520),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.host = host
        self.can_remove = getattr(host, "can_remove", True)
        self.rows = []
        #: Why an action must wait ("" when none must): the list is still
        #: being read, or a removal or mode change hasn't finished.
        self.busy = ""
        self.loaded = False
        self.load_error = ""
        sizer = wx.BoxSizer(wx.VERTICAL)
        mode_row = wx.BoxSizer(wx.HORIZONTAL)
        mode_row.Add(wx.StaticText(self, label="Permission &mode:"), 0,
                     wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        # A multi-line box sized to one line: on Windows a read-only one-line
        # box isn't a Tab stop, so Shift+Tab from Change skipped the mode and
        # wrapped round to About these permissions (#701, the NVDA job).
        self.mode = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY
                                | wx.TE_NO_VSCROLL)
        set_accessible_name(self.mode, "Permission mode")
        self.mode.SetMinSize((-1, self.mode.GetSizeFromTextSize(
            self.mode.GetTextExtent("Permission mode")).height))
        mode_row.Add(self.mode, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.change_btn = wx.Button(self, label="C&hange...")
        mode_row.Add(self.change_btn, 0, wx.ALIGN_CENTER_VERTICAL)
        sizer.Add(mode_row, 0, wx.EXPAND | wx.ALL, 8)
        sizer.Add(wx.StaticText(self, label="&Allowed for this chat:"), 0, wx.LEFT, 8)
        self.list = wx.ListBox(self, style=wx.LB_SINGLE | wx.LB_HSCROLL)
        # A row is read in full by a screen reader; sighted, a long one scrolls.
        self.list.SetMinSize(dip(self, -1, 150))
        sizer.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.remove_btn = self.remove_all_btn = None
        if self.can_remove:
            self.remove_btn = wx.Button(self, label="&Remove...")
            self.remove_all_btn = wx.Button(self, label="Remove A&ll...")
            for button in (self.remove_btn, self.remove_all_btn):
                row.Add(button, 0, wx.RIGHT, 6)
            self.remove_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_remove())
            self.remove_all_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_remove_all())
        self.restart_btn = None
        if callable(getattr(host, "restart", None)):
            self.restart_btn = wx.Button(self, label="Re&start Copilot")
            row.Add(self.restart_btn, 0, wx.RIGHT, 6)
            self.restart_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_restart())
        row.AddStretchSpacer()
        self.close_btn = wx.Button(self, wx.ID_CANCEL, "&Close")
        row.Add(self.close_btn, 0)
        sizer.Add(row, 0, wx.EXPAND | wx.ALL, 8)
        sizer.Add(wx.StaticText(self, label="Abou&t these permissions:"), 0, wx.LEFT, 8)
        self.note = _read_only_text(self, "", "About these permissions", min_height=110)
        # A share of the height: it can list Claude Code's or Codex's own
        # rules, which shouldn't start below the fold (#307).
        sizer.Add(self.note, 1, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self._native = ""
        self.change_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_change())
        self.list.Bind(wx.EVT_KEY_DOWN, self._on_list_key)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        set_list_items_accessible(self.list, self._list_name, lambda index: None)
        self.refresh_mode()
        self.list.Set(["Checking what this chat allows..."])
        self.list.SetSelection(0)
        self.reload()
        native = getattr(host, "native", None)
        if callable(native):
            self._native = getattr(host, "native_pending", "")
            native(self._native_ready)
        self._show_note()
        wx.CallAfter(self.list.SetFocus)

    # -- what it shows ----------------------------------------------------------

    def _alive(self) -> bool:
        return bool(self) and not self.IsBeingDeleted()

    def _list_name(self) -> str:
        if not self.loaded or self.load_error:
            return "Allowed for this chat"
        return f"Allowed for this chat, {len(self.rows)}"

    def refresh_mode(self):
        self.mode.ChangeValue(self.host.mode_text())
        # Change stays enabled, so the Tab order doesn't change while a turn
        # starts and ends; while the chat is working it says why it can't.

    def _show_note(self):
        parts = [self.host.note()]
        if self._native:
            parts.append(self._native)
        last = getattr(self.host, "note_last", None)
        if callable(last):
            parts.append(last())
        self.note.ChangeValue("\n\n".join(p for p in parts if p))
        self.note.SetInsertionPoint(0)

    def _native_ready(self, text: str):
        if self._alive():
            self._native = text
            self._show_note()

    def _name_list(self):
        self.list.SetName(self._list_name())
        mac_a11y.set_label(self.list, self._list_name())

    def _fill(self, rows, select: int = 0):
        self.rows = list(rows)
        self.loaded = True
        self.load_error = ""
        if self.rows:
            self.list.Set([r.text() for r in self.rows])
            self.list.SetSelection(max(0, min(select, len(self.rows) - 1)))
        else:
            self.list.Set([getattr(self.host, "empty_text", chat_permissions.EMPTY)])
            self.list.SetSelection(0)
        self._name_list()

    def reload(self, select: int = 0):
        self.busy = self.busy or "Still checking what this chat allows. Try again in a moment."

        def done(rows, error):
            if not self._alive():
                return
            if self.busy.startswith("Still checking"):
                self.busy = ""
            if error:
                # Unknown is not "nothing": the chat may still keep rules.
                self.loaded = True
                self.rows = []
                self.load_error = f"Couldn't read this chat's permissions. {error}"
                self.list.Set([self.load_error])
                self.list.SetSelection(0)
                self._name_list()
                return
            self._fill(rows, select)
        self.host.load(done)

    def _selected(self):
        index = self.list.GetSelection()
        return index if self.loaded and 0 <= index < len(self.rows) else None

    # -- keys -------------------------------------------------------------------

    def _on_list_key(self, event):
        # A Mac's Delete key is Backspace.
        if (self.can_remove and event.GetKeyCode() in (wx.WXK_DELETE, wx.WXK_NUMPAD_DELETE, wx.WXK_BACK)
                and not event.HasAnyModifiers()):
            self.on_remove()
            return
        event.Skip()

    def _on_key(self, event):
        if press_focused_button_on_a_mac(event):
            return
        event.Skip()

    # -- actions ----------------------------------------------------------------

    def _tell(self, text: str, icon=wx.ICON_INFORMATION, back_to=None):
        wx.MessageBox(text, self.GetTitle(), wx.OK | icon, self)
        (back_to or self.list).SetFocus()

    def _still_busy(self, back_to=None) -> bool:
        if self.busy:
            self._tell(self.busy, back_to=back_to)
        return bool(self.busy)

    def _nothing_to_remove(self) -> bool:
        if self.load_error:
            self._tell(self.load_error + " Close and open Chat Permissions again to retry.")
            return True
        if not self.rows:
            self._tell("There's no rule to remove. " + chat_permissions.EMPTY)
            return True
        return False

    def _confirm(self, text: str) -> bool:
        return ask_yes_no(text, self.GetTitle(), self)

    def on_remove(self):
        if self._still_busy() or self._nothing_to_remove():
            return
        index = self._selected()
        if index is None:
            self._tell("Select the rule to remove first.")
            return
        row = self.rows[index]
        if not self._confirm(chat_permissions.confirm_text(row, self.rows, **(
                {'after': self.host.removal_effect} if hasattr(self.host, 'removal_effect') else {}))):
            self.list.SetFocus()
            return
        self._remove(row.rule_id, index)

    def on_remove_all(self):
        if self._still_busy() or self._nothing_to_remove():
            return
        # One rule is named, as Remove names it.
        only = self.rows[0] if len(self.rows) == 1 else None
        if not self._confirm(chat_permissions.confirm_text(only, self.rows, **(
                {'after': self.host.removal_effect} if hasattr(self.host, 'removal_effect') else {}))):
            self.list.SetFocus()
            return
        self._remove(None, 0)

    def _remove(self, rule_id, index: int):
        self.busy = "Still finishing the last change. Try again in a moment."

        def done(rows, error):
            if not self._alive():
                return
            self.busy = ""
            if error:
                # Nothing is claimed: read the list again, as it now is.
                self.reload(index)
                self._tell(f"Couldn't remove it. {error}", wx.ICON_WARNING)
                return
            # The row that took its place, or the one before when it was last.
            self._fill(rows, index)
            self.list.SetFocus()
        self.host.remove(rule_id, done)

    def on_restart(self):
        """Warn first, No the default, if it ends anything you might want. The
        work is the host's, off this thread: the dialog stays usable, and
        says it's busy if anything's pressed meanwhile."""
        if self._still_busy(back_to=self.restart_btn):
            return
        self.busy = "Still restarting Copilot. Try again in a moment."

        def warned(text: str):
            if not self._alive():
                return
            if text and not self._confirm(text):
                self.busy = ""
                self.restart_btn.SetFocus()
                return
            self.host.restart(done)

        def done(problem):
            # Whether it could be told here: the host says it otherwise.
            if not self._alive():
                return False
            self.busy = ""
            self.refresh_mode()
            self._show_note()
            if problem:
                self._tell(problem, wx.ICON_WARNING, back_to=self.restart_btn)
            else:
                self.restart_btn.SetFocus()
            return True
        self.host.restart_warning(warned)

    def on_change(self):
        if self._still_busy(back_to=self.change_btn):
            return
        allowed, why = self.host.can_change_mode()
        if not allowed:
            self._tell(why, back_to=self.change_btn)
            return
        self.busy = "Still changing the permission mode. Try again in a moment."

        def done():
            if not self._alive():
                return
            self.busy = ""
            self.refresh_mode()
            # Read the host's own rules again: what they mean can depend on
            # the mode (a Codex chat that never asks refuses a rule that
            # says to ask, #307).
            native = getattr(self.host, "native", None)
            if callable(native):
                self._native = getattr(self.host, "native_pending", "")
                native(self._native_ready)
            self._show_note()
            self.reload(self.list.GetSelection())
            # Back to Change, unless you've moved on while it was checked.
            focus = wx.Window.FindFocus()
            if focus is None or focus is self.change_btn or focus.GetTopLevelParent() is not self:
                self.change_btn.SetFocus()
        self.host.change_mode(done)


OTHER = "Other"
#: The answer to a question of check boxes left with none checked (#943).
#: Claude Code documents no answer for that case (only labels joined with
#: ", "), and an empty string reads as no answer, so it goes in words.
NONE_CHECKED = "None of these"
# How far each arrow key moves in a group of radio buttons (#121).
RADIO_ARROW_STEPS = {wx.WXK_UP: -1, wx.WXK_LEFT: -1, wx.WXK_DOWN: 1, wx.WXK_RIGHT: 1}


class _QuestionBox(wx.StaticBox):
    """The box around a question's choices, titled with the question's short
    name ("Format"). It had the whole question, and JAWS read all of it again
    on every choice (0.6.9 bld10); the Question box above has that. A title
    can't wrap, and wx makes the box wide enough for all of it: a long one
    pushed the box and its answer field past the window's edge (#203). So it
    asks for no width, and gets the questions'."""

    def __init__(self, parent, label: str):
        super().__init__(parent, label=label)
        # wx measured it while creating it, before the method below counted,
        # and on Windows keeps that size.
        self.InvalidateBestSize()

    def DoGetBestSize(self):
        return wx.Size(0, super().DoGetBestSize().height)


class QuestionDialog(wx.Dialog):
    """Claude's questions (AskUserQuestion), one group per question: the
    options as radio buttons (check boxes when several may be chosen), each
    with its description, and Other with a text box. Send Answers is the
    default button.

    It opens on a read-only box, as a permission request does, with what
    the chat wrote just before asking (``said``, often what the question is
    about: a draft to approve) and each question in full, to read by line.
    Options that carry a preview show it in a second read-only box as each
    is reached (#415)."""

    def __init__(self, parent, session_title: str, request, provider="Claude", said=None):
        super().__init__(parent, title=f"{provider} asks: {session_title}", size=dialog_size(parent, 700, 600),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._questions = request.questions()
        self._answer_key = "id" if provider == "Codex" else "question"
        self._controls = []  # per question: (kind, [controls], other text)
        self._answer_boxes = []  # the multi-line Other boxes (answer_box_key)
        self._one_line_boxes = []  # the secret ones (shift_enter_in_one_line_box)
        self._previews = {}  # option control -> its preview
        self._unanswered = []  # GTK's hidden "none chosen" radio buttons (#429)
        self._option_texts = []  # (option control, its text on one line) (#203)
        self._option_glyph = _check_box_glyph(self)
        self.preview_text = None
        outer = wx.BoxSizer(wx.VERTICAL)
        said = str(getattr(request, "said", "") or "") if said is None else str(said or "")
        lines = [f"{question.get('header') or f'Question {number}'}: {question['question']}"
                 for number, question in enumerate(self._questions, start=1)]
        self._question_lines = lines
        # The question a warning about no answer was about, whose options
        # the next Tab from the Question box goes to (#946).
        self._refused = None
        # Questions whose choices you've been to, by index: only then does
        # nothing checked go without asking (_on_send). Not their answer
        # box: Tab goes straight there on a Mac whose check boxes don't take
        # the focus, and so does Shift+Tab from Send Answers.
        self._reached = set()
        outer.Add(wx.StaticText(self, label="&Question:"), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.question_text = _read_only_text(
            self, "\n\n".join(part for part in (said.strip(), "\n".join(lines)) if part),
            "Question", min_height=120)
        outer.Add(self.question_text, 0, wx.EXPAND | wx.ALL, 8)
        panel = self.questions_panel = wx.ScrolledWindow(self, style=wx.VSCROLL)
        panel.SetScrollRate(0, 20)
        sizer = wx.BoxSizer(wx.VERTICAL)
        first = None
        # wx logs that a box's controls "should be" its children: on purpose
        # they aren't (see below), so that note is kept out of the log.
        with wx.LogNull():
            for number, question in enumerate(self._questions, start=1):
                header = str(question.get("header") or f"Question {number}")
                # The question's short name is the group's label. The options are the group
                # box's siblings, after it and inside its rectangle, as in a
                # classic Windows dialog: that is how JAWS and NVDA find a
                # group's label when Tab moves into it. As the box's children,
                # only the first question was read (the one focus starts in).
                box = wx.StaticBoxSizer(_QuestionBox(panel, label=header), wx.VERTICAL)
                parent_window = panel
                options = [o for o in question.get("options") or [] if isinstance(o, dict)]
                multi = bool(question.get("multiSelect"))
                controls = []
                for index, option in enumerate(options):
                    label = str(option.get("label") or f"Option {index + 1}")
                    description = str(option.get("description") or "")
                    text = f"{label}: {description}" if description else label
                    if multi:
                        control = wx.CheckBox(parent_window, label=text)
                    else:
                        style = wx.RB_GROUP if index == 0 else 0
                        control = wx.RadioButton(parent_window, label=text, style=style)
                        control.SetValue(False)
                    control._hub_label = label
                    control._hub_question = number - 1
                    self._option_texts.append((control, text))
                    preview = option.get("preview")
                    if isinstance(preview, str) and preview.strip():
                        self._previews[control] = preview
                    control.Bind(wx.EVT_SET_FOCUS, self._on_option_focus)
                    # A choice made by the arrow keys too: on a Mac, focus
                    # moved by move_in_radio_group may not send SET_FOCUS.
                    control.Bind(wx.EVT_CHECKBOX if multi else wx.EVT_RADIOBUTTON,
                                 self._on_option_focus)
                    controls.append(control)
                    box.Add(control, 0, wx.ALL, 4)
                    first = first or control
                allow_other = provider != "Codex" or question.get("isOther") or not options
                if multi:
                    other = wx.CheckBox(parent_window, label=f"{OTHER} (type below)")
                else:
                    other = wx.RadioButton(parent_window, label=f"{OTHER} (type below)",
                                           style=0 if controls else wx.RB_GROUP)
                    other.SetValue(False)
                other._hub_label = OTHER
                other._hub_question = number - 1
                # Known by this, not its label: Claude may offer an option
                # called "Other" of its own.
                other._hub_is_other = True
                other.Bind(wx.EVT_SET_FOCUS, self._on_option_focus)
                controls.append(other)
                box.Add(other, 0, wx.ALL, 4)
                # A few lines, so an answer can have more than one: Enter starts
                # a new line, Ctrl+Enter sends (answer_box_key). A
                # secret stays one line, as a password box.
                if question.get("isSecret"):
                    other_text = wx.TextCtrl(parent_window, style=wx.TE_PASSWORD)
                    self._one_line_boxes.append(other_text)
                else:
                    other_text = wx.TextCtrl(parent_window, style=ANSWER_BOX_STYLE)
                    other_text.SetMinSize(dip(self, -1, ANSWER_BOX_HEIGHT))
                    self._answer_boxes.append(other_text)
                other_text._preserve_answer = provider == "Codex"
                set_accessible_name(other_text, f"{header}: your own answer")
                box.Add(other_text, 0, wx.EXPAND | wx.ALL, 4)
                other_text.Bind(wx.EVT_TEXT, lambda e, o=other: o.SetValue(True)
                                if e.GetString().strip() else None)
                if not multi and any(c.GetValue() for c in controls):
                    # GTK can't leave a group of radio buttons with none
                    # chosen: the first came up chosen, Orca said so, and
                    # Send Answers sent it unchosen (#429). As wx does for
                    # wxRB_SINGLE, a hidden button in the group is chosen
                    # instead. It isn't one of ``controls``, so it's never an
                    # answer, a Tab stop or a place the arrow keys go
                    # (_on_char_hook). GTK's own Tab won't enter a group whose
                    # chosen button isn't the one it would focus, so it's the
                    # dialog's Tab order (_tab_from) that reaches the options.
                    # Windows and the Mac start with none chosen and never
                    # get one.
                    unanswered = wx.RadioButton(parent_window, label=f"{header}: not answered")
                    unanswered.SetValue(True)
                    unanswered.Hide()
                    self._unanswered.append(unanswered)
                if not allow_other:
                    controls.remove(other)
                    other.Hide()
                    other_text.Hide()
                self._controls.append(("multi" if multi else "single", controls, other_text))
                sizer.Add(box, 0, wx.EXPAND | wx.ALL, 6)
                first = first or other
        panel.SetSizer(sizer)
        outer.Add(panel, 1, wx.EXPAND | wx.ALL, 4)
        if self._previews:
            # After the questions in Tab order, and only when an option has
            # one: the preview of the option you're on (#415).
            outer.Add(wx.StaticText(self, label="Pre&view:"), 0, wx.LEFT | wx.RIGHT, 8)
            self.preview_text = _read_only_text(self, "", "Preview", min_height=120)
            outer.Add(self.preview_text, 0, wx.EXPAND | wx.ALL, 8)
            self._show_preview(first)

        row = wx.BoxSizer(wx.HORIZONTAL)
        send = wx.Button(self, wx.ID_OK, "&Send Answers")
        send.SetDefault()
        row.Add(send, 0, wx.RIGHT, 6)
        decline = wx.Button(self, ID_DENY, "Decline and Stop &Turn" if provider == "Codex" else "&Don't Answer")
        row.Add(decline, 0, wx.RIGHT, 6)
        later = wx.Button(self, wx.ID_CANCEL, "Answer &Later")
        row.Add(later, 0)
        self._buttons = [send, decline, later]
        outer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(outer)
        # As tall as the questions need, up to the size it was given; past
        # that the questions scroll (#176: two short questions left a band
        # of empty space above the buttons).
        # The questions' own height, up to the size it was given; past that
        # they scroll. The panel's minimum is the questions' height only
        # while fitting: left in place it would push the buttons out of a
        # dialog too short for it.
        self.Layout()
        self._wrap_options()
        panel.SetMinSize((-1, sizer.GetMinSize().height))
        _fit_height(self, max_height=self.GetSize().height)
        panel.SetMinSize((-1, -1))
        self.Layout()
        panel.FitInside()
        panel.Bind(wx.EVT_SIZE, self._on_questions_size)
        self.SetEscapeId(wx.ID_CANCEL)
        self.declined = False
        send.Bind(wx.EVT_BUTTON, self._on_send)
        decline.Bind(wx.EVT_BUTTON, self._on_decline)
        self._first = first
        # Set as the dialog starts, before it's shown: wx would otherwise
        # give the focus to the last group first, and a screen reader would
        # begin reading the wrong question. It starts on the question's own
        # text, as a permission request does (#415).
        self.Bind(wx.EVT_INIT_DIALOG, self._on_init_dialog)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        self.question_text.Bind(wx.EVT_KILL_FOCUS, self._on_question_focus_lost)

    def _on_questions_size(self, event):
        event.Skip()
        if not self.IsBeingDeleted() and self._wrap_options():
            self.questions_panel.FitInside()

    def _wrap_options(self) -> bool:
        """Break each choice's text to the questions' width (#203). A choice
        is a check box or radio button, which can't wrap by itself, and the
        questions scroll only up and down: the end of a long description was
        out of reach past the edge. True if any changed. The text stays the
        control's label, so it's read in full as before."""
        # Kept free whether or not it's there now: wrapping can bring it.
        scroll_bar = max(wx.SystemSettings.GetMetric(wx.SYS_VSCROLL_X, self), 0)
        panel = self.questions_panel
        # The group box's 6 on each side and its frame, and the choice's 4.
        glyph = self._option_glyph
        room = (panel.GetSize().width - scroll_bar - 2 * (6 + 4) - dip_width(self, 12)
                - 2 * glyph)
        if room < dip_width(self, 80):
            return False  # not laid out yet, or too narrow to be any use
        changed = False
        for control, text in self._option_texts:
            # A choice's own "&" is shown, not taken as an access key.
            wrapped = wx.Control.EscapeMnemonics(_wrapped(panel, text, room))
            # Only when it differs: a new label is heard as a change of name.
            if control.GetLabel() != wrapped:
                control.SetLabel(wrapped)
                control.InvalidateBestSize()
                changed = True
                if (isinstance(control, wx.RadioButton)
                        and platform_paths.allow_button_lines(control.GetHandle())):
                    # wx measures a radio button on Windows as one line. One
                    # glyph more than the text needs, as wx gives a check box:
                    # Windows breaks a tight line again by itself.
                    dc = wx.ClientDC(control)
                    dc.SetFont(control.GetFont())
                    width, height = dc.GetMultiLineTextExtent(
                        wx.Control.RemoveMnemonics(wrapped))
                    control.SetMinSize((width + 2 * glyph, height + 2))
        return changed

    def tab_stops(self) -> list:
        """The dialog's Tab order: the question's text, then each question
        as one stop (its chosen option, or its first while none is chosen),
        its own answer, the preview and the buttons. Kept here rather than
        left to the system: the options start with none chosen, so you pick
        one, and Windows' Tab goes only to a group's chosen option, so it
        skipped every question with none chosen. With focus starting on the
        question's text (#415), Tab went straight past the options to the
        answer box."""
        stops = [self.question_text]
        for kind, controls, other_text in self._controls:
            shown = [c for c in controls if c.IsShown()]
            if kind == "single":
                chosen = [c for c in shown if c.GetValue()]
                stops += (chosen or shown)[:1]
            else:
                stops += shown
            if other_text.IsShown():
                stops.append(other_text)
        if self.preview_text is not None:
            stops.append(self.preview_text)
        return stops + [b for b in self._buttons if b.IsShown() and b.IsEnabled()]

    def _tab_from(self, focus, forward: bool) -> bool:
        """Move to the next (or previous) stop after ``focus``. False when
        ``focus`` isn't one of the dialog's, so Tab goes on as usual. Once,
        straight after "Choose an answer", Tab from the Question box goes to
        that question's options instead (#946)."""
        stops = self.tab_stops()
        here = None
        refused, self._refused = self._refused, None
        if forward and refused is not None and focus is self.question_text:
            # Just after "Choose an answer", Tab from the Question box goes to
            # that question's options, not the first question's (#946): from
            # the stop before them, so one that won't take focus is passed
            # over as usual.
            _kind, controls, other_text = self._controls[refused]
            group = [s for s in stops if s in controls or s is other_text]
            if group:
                here = stops.index(group[0]) - 1
        if here is None and focus in stops:
            here = stops.index(focus)
        elif here is None:
            for kind, controls, _other_text in self._controls:
                if kind == "single" and focus in controls:
                    # An option of a group whose stop is another option.
                    group = [s for s in stops if s in controls]
                    here = stops.index(group[0]) if group else None
                    break
        if here is None:
            return False
        step = 1 if forward else -1
        for offset in range(1, len(stops)):
            stop = stops[(here + step * offset) % len(stops)]
            # A stop that won't take focus from the keyboard is passed over:
            # on a Mac with Full Keyboard Access off, radio buttons and push
            # buttons refuse it, and Tab would otherwise go nowhere.
            if not stop.CanAcceptFocusFromKeyboard():
                continue
            stop.SetFocusFromKbd()
            if wx.Window.FindFocus() is stop:
                return True
        return False  # nothing took it: Tab goes on as the system has it

    def _on_question_focus_lost(self, event):
        # The Tab to a refused question's options (#946) is for Tab from
        # here, straight after the warning: not once you've been elsewhere.
        event.Skip()
        self._refused = None

    def _on_init_dialog(self, event):
        event.Skip()
        self.question_text.SetFocus()
        self._reached.clear()  # only what you go to yourself counts

    def _on_option_focus(self, event):
        event.Skip()
        self._reached.add(event.GetEventObject()._hub_question)
        self._show_preview(event.GetEventObject())

    def _show_preview(self, control):
        """The preview box shows the preview of ``control``'s option, and is
        named for it, so a screen reader says whose preview it is."""
        if self.preview_text is None or control is None:
            return
        label = getattr(control, "_hub_label", "")
        preview = self._previews.get(control)
        self.preview_text.SetValue(preview if preview is not None
                                   else f"{label} has no preview.")
        self.preview_text.SetInsertionPoint(0)
        set_accessible_name(self.preview_text, f"Preview of {label}")

    def _on_char_hook(self, event):
        if (answer_box_key(event, self._answer_boxes, self._buttons[0])
                or shift_enter_in_one_line_box(event, self._one_line_boxes)):
            return
        focus = wx.Window.FindFocus()
        if (event.GetKeyCode() == wx.WXK_TAB and not event.ControlDown()
                and not event.AltDown() and self._tab_from(focus, not event.ShiftDown())):
            return
        # On a Mac the arrow keys did nothing in a group of radio buttons,
        # and Tab treats the group as one stop, so only the first option
        # could be reached (#121). Windows moves through the group itself.
        # GTK's arrows stop at the ends of a group instead of wrapping (Up on
        # the first option stayed put), so on Linux they move here too, the
        # same whether or not an option is chosen yet (#429).
        step = (RADIO_ARROW_STEPS.get(event.GetKeyCode())
                if wx.Platform in ("__WXMAC__", "__WXGTK__") else None)
        if (step is None or event.HasAnyModifiers() or not isinstance(focus, wx.RadioButton)
                or not self.move_in_radio_group(focus, step)):
            event.Skip()

    def move_in_radio_group(self, radio, step: int) -> bool:
        """Choose and focus the option `step` places from `radio` in its
        question, wrapping at the ends as Windows does, and send the
        EVT_RADIOBUTTON a click would. False if `radio` isn't one of ours."""
        for kind, controls, _other_text in self._controls:
            if kind == "single" and radio in controls:
                target = controls[(controls.index(radio) + step) % len(controls)]
                target.SetValue(True)
                # Focus follows the choice, so VoiceOver reads the new option.
                target.SetFocus()
                event = wx.CommandEvent(wx.wxEVT_RADIOBUTTON, target.GetId())
                event.SetEventObject(target)
                event.SetInt(1)
                target.GetEventHandler().ProcessEvent(event)
                return True
        return False

    def _on_decline(self, _event):
        self.declined = True
        self.EndModal(wx.ID_OK)

    def _on_send(self, _event):
        self._refused = None
        for index, ((kind, controls, other_text), question) in enumerate(
                zip(self._controls, self._questions)):
            problem = self._problem_with(kind, controls, other_text, question["question"])
            if (problem is None and kind == "multi" and index not in self._reached
                    and not any(c.GetValue() for c in controls)):
                # Nothing checked is an answer (#943), but not one to give for
                # a question you never got to: Send Answers is the default
                # button, so one Enter in the Question box, where the dialog
                # opens, answered every question of check boxes unread. Asked
                # once; Send Answers again sends it.
                self._reached.add(index)
                problem = (f"Nothing is checked for: {question['question']}\n\n"
                           f'To answer "{NONE_CHECKED}", press Send Answers again.', None)
            if problem:
                message, focus = problem
                if focus is None:
                    # Not an option (#946): on Windows a radio button that
                    # gets the focus is chosen, so the first option was
                    # chosen for you and one more Enter sent it. The question
                    # itself, its line in the Question box, with the caret
                    # put there before the warning: Windows gives the focus
                    # back as the warning closes, often to this box, and it
                    # reads that line then. One Tab goes to its options.
                    focus = self.question_text
                    self._show_question(index)
                wx.MessageBox(message, self.GetTitle(), wx.OK | wx.ICON_WARNING, self)
                # Only if it isn't there already: focus given back to the
                # box and then set there again was read twice by JAWS.
                if wx.Window.FindFocus() is not focus:
                    focus.SetFocus()
                if focus is self.question_text:
                    # After the warning: the box lost the focus to it, which
                    # clears this (_on_question_focus_lost).
                    self._refused = index
                return
        self.EndModal(wx.ID_OK)

    def _show_question(self, index: int):
        """The Question box's caret to the start of question ``index``'s
        line, so landing there reads that question (#946)."""
        from ..aside import answer_start
        box = self.question_text
        position = answer_start(box.GetValue(), "\n".join(self._question_lines[index:]),
                                box.GetLastPosition())
        box.SetInsertionPoint(position)
        box.ShowPosition(position)

    @classmethod
    def _problem_with(cls, kind, controls, other_text, question):
        """(message, control to focus) when a question can't be sent as it
        is, else None; the control is None for the question itself. Other
        chosen with nothing typed is asked about, for both kinds (#943):
        it's an answer begun and not finished, and focus goes to its box. A
        question of check boxes may otherwise be left with none checked
        (_on_send asks once about one you never got to); one of radio
        buttons needs a choice."""
        other = next((c for c in controls if getattr(c, "_hub_is_other", False)), None)
        if other is not None and other.GetValue() and not cls._typed(other_text):
            undo = "uncheck Other" if kind == "multi" else "choose another answer"
            return (f"Your Other answer is empty for: {question}\n\n"
                    f"Type your answer, or {undo}.", other_text)
        if not cls._answer_for(kind, controls, other_text):
            return (f"Choose an answer for: {question}", None)
        return None

    @staticmethod
    def _typed(other_text) -> str:
        """What's typed in a question's own answer box. Claude's is tidied,
        a line at a time: the lines typed with Shift+Enter stay lines.
        Codex's goes as typed."""
        if getattr(other_text, "_preserve_answer", False):
            return other_text.GetValue() if other_text.GetValue().strip() else ""
        return "\n".join(" ".join(line.split())
                         for line in other_text.GetValue().splitlines()).strip()

    @classmethod
    def _answer_for(cls, kind, controls, other_text) -> str:
        chosen = []
        for control in controls:
            if not control.GetValue():
                continue
            if getattr(control, "_hub_is_other", False):
                typed = cls._typed(other_text)
                if typed:
                    chosen.append(typed)
            else:
                chosen.append(control._hub_label)
        if (not chosen and kind == "multi"
                and any(not getattr(c, "_hub_is_other", False) for c in controls)):
            # Nothing checked is an answer to a question of check boxes
            # (#943), and it goes in words, since an empty answer reads
            # as no answer at all.
            return NONE_CHECKED
        # Choices are joined with commas; an answer of several lines goes on
        # lines of its own, rather than starting after a comma (#591).
        joined = ""
        for item in chosen:
            if joined:
                joined += "\n" if "\n" in item or "\n" in joined else ", "
            joined += item
        return joined

    def answers(self):
        """{question text: answer} as Claude Code expects it; several
        choices are joined with commas, an answer of several lines starts a
        line of its own, and a question of check boxes with none checked is
        answered NONE_CHECKED."""
        return {question[self._answer_key]: self._answer_for(kind, controls, other_text)
                for (kind, controls, other_text), question
                in zip(self._controls, self._questions)}


#: PlanDialog's answers (#738): carry on in the chosen mode, the plan is
#: right but don't start on it, or keep planning.
PLAN_APPROVE, PLAN_HOLD, PLAN_KEEP = "approve", "hold", "keep"
ID_PLAN_HOLD = wx.NewIdRef()


class PlanDialog(wx.Dialog):
    """Claude's plan, to read, then Approve (choosing the permission mode to
    carry on in), Approve, Don't Start (the plan is right, but Claude stays in
    plan mode, #738), or Keep Planning with a note. Keep Planning is the
    default button: approving starts real changes, so it needs a deliberate
    press, and Enter never approves anything."""

    def __init__(self, parent, session_title: str, request, modes, default_mode: str):
        super().__init__(parent, title=f"Claude's plan: {session_title}", size=dialog_size(parent, 760, 600),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._modes = list(modes)  # (value, label)
        self.result = PLAN_KEEP
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="&Plan:"), 0, wx.LEFT | wx.TOP, 8)
        self.plan_text = _read_only_text(self, request.plan() or "(Claude sent no plan text.)",
                                         "Plan", min_height=260)
        sizer.Add(self.plan_text, 1, wx.EXPAND | wx.ALL, 8)

        grid = wx.FlexGridSizer(cols=2, vgap=8, hgap=8)
        grid.AddGrowableCol(1, 1)
        # "Approve", not "If approved": Approve, Don't Start leaves the mode
        # alone (#738).
        grid.Add(wx.StaticText(self, label="With Approve, carry on &in:"), 0,
                 wx.ALIGN_CENTER_VERTICAL)
        self.mode = wx.Choice(self, choices=[label for _v, label in self._modes])
        set_accessible_name(self.mode, "With Approve, carry on in")
        values = [v for v, _l in self._modes]
        self.mode.SetSelection(values.index(default_mode) if default_mode in values else 0)
        grid.Add(self.mode, 1, wx.EXPAND)
        # Sent with Keep Planning, or after the fixed message with Approve,
        # Don't Start ("file it as an issue", #738).
        grid.Add(wx.StaticText(self, label="&Note (for Keep Planning or Don't Start):"), 0,
                 wx.ALIGN_TOP)
        # A few lines: Enter starts a new one, Ctrl+Enter presses Keep
        # Planning (answer_box_key).
        self.note = wx.TextCtrl(self, style=ANSWER_BOX_STYLE)
        self.note.SetMinSize(dip(self, -1, ANSWER_BOX_HEIGHT))
        set_accessible_name(self.note, "Note (for Keep Planning or Don't Start)")
        grid.Add(self.note, 1, wx.EXPAND)
        sizer.Add(grid, 0, wx.EXPAND | wx.ALL, 8)

        row = wx.BoxSizer(wx.HORIZONTAL)
        self.formatted_button = None
        if formatted_view_available():
            # The plan as a page, by heading and list (#190); back here after.
            self.formatted_button = wx.Button(self, label="Read &Formatted...")
            row.Add(self.formatted_button, 0, wx.RIGHT, 18)
            self.formatted_button.Bind(wx.EVT_BUTTON, lambda e: self._read_formatted(request))
        approve = wx.Button(self, ID_ALLOW, "&Approve")
        row.Add(approve, 0, wx.RIGHT, 6)
        hold = wx.Button(self, ID_PLAN_HOLD, "Approve, &Don't Start")
        row.Add(hold, 0, wx.RIGHT, 6)
        keep = wx.Button(self, ID_DENY, "&Keep Planning")
        keep.SetDefault()
        row.Add(keep, 0, wx.RIGHT, 6)
        row.Add(wx.Button(self, wx.ID_CANCEL, "Answer &Later"), 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        approve.Bind(wx.EVT_BUTTON, lambda e: self._finish(PLAN_APPROVE))
        hold.Bind(wx.EVT_BUTTON, lambda e: self._finish(PLAN_HOLD))
        keep.Bind(wx.EVT_BUTTON, lambda e: self._finish(PLAN_KEEP))
        self.approve_button, self.hold_button, self.keep_button = approve, hold, keep
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        wx.CallAfter(self.plan_text.SetFocus)

    def _on_char_hook(self, event):
        if not answer_box_key(event, [self.note], self.keep_button):
            event.Skip()

    @property
    def approved(self) -> bool:
        """Approved to carry on in the chosen mode (not Don't Start)."""
        return self.result == PLAN_APPROVE

    def _finish(self, result: str):
        self.result = result
        self.EndModal(wx.ID_OK)

    def _read_formatted(self, request):
        from ..rendering import message_page
        title = "Claude's plan"
        if not formatted_view_available():
            self._formatted_gone()  # it died earlier in this run (#693)
            return
        try:
            # The shared page on Windows (#693), never destroyed with this
            # dialog: that would close its web view.
            _result, _link, failed = show_formatted_page(
                self, title, message_page(title, request.plan()))
        except RuntimeError:
            self.plan_text.SetFocus()
            return
        if failed:
            wx.MessageBox(FORMATTED_BROKEN_TEXT + " The plan is in the Plan box.",
                          title, wx.OK | wx.ICON_INFORMATION, self)
            self._formatted_gone()
            return
        (self.formatted_button or self.plan_text).SetFocus()

    def _formatted_gone(self):
        """No formatted view for the rest of the run (#693): the button goes
        quiet, and you're on the plan's text, which has it all."""
        if self.formatted_button is not None:
            self.formatted_button.Disable()
        self.plan_text.SetFocus()

    def chosen_mode(self) -> str:
        index = self.mode.GetSelection()
        return self._modes[index][0] if 0 <= index < len(self._modes) else self._modes[0][0]

    def note_text(self) -> str:
        return self.note.GetValue().strip()


class ManageGroupsDialog(wx.Dialog):
    """Session, Manage Groups (#31): the groups, each with how many sessions
    it has, and New, Rename, Delete. Changes are saved as they're made;
    Close (or Escape) closes. Deleting a group asks first, and never touches
    its sessions."""

    def __init__(self, parent, groups, counts):
        super().__init__(parent, title="Manage Groups", size=dialog_size(parent, 480, 420),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.groups = groups
        self._counts = dict(counts)
        #: old name -> new name, for every rename made here (chains followed).
        self.renamed = {}
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="&Groups:"), 0, wx.LEFT | wx.TOP, 8)
        self.list = wx.ListBox(self, style=wx.LB_SINGLE)
        set_accessible_name(self.list, "Groups")
        sizer.Add(self.list, 1, wx.EXPAND | wx.ALL, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.new_btn = wx.Button(self, label="&New...")
        self.rename_btn = wx.Button(self, label="&Rename...")
        self.delete_btn = wx.Button(self, label="&Delete...")
        for button in (self.new_btn, self.rename_btn, self.delete_btn):
            row.Add(button, 0, wx.RIGHT, 6)
        row.AddStretchSpacer()
        row.Add(wx.Button(self, wx.ID_CANCEL, "&Close"), 0)
        sizer.Add(row, 0, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.new_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_new())
        self.rename_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_rename())
        self.delete_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_delete())
        self._fill()
        wx.CallAfter(self.list.SetFocus)

    def _row(self, name: str) -> str:
        count = self._counts.get(name, 0)
        return f"{name}, {count} session{'s' if count != 1 else ''}"

    def _fill(self, select: str = ""):
        names = self.groups.names()
        if names:
            self.list.Set([self._row(n) for n in names])
            self.list.SetSelection(names.index(select) if select in names else 0)
        else:
            self.list.Set(["No groups yet. New makes one."])
            self.list.SetSelection(0)
        # Always enabled, so the Tab order doesn't change; they say if
        # there's nothing to act on.

    def _selected(self):
        names = self.groups.names()
        index = self.list.GetSelection()
        return names[index] if names and 0 <= index < len(names) else None

    def _ask(self, title: str, value: str = ""):
        dialog = wx.TextEntryDialog(self, "Group name:", title, value)
        try:
            return dialog.GetValue() if dialog.ShowModal() == wx.ID_OK else None
        finally:
            dialog.Destroy()

    def _try(self, action):
        try:
            return action()
        except (ValueError, OSError) as exc:
            wx.MessageBox(str(exc), self.GetTitle(), wx.OK | wx.ICON_WARNING, self)
            return None

    def on_new(self):
        name = self._ask("New Group")
        if name is not None:
            made = self._try(lambda: self.groups.create(name))
            if made:
                self._fill(made)
        self.list.SetFocus()

    def on_rename(self):
        old = self._selected()
        if old is None:
            wx.MessageBox("There's no group to rename.", self.GetTitle(),
                          wx.OK | wx.ICON_INFORMATION, self)
        else:
            new = self._ask("Rename Group", old)
            if new is not None:
                renamed = self._try(lambda: self.groups.rename(old, new))
                if renamed:
                    self._counts[renamed] = self._counts.pop(old, 0)
                    for first, latest in list(self.renamed.items()):
                        if latest == old:
                            self.renamed[first] = renamed
                    self.renamed.setdefault(old, renamed)
                    self._fill(renamed)
        self.list.SetFocus()

    def on_delete(self):
        name = self._selected()
        if name is None:
            wx.MessageBox("There's no group to delete.", self.GetTitle(),
                          wx.OK | wx.ICON_INFORMATION, self)
        elif ask_yes_no(f"Delete the group {name}? Its sessions stay; only the group "
                        "goes.", self.GetTitle(), self):
            self._try(lambda: self.groups.delete(name))
            self._fill()
        self.list.SetFocus()


class CommandPickerDialog(wx.Dialog):
    """Chat, Insert Command or Skill (#23): Claude Code's slash commands
    and your skills for this folder, yours first. Type to filter by name or
    description; Down moves into the list; Enter (or Insert) chooses."""

    def __init__(self, parent, commands):
        super().__init__(parent, title="Insert Command or Skill", size=dialog_size(parent, 720, 520),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._all = list(commands)
        self._shown = []
        self.chosen = None
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="&Search:"), 0, wx.LEFT | wx.TOP, 8)
        self.search = wx.TextCtrl(self, style=wx.TE_PROCESS_ENTER)
        set_accessible_name(self.search, "Search commands and skills")
        sizer.Add(self.search, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        self.list_label = wx.StaticText(self, label="&Commands and skills:")
        sizer.Add(self.list_label, 0, wx.LEFT | wx.TOP, 8)
        self.list = wx.ListBox(self, style=wx.LB_SINGLE)
        set_accessible_name(self.list, "Commands and skills")
        sizer.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        insert = wx.Button(self, wx.ID_OK, "&Insert")
        insert.SetDefault()
        row.Add(insert, 0, wx.RIGHT, 6)
        row.Add(wx.Button(self, wx.ID_CANCEL), 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.search.Bind(wx.EVT_TEXT, lambda e: self._filter())
        self.search.Bind(wx.EVT_TEXT_ENTER, lambda e: self._choose())
        self.search.Bind(wx.EVT_KEY_DOWN, self._on_search_key)
        self.list.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self._choose())
        insert.Bind(wx.EVT_BUTTON, lambda e: self._choose())
        self._filter()
        wx.CallAfter(self.search.SetFocus)

    @staticmethod
    def row(command) -> str:
        name = f"{command.get('prefix', '/')}{command['name']}"
        hint = str(command.get("argumentHint") or "").strip()
        text = " ".join(str(command.get("description") or "").split())
        if len(text) > 200:
            text = text[:199] + "…"
        owner = ", " + command.get('provider', 'Claude Code') if command.get("builtin") else ""
        return f"{name}{' ' + hint if hint else ''}{owner}: {text}" if text else f"{name}{owner}"

    def _filter(self):
        words = self.search.GetValue().lower().split()
        self._shown = [c for c in self._all
                       if all(w in (c["name"] + " " + str(c.get("description") or "")).lower()
                              for w in words)]
        if self._shown:
            self.list.Set([self.row(c) for c in self._shown])
            self.list.SetSelection(0)
        else:
            self.list.Set(["Nothing matches."])
            self.list.SetSelection(0)
        count = len(self._shown)
        self.list_label.SetLabel(f"&Commands and skills ({count} of {len(self._all)}):")
        set_accessible_name(self.list, f"Commands and skills, {count} of {len(self._all)}")

    def _on_search_key(self, event):
        if event.GetKeyCode() in (wx.WXK_DOWN, wx.WXK_UP) and self._shown:
            # Down lands on the first entry (the top one is already chosen by
            # default, so Down from the box shouldn't need pressing twice).
            self.list.SetFocus()
            self.list.SetSelection(0)
            return
        event.Skip()

    def _choose(self):
        index = self.list.GetSelection()
        if not self._shown or not (0 <= index < len(self._shown)):
            wx.Bell()
            return
        self.chosen = self._shown[index]
        self.EndModal(wx.ID_OK)
class BugReportDialog(wx.Dialog):
    """Help, Report a Bug (#28), as QuickMail's: a summary, what happened,
    what you expected and the steps, then what the report will include, to
    read before it goes anywhere. Open on GitHub (the default) copies the
    whole report and opens GitHub's new-issue page with it filled in; Copy
    Report only copies it."""

    def __init__(self, parent, environment_lines):
        super().__init__(parent, title="Report a Bug", size=dialog_size(parent, 660, 640),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.action = ""
        outer = wx.BoxSizer(wx.VERTICAL)

        def field(label, name, multiline=False, height=-1):
            outer.Add(wx.StaticText(self, label=label), 0, wx.LEFT | wx.TOP, 8)
            control = TypingBox(self) if multiline else wx.TextCtrl(self)
            set_accessible_name(control, name)
            if multiline:
                control.SetMinSize(dip(self, -1, height))
            outer.Add(control, 1 if multiline else 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
            return control

        self.summary = field("&Summary (the issue's title):", "Summary")
        self.summary.SetMaxLength(200)
        self.happened = field("What &happened:", "What happened", True, 70)
        self.expected = field("What you &expected (optional):", "What you expected (optional)",
                              True, 50)
        self.steps = field("S&teps to reproduce (optional):", "Steps to reproduce", True, 50)
        outer.Add(wx.StaticText(self, label="What the report &includes besides your words "
                                            "(no session titles, folders or messages):"),
                  0, wx.LEFT | wx.TOP, 8)
        self.included = _read_only_text(self, "\n".join(environment_lines),
                                        "What the report includes", min_height=90)
        outer.Add(self.included, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        outer.Add(WrappingText(self, (
            "Open on GitHub needs access to the app's repository on GitHub. Without it, "
            "use Copy Report and email the report to support@theideaplace.net.")),
            0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 8)

        row = wx.BoxSizer(wx.HORIZONTAL)
        self.open_btn = wx.Button(self, wx.ID_OK, "&Open on GitHub")
        self.open_btn.SetDefault()
        copy = wx.Button(self, label="&Copy Report")
        row.Add(self.open_btn, 0, wx.RIGHT, 6)
        row.Add(copy, 0, wx.RIGHT, 6)
        row.Add(wx.Button(self, wx.ID_CANCEL), 0)
        outer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(outer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.open_btn.Bind(wx.EVT_BUTTON, lambda e: self._finish("open"))
        copy.Bind(wx.EVT_BUTTON, lambda e: self._finish("copy"))
        wx.CallAfter(self.summary.SetFocus)

    def _finish(self, action: str):
        for control, what in ((self.summary, "a summary"), (self.happened, "what happened")):
            if not control.GetValue().strip():
                wx.MessageBox(f"Please write {what} first.", self.GetTitle(),
                              wx.OK | wx.ICON_INFORMATION, self)
                control.SetFocus()
                return
        self.action = action
        self.EndModal(wx.ID_OK)

    def values(self):
        return (" ".join(self.summary.GetValue().split()), self.happened.GetValue(),
                self.expected.GetValue(), self.steps.GetValue())


class LinesDialog(wx.Dialog):
    """Lines of a list, to read by arrowing rather than only hear in the
    system voice. Copy (or Ctrl+C in the list) copies the selected line;
    Copy All copies every line. ``label`` names the list, with its access
    key."""

    def __init__(self, parent, title, label, lines, copy):
        super().__init__(parent, title=title, size=dialog_size(parent, 640, 360),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._lines = list(lines)
        # A list's rows don't wrap, so the dialog is as wide as its longest
        # line, within the screen (#176: the context line was cut off).
        longest = max((self.GetTextExtent(line).width for line in self._lines), default=0)
        # The parent's screen, as every dialog_size: an unshown dialog's own
        # screen isn't settled yet.
        screen = screen_area(parent).width
        # The room around a row: borders, the dialog's frame and a scroll
        # bar, which shows once the list is long enough to need one.
        room = dip_width(parent, 40) + wx.SystemSettings.GetMetric(wx.SYS_VSCROLL_X, self)
        width = min(max(dip_width(parent, 640), longest + room), screen - SCREEN_MARGIN)
        if width != self.GetSize().width:
            self.SetSize((width, self.GetSize().height))
        self._copy = copy
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label=f"{label}:"), 0, wx.LEFT | wx.TOP, 8)
        self.list = wx.ListBox(self, style=wx.LB_SINGLE, choices=self._lines)
        set_accessible_name(self.list, label.replace("&", ""))
        sizer.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        # The same keys as Code Blocks: Alt+C copies, Alt+L closes.
        copy_btn = wx.Button(self, label="&Copy")
        row.Add(copy_btn, 0, wx.RIGHT, 6)
        copy_all = wx.Button(self, label="Copy &All")
        row.Add(copy_all, 0, wx.RIGHT, 6)
        close = wx.Button(self, wx.ID_CANCEL, "C&lose")
        close.SetDefault()
        row.Add(close, 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        # Linux: GTK's client-side decorations and shadow take more than
        # ``room`` allows for the frame (52 pixels with Adwaita), which left
        # the longest line 13 short, so widen by what the list still lacks
        # (#230). Not elsewhere: a Windows list box's best width has three
        # characters' slack, so it would widen dialogs that already fit.
        if gtk_a11y.IS_LINUX:
            self.Layout()
            lacking = self.list.GetBestSize().width - self.list.GetSize().width
            if lacking > 0:
                self.SetSize((min(width + lacking, screen - SCREEN_MARGIN),
                              self.GetSize().height))
        self.SetEscapeId(wx.ID_CANCEL)
        # A char hook, as the main window's Ctrl+C on the messages list:
        # it's the path Cmd+C takes on macOS too.
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        copy_btn.Bind(wx.EVT_BUTTON, lambda e: self.copy_selected())
        copy_all.Bind(wx.EVT_BUTTON, lambda e: self.copy_all())
        if self._lines:
            self.list.SetSelection(0)
        wx.CallAfter(self.list.SetFocus)

    def _on_char_hook(self, event):
        if event.GetKeyCode() in (ord("C"), ord("c")) and event.ControlDown() \
                and not event.AltDown() and not event.ShiftDown() \
                and wx.Window.FindFocus() is self.list:
            self.copy_selected()
            return
        event.Skip()

    def copy_selected(self):
        index = self.list.GetSelection()
        if 0 <= index < len(self._lines):
            self._copy(self._lines[index], True)

    def copy_all(self):
        self._copy("\n".join(self._lines), False)


class UsageDialog(LinesDialog):
    """Tools, Usage and Context (Ctrl+Shift+U, #130): the loaded session's
    context and each usage limit as a line of a list."""

    def __init__(self, parent, lines, copy):
        super().__init__(parent, "Usage and Context", "&Usage and context", lines, copy)


class PropertiesDialog(LinesDialog):
    """Session, Properties (Alt+Enter, #214): a session's or a message's
    properties, one "Property: value" line each. The title says whose."""

    def __init__(self, parent, title, lines, copy):
        super().__init__(parent, title, "&Properties", lines, copy)


class AboutYouDialog(wx.Dialog):
    """What AI Knows About You (#92, #305): a provider's local customization
    files. A list of kinds, the chosen kind's items, and the selected item's
    file to read by line. The Chat Place only reads them: Edit opens the file
    in your own editor, and Reload shows what changed."""

    def __init__(self, parent, kinds, load, edit, show, copy, provider_load=None):
        """``kinds`` is what was found for Claude. ``provider_load(provider,
        done)`` reads a provider's files in the background and calls
        ``done(kinds)`` on the UI thread, or ``done(None)`` if the read failed;
        ``done`` returns False when the result came too late to be shown.
        Without ``provider_load`` the Provider list is off and ``load(done)``
        reads Claude's files again."""
        super().__init__(parent, title="What AI Knows About You", size=dialog_size(parent, 860, 700),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._load, self._edit, self._show_file, self._copy = load, edit, show, copy
        self._kinds = list(kinds)
        self._provider_load = provider_load
        self._request = 0
        self._items = []
        # What the lists say while they're empty: reading, or a read that failed,
        # mustn't sound like nothing was found.
        self._placeholder = "Nothing here yet."
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label=(
            "Local customization files, not an account-wide memory or active-context report.\n"
            "Edit opens a file in your editor; Reload reads your changes.")),
            0, wx.LEFT | wx.TOP | wx.RIGHT, 8)
        sizer.Add(wx.StaticText(self, label="Pro&vider:"), 0, wx.LEFT | wx.TOP, 8)
        self.provider = wx.Choice(self, choices=["Claude", "Codex"])
        self.provider.SetSelection(0)
        set_accessible_name(self.provider, "Provider")
        sizer.Add(self.provider, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        self.provider.Bind(wx.EVT_CHOICE, self._change_provider)
        self.provider.Enable(provider_load is not None)
        sizer.Add(wx.StaticText(self, label="&Kind:"), 0, wx.LEFT | wx.TOP, 8)
        self.kinds = wx.ListBox(self, style=wx.LB_SINGLE)
        set_accessible_name(self.kinds, "Kind")
        self.kinds.SetMinSize(dip(self, -1, 120))
        sizer.Add(self.kinds, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        sizer.Add(wx.StaticText(self, label="&Items:"), 0, wx.LEFT | wx.TOP, 8)
        self.items = wx.ListBox(self, style=wx.LB_SINGLE)
        set_accessible_name(self.items, "Items")
        # 80, not 140: the list scrolls and still shows four or five rows,
        # and the Provider row (#305) had left Contents two lines tall at
        # 175% (#368).
        self.items.SetMinSize(dip(self, -1, 80))
        sizer.Add(self.items, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(wx.StaticText(self, label="Locatio&n:"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.location = wx.TextCtrl(self, style=wx.TE_READONLY)
        set_accessible_name(self.location, "Location")
        row.Add(self.location, 1)
        sizer.Add(row, 0, wx.EXPAND | wx.LEFT | wx.TOP | wx.RIGHT, 8)
        sizer.Add(wx.StaticText(self, label="C&ontents:"), 0, wx.LEFT | wx.TOP, 8)
        self.text = _read_only_text(self, "", "Contents", min_height=200)
        sizer.Add(self.text, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.edit_btn = wx.Button(self, label="&Edit in Your Editor")
        self.show_btn = wx.Button(self, label="Show in Fol&der")
        self.copy_btn = wx.Button(self, label="Copy &Path")
        self.reload_btn = reload_btn = wx.Button(self, label="&Reload")
        for button in (self.edit_btn, self.show_btn, self.copy_btn, reload_btn):
            buttons.Add(button, 0, wx.RIGHT, 6)
        buttons.Add(wx.Button(self, wx.ID_CANCEL, "C&lose"), 0)
        sizer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.kinds.Bind(wx.EVT_LISTBOX, lambda e: self._fill_items())
        self.kinds.Bind(wx.EVT_KEY_DOWN, self._on_kinds_key)
        self.items.Bind(wx.EVT_LISTBOX, lambda e: self._show())
        self.items.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.text.SetFocus())
        self.items.Bind(wx.EVT_KEY_DOWN, self._on_items_key)
        self.edit_btn.Bind(wx.EVT_BUTTON, lambda e: self.edit_selected())
        self.show_btn.Bind(wx.EVT_BUTTON, lambda e: self.show_selected())
        self.copy_btn.Bind(wx.EVT_BUTTON, lambda e: self.copy_selected())
        reload_btn.Bind(wx.EVT_BUTTON, lambda e: self.reload())
        self._fill_kinds()
        wx.CallAfter(self.kinds.SetFocus)

    def reload(self):
        """Read everything again (in the background), keeping your place
        where it still exists."""
        self.reload_btn.Disable()
        if not self._kinds:  # after a failed read, don't still say it failed
            self._placeholder = "Reading…"
            self._fill_kinds()
        self._request += 1
        request = self._request
        def done(kinds):
            if self and request == self._request:
                self._reloaded(kinds)
                return True
            return False
        if self._provider_load is not None:
            self._provider_load(self.provider.GetStringSelection().lower(), done)
        else:
            self._load(done)

    def _change_provider(self, event):
        self._kinds = []
        self._placeholder = "Reading…"
        self._fill_kinds()
        self.reload()

    def _reloaded(self, kinds):
        if not self:
            return  # closed while reading
        self.reload_btn.Enable()
        if kinds is not None:
            self._kinds = list(kinds)
            self._placeholder = "Nothing here yet."
        elif not self._kinds:
            self._placeholder = "Couldn't read these files."
        self._fill_kinds()

    def _fill_kinds(self):
        kind_index = max(self.kinds.GetSelection(), 0)
        selected = self.selected_item()
        # Each kind says what it is, since focus never reaches a label.
        self.kinds.Set([f"{k.row()}: {k.about}" for k in self._kinds] or [self._placeholder])
        self.kinds.SetSelection(min(kind_index, max(len(self._kinds) - 1, 0)))
        self._fill_items(keep=selected.path if selected is not None else None)

    def _fill_items(self, keep=None):
        index = self.kinds.GetSelection()
        kind = self._kinds[index] if 0 <= index < len(self._kinds) else None
        self._items = list(kind.items) if kind is not None else []
        self.items.Set([i.row() for i in self._items]
                       or [self._placeholder if not self._kinds else "Nothing here yet."])
        name = kind.name if kind is not None else "Items"
        set_accessible_name(self.items, f"{name}, {len(self._items)}")
        paths = [i.path for i in self._items]
        self.items.SetSelection(paths.index(keep) if keep in paths else 0)
        self._show()

    def selected_item(self):
        index = self.items.GetSelection() if self._items else -1
        return self._items[index] if 0 <= index < len(self._items) else None

    def _show(self):
        from ..about_you import read_text

        item = self.selected_item()
        for button in (self.edit_btn, self.show_btn, self.copy_btn):
            button.Enable(item is not None)
        if item is None:
            self.location.ChangeValue("")
            self.text.ChangeValue("")
            set_accessible_name(self.text, "Contents")
            return
        try:
            text = read_text(item.path)
        except OSError as exc:
            text = f"Couldn't read this file: {exc}"
        self.location.ChangeValue(str(item.path))
        self.text.ChangeValue(text)
        self.text.SetInsertionPoint(0)
        # Tabbing in says whose file it is.
        set_accessible_name(self.text, f"Contents of {item.name}")

    def _on_kinds_key(self, event):
        if event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            self.items.SetFocus()  # Enter: into the kind's items
            return
        event.Skip()

    def _on_items_key(self, event):
        if event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            self.text.SetFocus()  # Enter: read the file
            return
        event.Skip()

    def edit_selected(self):
        item = self.selected_item()
        if item is None:
            return
        try:
            self._edit(item.path)
        except OSError as exc:
            wx.MessageBox(f"Couldn't open {item.path} in an editor: {exc}",
                          "What AI Knows About You", wx.OK | wx.ICON_WARNING, self)

    def show_selected(self):
        item = self.selected_item()
        if item is None:
            return
        try:
            self._show_file(item.path)
        except OSError as exc:
            wx.MessageBox(f"Couldn't show {item.path}: {exc}",
                          "What AI Knows About You", wx.OK | wx.ICON_WARNING, self)

    def copy_selected(self):
        item = self.selected_item()
        if item is not None:
            self._copy(str(item.path))


class SessionColumnsDialog(wx.Dialog):
    """View, Session List Columns (#134): which parts each session row reads,
    and in what order, so a row can start with its status. Modelled on
    QuickMail's message list fields: the columns not shown, the ones shown in
    the order they're read, Add, Remove, Move Up, Move Down, Move to Top,
    Move to Bottom and Reset to Default, and a preview of the selected
    session's row. OK keeps the choice; Cancel (or Escape) leaves it.

    Keys as well as the buttons, since a Mac has no Alt+letter access keys:
    Enter in Available adds, Delete (or Backspace) in Shown removes, and Alt+Up, Alt+Down,
    Alt+Home and Alt+End in Shown move (Option on a Mac), as QuickMail's
    Alt+Up and Alt+Down do. Every action is said (``say``), and focus stays
    on the column it moved, so arrowing on reads its new neighbours."""

    def __init__(self, parent, fields, sample, say, columns=None, defaults=None, clean=None,
                 title="Session List Columns", intro=None,
                 preview_label="&Preview of the selected session's line:", line=None,
                 required=(), on_ok=None):
        """``fields``: the shown column ids, in order. ``sample``: the
        session whose row the preview shows. ``say(text)`` speaks.
        Another list's columns (Express's, #737): ``columns`` its (id, name)
        pairs, ``defaults`` and ``clean`` its default and clean-up,
        ``line(sample, fields)`` its row, and its own ``title``, ``intro``
        and ``preview_label``. ``required``: columns that can't be removed
        (the messages list's Message). ``on_ok(fields)``: called as OK is
        pressed, before the dialog closes, so rows rewritten for the new
        columns are written before the focus goes back to them (#857)."""
        self._on_ok = on_ok
        super().__init__(parent, title=title, size=dialog_size(parent, 640, 560),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._columns = list(columns) if columns is not None else list(FIELDS)
        self._names = dict(self._columns)
        self._ids = [field_id for field_id, _name in self._columns]
        self._defaults = list(defaults) if defaults is not None else list(DEFAULT_FIELDS)
        self._shown = (clean or clean_fields)(list(fields))
        self._required = tuple(required)
        self._sample = sample
        self._say = say
        self._line = line or (lambda info, shown: info.list_line(fields=shown))
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(WrappingText(self, intro or (
            "Each session in the list is read as one line. Choose what it says, and in "
            "what order: put Status first to hear what each session is doing before "
            "its title.")), 0, wx.EXPAND | wx.LEFT | wx.TOP | wx.RIGHT, 8)
        lists = wx.BoxSizer(wx.HORIZONTAL)
        left = wx.BoxSizer(wx.VERTICAL)
        left.Add(wx.StaticText(self, label="A&vailable columns:"), 0, wx.BOTTOM, 4)
        self.available = wx.ListBox(self, style=wx.LB_SINGLE)
        set_accessible_name(self.available, "Available columns")
        left.Add(self.available, 1, wx.EXPAND)
        lists.Add(left, 1, wx.EXPAND | wx.ALL, 8)
        right = wx.BoxSizer(wx.VERTICAL)
        right.Add(wx.StaticText(self, label="&Shown columns, in the order they're read:"),
                  0, wx.BOTTOM, 4)
        self.shown = wx.ListBox(self, style=wx.LB_SINGLE)
        set_accessible_name(self.shown, "Shown columns, in the order they're read")
        right.Add(self.shown, 1, wx.EXPAND)
        lists.Add(right, 1, wx.EXPAND | wx.ALL, 8)
        # Both lists as wide as their longest column name, scroll bar
        # included: a list box has no sideways scroll bar, so a longer name
        # was cut off at its edge (#289: "Kind (desktop app, Cowork,
        # terminal or The Chat Place)").
        widest = max(self.shown.GetTextExtent(name).width for name in self._names.values())
        room = (widest + wx.SystemSettings.GetMetric(wx.SYS_VSCROLL_X, self)
                + dip_width(self, 16))
        for box in (self.available, self.shown):
            box.SetMinSize(wx.Size(max(dip_width(self, 220), room), dip(self, 220, 200).height))
        sizer.Add(lists, 1, wx.EXPAND)
        row = wx.WrapSizer(wx.HORIZONTAL)
        self.add_btn = wx.Button(self, label="&Add")
        self.remove_btn = wx.Button(self, label="&Remove")
        self.up_btn = wx.Button(self, label="Move &Up")
        self.down_btn = wx.Button(self, label="Move &Down")
        self.top_btn = wx.Button(self, label="Move to &Top")
        self.bottom_btn = wx.Button(self, label="Move to &Bottom")
        self.reset_btn = wx.Button(self, label="R&eset to Default")
        # Always enabled, so the Tab order never changes; each says when
        # there's nothing it can do.
        for button in (self.add_btn, self.remove_btn, self.up_btn, self.down_btn,
                       self.top_btn, self.bottom_btn, self.reset_btn):
            row.Add(button, 0, wx.RIGHT | wx.BOTTOM, 6)
        # Tab goes in reading order (#860): Available, then Add, which acts on
        # it, then Shown and the buttons that act on Shown. Add stays in the
        # row of buttons on screen; Shown's label stays just before Shown, so
        # Alt+S still reaches it.
        self.add_btn.MoveAfterInTabOrder(self.available)
        # Enter in Available adds (_on_char_hook), as a Mac has no Alt+A;
        # said with the list, as a hint, not in its name (#860).
        set_list_description(self.available, "Enter adds one")
        sizer.Add(row, 0, wx.LEFT | wx.RIGHT, 8)
        sizer.Add(wx.StaticText(self, label=preview_label), 0, wx.LEFT | wx.TOP, 8)
        self.preview = _read_only_text(self, "", preview_label.replace("&", "").rstrip(":"),
                                       min_height=60)
        sizer.Add(self.preview, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        buttons = wx.StdDialogButtonSizer()
        ok = wx.Button(self, wx.ID_OK, "OK")
        ok.SetDefault()
        ok.Bind(wx.EVT_BUTTON, self._ok_pressed)
        buttons.AddButton(ok)
        buttons.AddButton(wx.Button(self, wx.ID_CANCEL, "Cancel"))
        buttons.Realize()
        sizer.Add(buttons, 0, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(sizer)
        # Wide enough for the lists above, though never wider than the screen.
        need = self.ClientToWindowSize(sizer.GetMinSize()).width
        width = min(max(self.GetSize().width, need), screen_area(parent).width - SCREEN_MARGIN)
        self.SetSize(wx.Size(width, self.GetSize().height))
        self.CentreOnParent()
        self.SetEscapeId(wx.ID_CANCEL)
        self.add_btn.Bind(wx.EVT_BUTTON, lambda e: self.add())
        self.remove_btn.Bind(wx.EVT_BUTTON, lambda e: self.remove())
        self.up_btn.Bind(wx.EVT_BUTTON, lambda e: self.move(-1))
        self.down_btn.Bind(wx.EVT_BUTTON, lambda e: self.move(1))
        self.top_btn.Bind(wx.EVT_BUTTON, lambda e: self.move_to_end(top=True))
        self.bottom_btn.Bind(wx.EVT_BUTTON, lambda e: self.move_to_end(top=False))
        self.reset_btn.Bind(wx.EVT_BUTTON, lambda e: self.reset())
        self.available.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.add())
        self.shown.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.remove())
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        self._fill(shown_index=0, available_index=0)
        wx.CallAfter(self.shown.SetFocus)

    # -------------------------------------------------------------- state

    def fields(self):
        """The shown column ids, in the order they're read."""
        return list(self._shown)

    def _ok_pressed(self, event):
        event.Skip()  # the dialog closes as ever
        if self._on_ok is not None:
            self._on_ok(self.fields())

    def _not_shown(self):
        return [f for f in self._ids if f not in self._shown]

    def _show_preview(self):
        line = self._line(self._sample, self._shown) if self._sample is not None else ""
        self.preview.ChangeValue(line)
        self.preview.SetInsertionPoint(0)

    def _fill(self, shown_index=None, available_index=None):
        """Both lists again, each keeping its place (or going to the given
        row), and the preview."""
        if shown_index is None:
            shown_index = self.shown.GetSelection()
        if available_index is None:
            available_index = self.available.GetSelection()
        self.shown.Set([self._names[f] for f in self._shown])
        if self._shown:
            self.shown.SetSelection(min(max(shown_index, 0), len(self._shown) - 1))
        rest = self._not_shown()
        # An empty list reads as nothing at all to a screen reader.
        self.available.Set([self._names[f] for f in rest] or ["Every column is shown."])
        self.available.SetSelection(min(max(available_index, 0), max(len(rest), 1) - 1))
        self._show_preview()

    def _selected_shown(self):
        index = self.shown.GetSelection()
        return index if 0 <= index < len(self._shown) else None

    def _position(self, index):
        return f"{index + 1} of {len(self._shown)}"

    # ------------------------------------------------------------ actions

    def add(self):
        """Add the selected available column at the end of the line; stay in
        Available, on the next one, to add more (or go to Shown, on the
        column just added, when that was the last)."""
        rest = self._not_shown()
        index = self.available.GetSelection()
        if not rest:
            self._say("Every column is shown already.")
            return
        if not 0 <= index < len(rest):
            self._say("No column selected.")
            return
        field = rest[index]
        self._shown.append(field)
        self._fill(shown_index=len(self._shown) - 1, available_index=index)
        self._say(f"{field_short_name(field, self._columns)} added, {self._position(len(self._shown) - 1)}.")
        (self.available if len(rest) > 1 else self.shown).SetFocus()

    def remove(self):
        index = self._selected_shown()
        if index is None:
            self._say("No column selected.")
            return
        self.shown.SetFocus()
        if len(self._shown) == 1:
            self._say("At least one column has to be shown.")
            return
        if self._shown[index] in self._required:
            name = field_short_name(self._shown[index], self._columns)
            self._say(f"{name} is always shown; move it to change where it's read.")
            return
        field = self._shown.pop(index)
        self._fill(shown_index=index)
        count = len(self._shown)
        self._say(f"{field_short_name(field, self._columns)} removed. {count} column"
                  f"{'s' if count != 1 else ''} shown.")

    def move(self, step):
        """Move Up (``step`` -1) or Move Down (1)."""
        index = self._selected_shown()
        if index is None:
            self._say("No column selected.")
            return
        self._move_to(index, index + step, "up" if step < 0 else "down",
                      "top" if step < 0 else "bottom")

    def move_to_end(self, top):
        index = self._selected_shown()
        if index is None:
            self._say("No column selected.")
            return
        where = "top" if top else "bottom"
        self._move_to(index, 0 if top else len(self._shown) - 1, f"to {where}", where)

    def _move_to(self, index, target, how, end):
        name = field_short_name(self._shown[index], self._columns)
        self.shown.SetFocus()
        if index == target or not 0 <= target < len(self._shown):
            self._say(f"{name} is already at the {end}.")
            return
        self._shown.insert(target, self._shown.pop(index))
        # Only the rows that changed, not the whole list: setting every row
        # again would reset the list under the screen reader, and Available
        # hasn't changed at all.
        low, high = min(index, target), max(index, target)
        for row in range(low, high + 1):
            set_row_text(self.shown, row, self._names[self._shown[row]])
        self.shown.SetSelection(target)
        self._show_preview()
        self._say(f"{name} moved {how}, {self._position(target)}.")

    def reset(self):
        self._shown = list(self._defaults)
        self._fill(shown_index=0, available_index=0)
        self.shown.SetFocus()
        first = field_short_name(self._shown[0], self._columns).lower()
        self._say(f"Columns reset to the default: {len(self._shown)} shown, {first} first.")

    def _on_char_hook(self, event):
        key = event.GetKeyCode()
        focus = wx.Window.FindFocus()
        plain = not (event.ControlDown() or event.ShiftDown() or event.AltDown())
        if focus is self.available and plain and key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            self.add()  # Enter in Available adds, rather than pressing OK
            return
        if focus is self.shown:
            # Backspace too: a Mac's Delete key sends it, and it means
            # nothing else in this list.
            if plain and key in (wx.WXK_DELETE, wx.WXK_NUMPAD_DELETE, wx.WXK_BACK):
                self.remove()
                return
            if event.AltDown() and not (event.ControlDown() or event.ShiftDown()):
                moves = {wx.WXK_UP: lambda: self.move(-1), wx.WXK_DOWN: lambda: self.move(1),
                         wx.WXK_HOME: lambda: self.move_to_end(True),
                         wx.WXK_END: lambda: self.move_to_end(False)}
                if key in moves:
                    moves[key]()
                    return
        event.Skip()


class PromptEditDialog(wx.Dialog):
    """New Prompt and Edit Prompt (#131): a one-line name and the text,
    which can have line breaks (Enter starts a new line; Ctrl+Enter saves,
    as it sends in the reply box)."""

    def __init__(self, parent, title: str, name: str = "", text: str = "",
                 focus_name: Optional[bool] = None):
        super().__init__(parent, title=title, size=dialog_size(parent, 620, 460),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="&Name:"), 0, wx.LEFT | wx.TOP, 8)
        self.name = wx.TextCtrl(self, value=name)
        self.name.SetMaxLength(PROMPT_NAME_MAX)  # as Rename does: no silent cut
        set_accessible_name(self.name, "Prompt name")
        sizer.Add(self.name, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        sizer.Add(wx.StaticText(self, label="&Text:"), 0, wx.LEFT | wx.TOP, 8)
        self.text = TypingBox(self, value=text)
        set_accessible_name(self.text, "Prompt text")
        self.text.SetMinSize(dip(self, -1, 200))
        sizer.Add(self.text, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        save = wx.Button(self, wx.ID_OK, "&Save")
        save.SetDefault()
        row.Add(save, 0, wx.RIGHT, 6)
        row.Add(wx.Button(self, wx.ID_CANCEL, "Cancel"), 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        # A new prompt starts at its name; an existing one at its text,
        # which is more often what's being changed. Asked again after a
        # problem, it starts at the field that has it.
        if focus_name is None:
            focus_name = not name
        wx.CallAfter((self.name if focus_name else self.text).SetFocus)

    def _on_key(self, event):
        if (event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
                and event.ControlDown() and not event.AltDown()):
            self.EndModal(wx.ID_OK)
            return
        if press_focused_button_on_a_mac(event):
            return
        event.Skip()

    def values(self):
        return self.name.GetValue(), self.text.GetValue()


class ExpressReplyDialog(wx.Dialog):
    """Express's reply box (#737): R on a chat in Express. Its title and its
    box's label name the chat it goes to ("Reply to Release notes (Claude)"),
    so you always know where the text is going. It has the reply box's keys:
    Enter starts a new line and Ctrl+Enter (or Send) sends (answer_box_key).
    Enter sent here at first, and messages went before they were finished.
    Escape or Cancel leaves it.

    ``send(text)`` sends it and says so; True closes the dialog, False keeps
    the text here (why it didn't go has been said), so it's never lost.
    ``say(text)`` speaks."""

    def __init__(self, parent, title: str, send, say=None, text: str = ""):
        super().__init__(parent, title=title, size=dialog_size(parent, 560, 320),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._send = send
        self._say = say
        sizer = wx.BoxSizer(wx.VERTICAL)
        # The chat's name may have an "&" in it: shown as written, not taken
        # for an access key (#539).
        sizer.Add(wx.StaticText(self, label=wx.Control.EscapeMnemonics(title) + ":"), 0,
                  wx.LEFT | wx.TOP | wx.RIGHT, 8)
        # A TypingBox, as the reply box: a RichEdit takes its name from the label.
        self.text = TypingBox(self, value=text)
        set_accessible_name(self.text, title)
        self.text.SetMinSize(dip(self, -1, 120))
        sizer.Add(self.text, 1, wx.EXPAND | wx.ALL, 8)
        # How to send, as the reply box's label says. Text of its own, not more
        # label: the box's name stays the chat's (is_label_for).
        self.hint = wx.StaticText(self, label=key_name("Ctrl+Enter sends. Enter starts a new "
                                                       "line."))
        sizer.Add(self.hint, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        mac_a11y.set_help(self.text, self.hint.GetLabel())
        gtk_a11y.set_description(self.text, self.hint.GetLabel())
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.send_btn = wx.Button(self, wx.ID_OK, "&Send")
        self.send_btn.SetDefault()
        row.Add(self.send_btn, 0, wx.RIGHT, 6)
        row.Add(wx.Button(self, wx.ID_CANCEL, "Cancel"), 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.send_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_send())
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        self.CentreOnParent()
        wx.CallAfter(self._start)

    def _start(self):
        self.text.SetFocus()
        self.text.SetInsertionPointEnd()

    def _on_key(self, event):
        if answer_box_key(event, (self.text,), self.send_btn):
            return
        if press_focused_button_on_a_mac(event):
            return
        event.Skip()

    def on_send(self):
        # A TypingBox: Shift+Enter's vertical tab reads as a line break (#834, #841).
        text = self.text.GetValue().strip()
        if not text:
            if self._say is not None:
                self._say("Type a message first.")
            self.text.SetFocus()
            return
        if self._send(text):
            self.EndModal(wx.ID_OK)
            return
        self.text.SetFocus()  # not sent: still here, to change or send again


def plain_enter(event) -> bool:
    """Enter (or the keypad's), with no modifier held."""
    return (event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
            and not event.HasAnyModifiers())


def answer_box_key(event, boxes, button) -> bool:
    """Enter in a multi-line box a message or answer is typed in (Express's
    reply, the Answer dialog's own answers, a plan's note, a reason for Deny)
    is as in the reply box: Enter (and Shift+Enter) starts a new line, and
    Ctrl+Enter (Command+Return on a Mac) presses ``button``, the dialog's
    default. Enter pressed it until 0.6.5, as when the box was one line, and
    answers went before they were finished. The click goes through the
    button's own handler. True if the key was taken.

    Any other Enter with Ctrl (Ctrl+Shift, Ctrl+Alt, and a Mac's own Control
    where the key gets this far) only beeps. Left alone, Windows presses the default button for it: wx
    keeps Ctrl+Enter for the dialog even in a box that wants Enter.

    A new line isn't taken: the box itself starts it, as for a typed key, so
    a screen reader echoes it as it does in the reply box. A
    multi-line box keeps Enter without a Ctrl for itself on Windows, and the
    box has the key before any default button on GTK and on a Mac."""
    focus = wx.Window.FindFocus()
    if (event.GetKeyCode() not in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
            or not any(focus is box for box in boxes)):
        return False
    if not (event.ControlDown() or event.RawControlDown()):
        return False
    if event.GetModifiers() == wx.MOD_CONTROL and button.IsEnabled():
        click = wx.CommandEvent(wx.wxEVT_BUTTON, button.GetId())
        click.SetEventObject(button)
        button.GetEventHandler().ProcessEvent(click)
    else:
        wx.Bell()
    return True


def shift_enter_in_one_line_box(event, boxes) -> bool:
    """Shift+Enter in a one-line answer box (a secret answer, a connected
    tool's text field) does nothing but a beep: there's no new line to start,
    and Windows would otherwise press the default button for it, sending an
    answer, where the multi-line boxes start a new line (#591). Plain Enter
    still sends. True if the key was taken."""
    focus = wx.Window.FindFocus()
    if (event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
            and event.GetModifiers() == wx.MOD_SHIFT
            and any(focus is box for box in boxes)):
        wx.Bell()
        return True
    return False


def press_focused_button_on_a_mac(event) -> bool:
    """A Mac presses a focused button only with Space, so Return did
    nothing on one; press it, as Windows does itself. True if pressed."""
    focus = wx.Window.FindFocus()
    if (wx.Platform == "__WXMAC__" and isinstance(focus, wx.Button)
            and event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
            and not event.HasAnyModifiers()):
        click = wx.CommandEvent(wx.wxEVT_BUTTON, focus.GetId())
        click.SetEventObject(focus)
        focus.GetEventHandler().ProcessEvent(click)
        return True
    return False


class RelayDialog(wx.Dialog):
    """Chat, Send Reply to Another Chat (#248): which chat to send a reply
    to, and the message, labelled with who wrote it, to read and change
    first. Enter in the list sends; in the message, Enter starts a new line
    and Ctrl+Enter sends, as in the reply box. ``check(index, text)`` says
    why the message can't go to that chat, or None; the dialog stays open
    with the reason, so nothing written is lost.

    With ``joint`` (#378) it also offers to start an agent conversation of
    the two chats instead of just sending: ``joint.problem(index)`` says why
    that can't be done with that chat (a ``relay.Problem``), or None, and
    ``joint.title`` starts its title. ``joint_chosen`` and ``joint_title``
    hold the choice."""

    JUST_SEND = "&Just send it"
    JOINT = "Start an agent &conversation with both chats"

    def __init__(self, parent, source_title: str, choices, text: str, check,
                 working: bool = False, title: str = "", joint=None):
        # Said first, with the title: the chat is mid-turn, so the reply
        # may be a step on the way rather than its answer. An agent
        # conversation's hand-off (#248) gives its own title.
        title = title or f"Send Reply to Another Chat: {source_title}"
        if working:
            title += " (still working; this is its latest reply so far)"
        super().__init__(parent, title=title,
                         size=dialog_size(parent, 700, 560),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._check = check
        self._joint = joint
        self.chosen = None
        self.joint_chosen = False
        self.joint_title = ""
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="Send &to:"), 0, wx.LEFT | wx.TOP, 8)
        self.targets = wx.ListBox(self, choices=list(choices), style=wx.LB_SINGLE)
        set_accessible_name(self.targets, "Send to")
        self.targets.SetMinSize(dip(self, -1, 120))
        if choices:
            self.targets.SetSelection(0)
        sizer.Add(self.targets, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        self.just_send = self.joint_option = self.joint_title_box = None
        if joint is not None:
            # Two radio buttons whose labels say the whole choice, so each
            # reads on its own; when the joint one can't be done for the
            # chosen chat, its label says why, rather than it being skipped.
            self.just_send = wx.RadioButton(self, label=self.JUST_SEND, style=wx.RB_GROUP)
            self.joint_option = wx.RadioButton(self, label=self.JOINT)
            self.just_send.SetValue(True)
            sizer.Add(self.just_send, 0, wx.LEFT | wx.TOP, 8)
            sizer.Add(self.joint_option, 0, wx.LEFT | wx.TOP, 8)
            self.joint_title_label = wx.StaticText(self, label="Agent conversation t&itle:")
            sizer.Add(self.joint_title_label, 0, wx.LEFT | wx.TOP, 8)
            self.joint_title_box = wx.TextCtrl(self, value=joint.title or "")
            self.joint_title_box.SetMaxLength(200)
            set_accessible_name(self.joint_title_box, "Agent conversation title")
            sizer.Add(self.joint_title_box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
            for radio in (self.just_send, self.joint_option):
                radio.Bind(wx.EVT_RADIOBUTTON, lambda e: self._sync_joint())
            self.targets.Bind(wx.EVT_LISTBOX, lambda e: self._sync_joint())
            self._sync_joint()
        sizer.Add(wx.StaticText(self, label="&Message:"), 0, wx.LEFT | wx.TOP, 8)
        self.text = TypingBox(self, value=text)
        set_accessible_name(self.text, "Message")
        self.text.SetMinSize(dip(self, -1, 200))
        sizer.Add(self.text, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        send = wx.Button(self, wx.ID_OK, "&Send")
        send.SetDefault()
        row.Add(send, 0, wx.RIGHT, 6)
        row.Add(wx.Button(self, wx.ID_CANCEL, "Cancel"), 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        send.Bind(wx.EVT_BUTTON, lambda e: self._send())
        self.targets.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self._send())
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        wx.CallAfter(self.targets.SetFocus)

    def _on_key(self, event):
        enter = event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
        if enter and event.ControlDown() and not event.AltDown():
            self._send()
            return
        if enter and not event.HasAnyModifiers() and wx.Window.FindFocus() is self.targets:
            self._send()
            return
        if press_focused_button_on_a_mac(event):
            return
        event.Skip()

    def _send(self):
        index = self.targets.GetSelection()
        if not (0 <= index < self.targets.GetCount()):
            wx.Bell()
            self.targets.SetFocus()
            return
        text = self.text.GetValue().strip()
        problem = "There's nothing to send: the message is empty." if not text \
            else self._check(index, text)
        if problem:
            wx.MessageBox(problem, self.GetTitle(), wx.OK | wx.ICON_INFORMATION, self)
            self.text.SetFocus()
            return
        joint = self.joint_option is not None and self.joint_option.GetValue()
        if joint:
            why = self._joint.problem(index)
            if why:
                wx.MessageBox(f"An agent conversation can't be started: {why.full}. Choose Just "
                              "send it, or another chat.", self.GetTitle(),
                              wx.OK | wx.ICON_INFORMATION, self)
                self.joint_option.SetFocus()
                return
            self.joint_title = " ".join(self.joint_title_box.GetValue().split())
        self.joint_chosen = joint
        self.chosen = (index, text)
        self.EndModal(wx.ID_OK)

    def _sync_joint(self):
        """The joint option's label says, briefly, why it can't be done with
        the chosen chat (Send says it in full); its title box is there only
        while it's chosen. The short reason never has a chat's title in it,
        so it fits on one line and brings no "&" of a title's."""
        index = self.targets.GetSelection()
        why = self._joint.problem(index) if index != wx.NOT_FOUND else None
        label = f"{self.JOINT} (unavailable: {why.short})" if why else self.JOINT
        if self.joint_option.GetLabel() != label:
            self.joint_option.SetLabel(label)
            set_accessible_name(self.joint_option, label.replace("&", ""))
        on = self.joint_option.GetValue()
        self.joint_title_label.Enable(on)
        self.joint_title_box.Enable(on)
        self.Layout()


class AgentConversationDialog(wx.Dialog):
    """File, New Agent Conversation (#248): what kind of conversation (a
    template fills in roles, permissions and who goes first, or your own);
    two chats, and an optional third, each an existing one of The Chat
    Place's own or a new Claude, Codex, Copilot or Muse Code chat, with a role each; how
    hand-offs go; who answers first; and the opening message. Ctrl+Enter
    starts it from anywhere, as Send does in the reply box. ``result`` holds
    what was chosen once Start is pressed."""

    NEW_LABELS = {"claude": "New Claude chat", "codex": "New Codex chat",
                  "copilot": "New Copilot chat", "muse": "New Muse Code chat"}
    #: A new Copilot chat has nothing to choose (#369): it always asks
    #: before it acts, and the runtime makes sure it still does (#364). The
    #: one choice says so where the others' permission would be.
    COPILOT_MODES = (("ask", "Asks you before it changes files or runs commands"),)
    #: A new Muse Code chat's permission profiles, as New Session offers
    #: them; Ask me, the second, is where it starts (#701).
    MUSE_MODES = ((":read-only", "Read only"), (":ask-me", "Ask me"),
                  (":auto-review", "Auto-review"), (":unrestricted", "Unrestricted"))
    NO_THIRD = "No third agent"
    SLOT_NAMES = ("First agent", "Second agent", "Third agent")
    #: Each agent's labels, with access keys no other control here uses.
    LABELS = (("First &agent's chat:", "First agent's &role (optional), such as Build the fix:",
               "First agent's new chat &permission:"),
              ("S&econd agent's chat:", "Second agent's r&ole (optional), such as Review each "
               "change:", "Second agent's new chat permissio&n:"),
              ("Thir&d agent's chat (optional):", "Third agent's role (optional), such as "
               "&Check the facts:", "Third a&gent's new chat permission:"))

    def __init__(self, parent, existing, new_kinds, folders=(), auto_allowed=False,
                 turn_limit=6, feedback=None):
        super().__init__(parent, title="New Agent Conversation",
                         size=dialog_size(parent, 720, 760),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        from ..agents import MAX_TURN_LIMIT, TEMPLATES
        self._feedback = feedback or (lambda text: None)
        from .permission_hosts import CODEX_REVIEW_MODES, CODEX_REVIEW_NOTE
        self.result = None
        self._templates = TEMPLATES
        self._existing = list(existing)
        self._new_kinds = list(new_kinds)
        self._auto_allowed = auto_allowed
        self._claude_modes = PERMISSION_MODES
        self._codex_modes = CODEX_REVIEW_MODES
        self._options = ([("new", kind) for kind in self._new_kinds]
                         + [("chat", info) for info in self._existing])
        labels = ([self.NEW_LABELS[kind] for kind in self._new_kinds]
                  # Each provider's own name, as the session list says it.
                  + [f"{i.title}, {provider_label(i.provider)}, {i.repo}" for i in self._existing])
        body = wx.ScrolledWindow(self, style=wx.VSCROLL)
        body.SetScrollRate(0, 10)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(wx.StaticText(body, label="&Kind of conversation:"), 0, wx.LEFT | wx.TOP, 8)
        self.template = wx.Choice(body, choices=["Your own roles"]
                                  + [f"{t.name}: {t.description}" for t in TEMPLATES])
        self.template.SetSelection(0)
        set_accessible_name(self.template, "Kind of conversation")
        self.template.Bind(wx.EVT_CHOICE, lambda e: self._apply_template())
        outer.Add(self.template, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        outer.Add(wx.StaticText(body, label="&Title:"), 0, wx.LEFT | wx.TOP, 8)
        self.title_box = wx.TextCtrl(body)
        self.title_box.SetMaxLength(200)
        set_accessible_name(self.title_box, "Title")
        outer.Add(self.title_box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        self.chats, self.roles, self.permissions, self._permission_labels = [], [], [], []
        self._role_labels = []
        for slot, name in enumerate(self.SLOT_NAMES):
            chat_label, role_label, permission_text = self.LABELS[slot]
            outer.Add(wx.StaticText(body, label=chat_label), 0, wx.LEFT | wx.TOP, 8)
            choices = ([self.NO_THIRD] if slot == 2 else []) + labels
            choice = wx.Choice(body, choices=choices)
            set_accessible_name(choice, f"{name}'s chat" + (" (optional)" if slot == 2 else ""))
            outer.Add(choice, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
            role_text = wx.StaticText(body, label=role_label)
            outer.Add(role_text, 0, wx.LEFT | wx.TOP, 8)
            role = wx.TextCtrl(body)
            role.SetMaxLength(500)
            set_accessible_name(role, f"{name}'s role (optional)")
            outer.Add(role, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
            permission_label = wx.StaticText(body, label=permission_text)
            outer.Add(permission_label, 0, wx.LEFT | wx.TOP, 8)
            permission = wx.Choice(body)
            set_accessible_name(permission, f"{name}'s new chat permission")
            outer.Add(permission, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
            self.chats.append(choice)
            self.roles.append(role)
            self._role_labels.append(role_text)
            self.permissions.append(permission)
            self._permission_labels.append(permission_label)
            choice.Bind(wx.EVT_CHOICE, lambda e: self._sync())

        self.codex_note_label = wx.StaticText(body, label="About Codex permissions:")
        outer.Add(self.codex_note_label, 0, wx.LEFT | wx.TOP, 8)
        self.codex_note = _read_only_text(body, CODEX_REVIEW_NOTE, "About Codex permissions",
                                          min_height=110)
        outer.Add(self.codex_note, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        self.folder_label = wx.StaticText(body, label="&Folder for new chats:")
        outer.Add(self.folder_label, 0, wx.LEFT | wx.TOP, 8)
        folder_row = wx.BoxSizer(wx.HORIZONTAL)
        self.folder = wx.ComboBox(body, choices=list(folders), value=folders[0] if folders else "")
        set_accessible_name(self.folder, "Folder for new chats")
        folder_row.Add(self.folder, 1, wx.RIGHT, 6)
        self.browse = wx.Button(body, label="&Browse...")
        set_accessible_name(self.browse, "Browse for the folder for new chats")
        self.browse.Bind(wx.EVT_BUTTON, self._on_browse)
        folder_row.Add(self.browse, 0)
        outer.Add(folder_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        outer.Add(wx.StaticText(body, label="&Hand-offs:"), 0, wx.LEFT | wx.TOP, 8)
        modes = [f"Approve each hand-off: you pass each reply on (type, or {key_name(your_key('Ctrl+Shift+E'))})"]
        if auto_allowed:
            modes.append("Automatic: replies go across by themselves, up to a limit")
        self.mode = wx.Choice(body, choices=modes)
        self.mode.SetSelection(0)
        set_accessible_name(self.mode, "Hand-offs")
        self.mode.Bind(wx.EVT_CHOICE, lambda e: self._sync())
        outer.Add(self.mode, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        self.limit_label = wx.StaticText(body, label="Turn &limit (exchanges before it stops):")
        outer.Add(self.limit_label, 0, wx.LEFT | wx.TOP, 8)
        self.limit = number_box(body, min=1, max=MAX_TURN_LIMIT, initial=turn_limit)
        set_accessible_name(self.limit, "Turn limit, in exchanges")
        outer.Add(self.limit, 0, wx.LEFT | wx.RIGHT, 8)

        outer.Add(wx.StaticText(body, label="Who goes f&irst:"), 0, wx.LEFT | wx.TOP, 8)
        self.first = wx.Choice(body)
        set_accessible_name(self.first, "Who answers first")
        outer.Add(self.first, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        outer.Add(wx.StaticText(body, label=f"Opening &message ({key_name('Enter')} starts a new "
                                            f"line; {key_name('Ctrl+Enter')} starts the "
                                            "conversation):"),
                  0, wx.LEFT | wx.TOP, 8)
        self.message = TypingBox(body)
        self.message.SetMinSize(dip(self, -1, 120))
        set_accessible_name(self.message, "Opening message")
        outer.Add(self.message, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        body.SetSizer(outer)

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(body, 1, wx.EXPAND)
        row = wx.BoxSizer(wx.HORIZONTAL)
        start = wx.Button(self, wx.ID_OK, "&Start")
        start.SetDefault()
        row.Add(start, 0, wx.RIGHT, 6)
        row.Add(wx.Button(self, wx.ID_CANCEL, "Cancel"), 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self._body = body
        start.Bind(wx.EVT_BUTTON, lambda e: self._start())
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        # A Claude chat and a Codex chat, new or the most recent of each;
        # no third agent unless you choose one.
        self._default(0, "claude")
        self._default(1, "codex" if self._pick(0)[1] != "codex" else "claude")
        self.chats[2].SetSelection(0)
        self._sync()
        self.first.SetSelection(0)
        body.FitInside()
        wx.CallAfter(self.template.SetFocus)

    def _slots(self):
        """The agents chosen: two, or three with a third."""
        return 3 if self.chats[2].GetSelection() > 0 else 2

    def _pick(self, slot):
        index = self.chats[slot].GetSelection() - (1 if slot == 2 else 0)
        if not (0 <= index < len(self._options)):
            return None, None
        kind, value = self._options[index]
        return (None, value) if kind == "new" else (value, value.provider)

    def _default(self, slot, provider):
        taken = self.chats[0].GetSelection() if slot == 1 else -1
        for wanted in (("new", provider), ("chat", provider), ("new", None), ("chat", None)):
            for index, (kind, value) in enumerate(self._options):
                if index == taken and kind == "chat":
                    continue
                value_provider = value if kind == "new" else value.provider
                if kind == wanted[0] and (wanted[1] is None or value_provider == wanted[1]):
                    self.chats[slot].SetSelection(index)
                    return
        if self._options:
            self.chats[slot].SetSelection(0)

    def _modes(self, provider):
        return (self._claude_modes if provider == "claude"
                else self.COPILOT_MODES if provider == "copilot"
                else self.MUSE_MODES if provider == "muse" else self._codex_modes)

    def _sync(self):
        """Each new chat's permission choice, the third agent's role, the
        folder, the turn limit and who can go first follow what's chosen."""
        any_new = new_codex = False
        slots = self._slots()
        for slot in range(3):
            info, provider = self._pick(slot)
            used = slot < slots
            new = used and info is None and provider is not None
            any_new = any_new or new
            new_codex = new_codex or (new and provider in ('codex', 'codex-api'))
            permission = self.permissions[slot]
            if new:
                labels = [label for _value, label in self._modes(provider)]
                if list(permission.GetStrings()) != labels:
                    # A new list: the template's choice for this agent, so
                    # a reviewer made a Claude chat after choosing the
                    # template still can't edit.
                    permission.Set(labels)
                    permission.SetSelection(self._template_permission(slot, provider))
            permission.Show(new)
            self._permission_labels[slot].Show(new)
            if slot == 2:
                self.roles[2].Show(used)
                self._role_labels[2].Show(used)
        self.codex_note_label.Show(new_codex)
        self.codex_note.Show(new_codex)
        for control in (self.folder_label, self.folder, self.browse):
            control.Show(any_new)
        auto = self._auto_allowed and self.mode.GetSelection() == 1
        self.limit_label.Show(auto)
        self.limit.Show(auto)
        firsts = list(self.SLOT_NAMES[:slots]) + [
            "Everyone (their replies aren't passed on)" if slots > 2
            else "Both (their replies aren't passed on)"]
        old = list(self.first.GetStrings())
        if old != firsts:
            chosen = self.first.GetSelection()
            self.first.Set(firsts)
            # "Both" becomes "Everyone" and back; an agent stays chosen
            # while it's still there.
            if old and chosen == len(old) - 1:
                chosen = slots
            elif not 0 <= chosen < slots:
                chosen = 0
            self.first.SetSelection(chosen)
        self._body.Layout()
        self._body.FitInside()

    def _template(self):
        index = self.template.GetSelection() - 1
        return self._templates[index] if 0 <= index < len(self._templates) else None

    def _template_permission(self, slot, provider) -> int:
        """Where a new chat's permission starts: the template's choice for
        that agent; a third agent with a template is read-only, being given
        no part in it; otherwise the first choice, as in New Session."""
        template = self._template()
        if template is None or provider == "copilot":
            return 1 if template is None and provider == "muse" else 0  # Ask me (#701)
        claude_mode, codex_sandbox = (template.permissions[slot]
                                      if slot < len(template.permissions)
                                      else ("plan", "read-only"))
        if provider == "muse":
            # Read only where the template's Codex chat can't write, such
            # as a reviewer's; Ask me otherwise (#701).
            return 0 if codex_sandbox == "read-only" else 1
        wanted = claude_mode if provider == "claude" else codex_sandbox
        for position, (value, _label) in enumerate(self._modes(provider)):
            if (value if provider == "claude" else value[0]) == wanted:
                return position
        return 0

    def _apply_template(self):
        """A template fills in each agent's role, a new chat's permission and
        who goes first; you can change any of them after."""
        template = self._template()
        if template is None:
            return
        for slot, role in enumerate(template.roles):
            self.roles[slot].SetValue(role)
        self._sync()
        for slot in range(3):
            info, provider = self._pick(slot)
            if info is None and provider is not None:
                self.permissions[slot].SetSelection(self._template_permission(slot, provider))
        self.first.SetSelection(template.first)

    def _on_browse(self, _event):
        with wx.DirDialog(self, "Choose the folder for the new chats", self.folder.GetValue(),
                          style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST) as dialog:
            if dialog.ShowModal() == wx.ID_OK:
                self.folder.SetValue(dialog.GetPath())
        self.folder.SetFocus()

    def _on_key(self, event):
        if (event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
                and event.ControlDown() and not event.AltDown()):
            self._start()
            return
        if plain_enter(event) and wx.Window.FindFocus() is self.codex_note:
            # Start begins work, so reading about permissions never starts it,
            # as in Retry from Here (Kelly, on #785): Enter says where to go.
            self._feedback("Tab to the folder for new chats, or on to Start.")
            return
        if press_focused_button_on_a_mac(event):
            return
        event.Skip()

    def _problem(self):
        slots = self._slots()
        picks = [self._pick(slot) for slot in range(slots)]
        if any(provider is None for _info, provider in picks):
            return "Choose a chat for each agent.", self.chats[0]
        seen = set()
        for slot, (info, _provider) in enumerate(picks):
            if info is not None:
                if info.key in seen:
                    # The later of the two: the one to change.
                    return "Each agent needs a different chat.", self.chats[slot]
                seen.add(info.key)
        if any(info is None for info, _provider in picks):
            folder = self.folder.GetValue().strip()
            if not folder or not os.path.isdir(folder):
                return ("Choose a folder that exists for the new chats.", self.folder)
        return None, None

    def _start(self):
        problem, control = self._problem()
        if problem:
            wx.MessageBox(problem, self.GetTitle(), wx.OK | wx.ICON_INFORMATION, self)
            control.SetFocus()
            return
        members = []
        slots = self._slots()
        for slot in range(slots):
            info, provider = self._pick(slot)
            permission = ""
            approval_policy, approvals_reviewer = "on-request", "user"
            if info is None:
                index = max(self.permissions[slot].GetSelection(), 0)
                value = self._modes(provider)[index][0]
                if provider in ("claude", "muse"):
                    permission = value
                elif provider in ('codex', 'codex-api'):
                    permission, approval_policy, approvals_reviewer = value
            members.append(SimpleNamespace(info=info, provider=provider,
                                           role=" ".join(self.roles[slot].GetValue().split()),
                                           permission=permission,
                                           approval_policy=approval_policy,
                                           approvals_reviewer=approvals_reviewer))
        if not self._muse_profiles_confirmed(members):
            return
        first = self.first.GetSelection()
        to_all = first == slots
        self.result = SimpleNamespace(
            title=" ".join(self.title_box.GetValue().split()) or self._default_title(),
            members=members, folder=self.folder.GetValue().strip(),
            mode="auto" if self._auto_allowed and self.mode.GetSelection() == 1 else "approve",
            turn_limit=self.limit.GetValue(), message=self.message.GetValue().strip(),
            first=0 if to_all else max(first, 0), to_all=to_all)
        self.EndModal(wx.ID_OK)

    def _muse_profiles_confirmed(self, members) -> bool:
        """A new Muse Code member on a profile you don't review yourself
        starts only after Yes in the warning Change Permission Mode and New
        Session give, No the default; No goes back to its permission (#701).
        A relay that hands work on by itself is where that matters most."""
        from ..ui_text import MUSE_MODE_WARNINGS
        for slot, member in enumerate(members):
            warning = (MUSE_MODE_WARNINGS.get(member.permission)
                       if member.info is None and member.provider == "muse" else None)
            if warning and not ask_yes_no(
                    warning.format(title=f"the {self.SLOT_NAMES[slot].lower()}'s new chat"),
                    self.GetTitle(), self, warning=True):
                self.permissions[slot].SetFocus()
                return False
        return True

    def _default_title(self):
        line = self.message.GetValue().strip().split("\n")[0]
        return line[:60] if line else "Agent conversation"


class PromptsDialog(wx.Dialog):
    """Chat, Prompts (#131): your saved prompts by name, the selected one's
    text to read, and Use, New, Edit, Delete, Move Up and Move Down. Use
    (or Enter on a prompt) closes the dialog and puts the prompt in the
    reply box. Changes are saved as they're made; Close or Escape closes.

    ``say`` speaks what each action did, as the main window's answers to
    what you do are spoken. ``use_refused`` is why Use can't put a prompt
    in a reply box right now ("" when it can): the dialog still opens, to
    look after your prompts, and Use says why."""

    def __init__(self, parent, store, say, use_refused: str = ""):
        super().__init__(parent, title="Prompts", size=dialog_size(parent, 680, 560),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.store = store
        self._say = say
        self._use_refused = use_refused
        #: The prompt to put in the reply box, once Use is chosen.
        self.chosen = None
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="&Prompts:"), 0, wx.LEFT | wx.TOP, 8)
        self.list = wx.ListBox(self, style=wx.LB_SINGLE)
        set_accessible_name(self.list, "Prompts")
        self.list.SetMinSize(dip(self, -1, 150))
        sizer.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        sizer.Add(wx.StaticText(self, label="Te&xt:"), 0, wx.LEFT | wx.TOP, 8)
        self.text = _read_only_text(self, "", "Prompt text", min_height=140)
        sizer.Add(self.text, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.use_btn = wx.Button(self, wx.ID_OK, "&Use")
        self.use_btn.SetDefault()
        self.new_btn = wx.Button(self, label="&New...")
        self.edit_btn = wx.Button(self, label="&Edit...")
        self.delete_btn = wx.Button(self, label="&Delete...")
        self.up_btn = wx.Button(self, label="Mo&ve Up")
        self.down_btn = wx.Button(self, label="Move Do&wn")
        for button in (self.use_btn, self.new_btn, self.edit_btn, self.delete_btn,
                       self.up_btn, self.down_btn):
            row.Add(button, 0, wx.RIGHT, 6)
        row.AddStretchSpacer()
        row.Add(wx.Button(self, wx.ID_CANCEL, "&Close"), 0)
        sizer.Add(row, 0, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(sizer)
        _fit_width(self)
        self.SetEscapeId(wx.ID_CANCEL)
        self.use_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_use())
        self.new_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_new())
        self.edit_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_edit())
        self.delete_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_delete())
        self.up_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_move(-1))
        self.down_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_move(1))
        self.list.Bind(wx.EVT_LISTBOX, lambda e: self._show())
        self.list.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.on_use())
        self.list.Bind(wx.EVT_KEY_DOWN, self._on_list_key)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        set_list_items_accessible(self.list, self._list_name, lambda index: None)
        self._fill(0)
        wx.CallAfter(self.list.SetFocus)

    # -- the list -------------------------------------------------------------

    def _list_name(self) -> str:
        return f"Prompts, {len(self.store)}"

    def _fill(self, select: int = 0):
        count = len(self.store)
        if count:
            self.list.Set(self.store.names())
            self.list.SetSelection(max(0, min(select, count - 1)))
        else:
            self.list.Set(["No prompts yet. New makes one."])
            self.list.SetSelection(0)
        # The count is in the name, so arriving in the list says how many:
        # for MSAA through the list's accessible (set up once, asked each
        # time), which SetName doesn't reach; for VoiceOver on the view.
        self.list.SetName(self._list_name())
        mac_a11y.set_label(self.list, self._list_name())
        gtk_a11y.set_label(self.list, self._list_name())  # Orca
        # Always enabled, so the Tab order doesn't change; they say if
        # there's nothing to act on.
        self._show()

    def _show(self):
        index = self._selected()
        self.text.ChangeValue("" if index is None else self.store.get(index).text)
        self.text.SetInsertionPoint(0)

    def _selected(self):
        index = self.list.GetSelection()
        return index if 0 <= index < len(self.store) else None

    def _none(self, doing: str) -> bool:
        """Say there's no prompt to act on; True when there isn't one."""
        if self._selected() is not None:
            return False
        wx.MessageBox(f"There's no prompt to {doing}. New makes one.", self.GetTitle(),
                      wx.OK | wx.ICON_INFORMATION, self)
        self.list.SetFocus()
        return True

    def _on_list_key(self, event):
        key = event.GetKeyCode()
        if key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and not event.HasAnyModifiers():
            self.on_use()
            return
        if key == wx.WXK_DELETE and not event.HasAnyModifiers():
            self.on_delete()
            return
        event.Skip()

    def _on_key(self, event):
        if press_focused_button_on_a_mac(event):
            return
        event.Skip()

    # -- actions --------------------------------------------------------------

    def _edit(self, title: str, name: str, text: str, save):
        """Ask for a name and text until they can be saved, or Cancel.
        ``save(name, text)`` saves them and returns the prompt's index."""
        focus_name = None
        while True:
            dialog = PromptEditDialog(self, title, name, text, focus_name=focus_name)
            try:
                if dialog.ShowModal() != wx.ID_OK:
                    return None
                name, text = dialog.values()
            finally:
                dialog.Destroy()
            # Either way it's asked again with what was typed, never lost:
            # only Cancel throws it away.
            try:
                return save(name, text)
            except ValueError as exc:
                wx.MessageBox(str(exc), title, wx.OK | wx.ICON_WARNING, self)
                # A missing name, or one already taken, is the name's
                # problem; only "needs some text" is the text's.
                focus_name = "text" not in str(exc)
            except OSError as exc:
                wx.MessageBox(f"Couldn't save your prompts: {save_problem(exc)}\n\nWhat you typed is "
                              "still there, to try again or copy.", title,
                              wx.OK | wx.ICON_WARNING, self)
                focus_name = False

    def on_new(self):
        index = self._edit("New Prompt", "", "", self.store.add)
        if index is not None:
            self._fill(index)
            self._say(f"Prompt saved: {self.store.get(index).name}.")
        self.list.SetFocus()

    def on_edit(self):
        if self._none("edit"):
            return
        index = self._selected()
        prompt = self.store.get(index)
        saved = self._edit("Edit Prompt", prompt.name, prompt.text,
                           lambda name, text: self.store.update(index, name, text))
        if saved is not None:
            self._fill(saved)
            self._say(f"Prompt saved: {self.store.get(saved).name}.")
        self.list.SetFocus()

    def on_delete(self):
        if self._none("delete"):
            return
        index = self._selected()
        name = self.store.get(index).name
        if ask_yes_no(f"Delete the prompt {name}?", self.GetTitle(), self):
            try:
                self.store.delete(index)
            except (ValueError, OSError) as exc:
                wx.MessageBox(f"Couldn't delete the prompt: {save_problem(exc)}", self.GetTitle(),
                              wx.OK | wx.ICON_WARNING, self)
            else:
                # The next one takes its place (the one before, if it was last).
                self._fill(index)
                self._say(f"Prompt deleted: {name}.")
        self.list.SetFocus()

    def on_move(self, step: int):
        if self._none("move"):
            return
        index = self._selected()
        try:
            moved = self.store.move(index, step)
        except (ValueError, OSError) as exc:
            wx.MessageBox(f"Couldn't move the prompt: {save_problem(exc)}", self.GetTitle(),
                          wx.OK | wx.ICON_WARNING, self)
            self.list.SetFocus()
            return
        name = self.store.get(moved).name
        if moved == index:
            self._say(f"{name} is already {'first' if step < 0 else 'last'}.")
        else:
            self._fill(moved)
            self._say(f"Moved {'up' if step < 0 else 'down'}: {name}, "
                      f"{moved + 1} of {len(self.store)}.")
        self.list.SetFocus()

    def on_use(self):
        if self._none("use"):
            return
        if self._use_refused:
            wx.MessageBox(self._use_refused, self.GetTitle(),
                          wx.OK | wx.ICON_INFORMATION, self)
            self.list.SetFocus()
            return
        self.chosen = self.store.get(self._selected())
        self.EndModal(wx.ID_OK)


#: How long after the last letter typed in a Lists filter its "No code blocks
#: match." is said: long enough that it follows the typing (a screen reader's
#: echo of the letter, and the next letter of a word), short enough to feel
#: like the answer to it. The app's only other wait on typing is New
#: Session's folder check, 300 ms, which says nothing.
NO_MATCH_SAY_MS = 500


class ListsPage(wx.Panel):
    """One kind in Tools, Lists (#279): a filter, the list, the selected item
    to read in full, and what can be done with it. The items come from
    ``lists.build``."""

    def __init__(self, book, owner, category: str):
        super().__init__(book)
        self.owner = owner
        self.category = category
        self.title = lists.TITLES[category]
        self.items = []
        self.shown = []
        #: "No code blocks match." waiting to be said, or said already, for
        #: the filter as it stands (``_typed``).
        self._no_match_timer = None
        self._no_match_said = False
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="&Filter:"), 0, wx.LEFT | wx.TOP, 8)
        self.filter = wx.TextCtrl(self, style=wx.TE_PROCESS_ENTER)
        set_accessible_name(self.filter, f"Filter {self.title.lower()}")
        sizer.Add(self.filter, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        # The label carries the count: a list box's name, for JAWS and NVDA,
        # is the label before it, as in the other lists.
        self.list_label = wx.StaticText(self, label=f"&List: {self.title}:")
        sizer.Add(self.list_label, 0, wx.LEFT | wx.TOP, 8)
        self.list = wx.ListBox(self, style=wx.LB_SINGLE)
        set_accessible_name(self.list, self.title)  # with its count once filled
        # 96, not more: at 175% the dialog is as tall as the screen, and a
        # taller list squeezed Details to two lines once Kinds had seven
        # rows (#468). Both grow with the window.
        self.list.SetMinSize(dip(self, -1, 96))
        sizer.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        sizer.Add(wx.StaticText(self, label="&Details:"), 0, wx.LEFT | wx.TOP, 8)
        self.detail = _read_only_text(self, "", "Details", min_height=170)
        if category in (lists.CODE, lists.FILES, lists.COMMANDS):
            self.detail.SetFont(wx.Font(10, wx.FONTFAMILY_TELETYPE, wx.FONTSTYLE_NORMAL,
                                        wx.FONTWEIGHT_NORMAL))
        sizer.Add(self.detail, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.open_btn = self.markdown_btn = self.folder_btn = None
        if category in (lists.LINKS, lists.CODE):
            self.open_btn = wx.Button(self, label="&Open")
            self.open_btn.Bind(wx.EVT_BUTTON, lambda e: self.open_selected())
            self.folder_btn = wx.Button(self, label="Open containing folde&r")
            self.folder_btn.Bind(wx.EVT_BUTTON, lambda e: self.open_selected(containing=True))
        if category == lists.SUBAGENTS:
            # A subagent's conversation, to read like a chat (#468). It sits
            # where Links has Open: what Enter does comes first.
            self.open_btn = wx.Button(self, label="&Read Conversation")
            self.open_btn.Bind(wx.EVT_BUTTON, lambda e: self.read_conversation())
        self.copy_btn = wx.Button(self, label="&Copy")
        self.copy_btn.Bind(wx.EVT_BUTTON, lambda e: self.copy_selected())
        if category == lists.LINKS:
            self.markdown_btn = wx.Button(self, label="Copy as &Markdown")
            self.markdown_btn.Bind(wx.EVT_BUTTON, lambda e: self.copy_selected(markdown=True))
        # The gap goes between buttons, not after the last, so the row ends
        # where the dialog's Close does (#288).
        for index, button in enumerate(b for b in (self.open_btn, self.folder_btn,
                                                  self.copy_btn, self.markdown_btn)
                                       if b is not None):
            row.Add(button, 0, wx.LEFT if index else 0, 6)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.TOP | wx.LEFT | wx.RIGHT, 8)
        self.SetSizer(sizer)
        self.filter.Bind(wx.EVT_TEXT, lambda e: self._typed())
        self.Bind(wx.EVT_WINDOW_DESTROY, self._on_destroy)
        self.filter.Bind(wx.EVT_TEXT_ENTER, lambda e: self.activate())
        self.filter.Bind(wx.EVT_KEY_DOWN, self._on_filter_key)
        self.list.Bind(wx.EVT_LISTBOX, lambda e: self.show_selected())
        self.list.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.activate())
        self.list.Bind(wx.EVT_KEY_DOWN, self._on_list_key)
        self.list.Bind(wx.EVT_CHAR, self._on_list_char)

    def fill(self, items, keep=None):
        """New items (when the dialog opens, or for a new scope). ``keep``:
        a test for the item to stay on, when it's still there."""
        self.items = list(items)
        self.apply_filter(keep)

    def apply_filter(self, keep=None):
        typed = self.filter.GetValue()
        self.shown = [item for item in self.items if item.matches(typed)]
        if self.shown:
            rows = [item.row for item in self.shown]
        elif self.items:
            rows = [f"No {lists.NOUNS[self.category]} match."]
        else:
            rows = [self.owner.unavailable.get(self.category)
                    or lists.empty_text(self.category, self.owner.scope)]
        row = next((i for i, item in enumerate(self.shown) if keep(item)), 0) if keep else 0
        if keep is not None and len(rows) == self.list.GetCount():
            # Built again on the row you're on, as a subagent's conversation
            # closes back here (#828): only the rows that changed are
            # written, and yours is selected again only if it isn't already.
            # Set and selecting its first row, then yours, read it twice.
            for index, text in enumerate(rows):
                if self.list.GetString(index) != text:
                    set_row_text(self.list, index, text)
            select_row(self.list, row)
        else:
            set_rows(self.list, rows, row)
        label = lists.count_text(self.category, len(self.shown), len(self.items))
        self.list_label.SetLabel(f"&List: {label}:")
        # VoiceOver's name for the list; JAWS and NVDA read the label.
        set_accessible_name(self.list, label)
        self.show_selected()

    def no_match(self) -> bool:
        """The filter leaves nothing of a kind that has something."""
        return bool(self.items) and not self.shown

    def _typed(self):
        """The filter box changed. When that takes the list from some
        matches to none, its one line ("No code blocks match.") is said too:
        it's in the list, which you aren't in while you type, so nothing told
        you the word found nothing until you went there (0.6.7 bld12's
        acceptance test). Said once, after a pause in the typing so it
        follows the letters rather than talking over them, and not again
        while the list stays empty; nothing is said when matches come back."""
        matched = not self.no_match()
        self.apply_filter()
        if not self.no_match():
            self._forget_no_match()
        elif matched or self._no_match_timer is not None:
            # Still typing: the pause starts again.
            self._stop_no_match_timer()
            self._no_match_said = False
            self._no_match_timer = wx.CallLater(NO_MATCH_SAY_MS, self._say_no_match)

    def _say_no_match(self):
        if not self:
            return  # the dialog closed first
        self._no_match_timer = None
        # Not for a kind you've since left: its list isn't the one in view.
        if self._no_match_said or not self.no_match() or self.owner.current() is not self:
            return
        self._no_match_said = True
        self.owner.feedback(f"No {lists.NOUNS[self.category]} match.")

    def _stop_no_match_timer(self):
        timer, self._no_match_timer = self._no_match_timer, None
        if timer is not None:
            timer.Stop()

    def _forget_no_match(self):
        self._stop_no_match_timer()
        self._no_match_said = False

    def _on_destroy(self, event):
        if event.GetEventObject() is self:
            self._stop_no_match_timer()  # nothing said into a closed dialog
        event.Skip()

    def selected(self):
        index = self.list.GetSelection()
        return self.shown[index] if 0 <= index < len(self.shown) else None

    def show_selected(self):
        item = self.selected()
        self.detail.ChangeValue(item.detail if item is not None else "")
        self.detail.SetInsertionPoint(0)
        set_accessible_name(self.detail, item.detail_name or "Details" if item is not None
                            else "Details")
        for button in (self.copy_btn, self.open_btn, self.markdown_btn):
            if button is not None:
                button.Enable(item is not None)
        if self.category in (lists.LINKS, lists.CODE):
            link = item.link if item is not None else None
            status = link.file_status if link is not None and link.file_path else None
            self.open_btn.Show(self.category == lists.LINKS or link is not None)
            self.open_btn.Enable(link is not None and link.can_open)
            self.open_btn.SetToolTip(link.why_not() if link is not None else '')
            self.folder_btn.Show(status is not None)
            self.folder_btn.Enable(status is not None and status.can_reveal)
            label = 'Open folde&r' if status and status.kind == 'folder' else 'Open containing folde&r'
            self.folder_btn.SetLabel(label)
            set_accessible_name(self.folder_btn, label.replace('&', ''))
            self.Layout()
        if self.category == lists.SUBAGENTS and self.open_btn is not None:
            self.open_btn.Enable(item is not None and item.subagent is not None
                                 and item.subagent.readable)

    def activate(self):
        """Enter: a link opens, a subagent's conversation opens (#468), as
        Open and Read Conversation do; anything else is read in full."""
        item = self.selected()
        if item is None:
            return
        if self.category == lists.LINKS:
            self.open_selected()
        elif self.category == lists.SUBAGENTS:
            self.read_conversation()
        else:
            self.detail.SetFocus()

    def read_conversation(self):
        """The selected subagent's conversation, over Lists (#468); closing
        it comes back here, on the same subagent."""
        item = self.selected()
        if item is None or item.subagent is None:
            self.owner.feedback(f"No {lists.NOUNS[self.category]} match." if self.items
                                else lists.empty_text(self.category, self.owner.scope))
            return
        if not item.subagent.readable:
            self.owner.feedback(f"{item.subagent.name}'s conversation isn't on disk.")
            return
        if self.owner.open_subagent is None:
            return
        chosen = item.subagent.agent_id

        def closed():
            if not self:
                return
            # It may have finished meanwhile: its row says how it stands now.
            # Rebuilt on the same subagent, and the focus put back only if
            # Windows hasn't already: each again read the row twice (#828).
            self.owner.rebuild(self.category, keep=lambda i: (
                i.subagent is not None and i.subagent.agent_id == chosen))
            if wx.Window.FindFocus() is not self.list:
                self.list.SetFocus()

        def still_on():
            # The row, not the focus: moving to Details on it is still asking
            # for it, but Down to the next one means A mustn't open over B.
            now = self.selected() if self else None
            return (now is not None and now.subagent is not None
                    and now.subagent.agent_id == chosen
                    and self.owner.category == self.category)
        # It opens once read, in the background (#468), so this returns first.
        self.owner.open_subagent(item.subagent, self.owner, closed, still_on)

    def open_selected(self, containing: bool = False):
        item = self.selected()
        if item is None or item.link is None:
            self.owner.feedback(f"No {lists.NOUNS[self.category]} match." if self.items
                                else lists.empty_text(self.category, self.owner.scope))
            return
        allowed = (item.link.file_path and item.link.file_status.can_reveal
                   if containing else item.link.can_open)
        if not allowed:
            self.owner.feedback(item.link.why_not())
            return
        self.owner.chosen_link = item.link
        self.owner.chosen_containing_folder = containing
        _end_modal(self.owner, wx.ID_OK)

    def copy_selected(self, markdown: bool = False):
        item = self.selected()
        if item is None:
            self.owner.feedback(f"No {lists.NOUNS[self.category]} match." if self.items
                                else lists.empty_text(self.category, self.owner.scope))
            return
        text = item.link.markdown() if markdown and item.link is not None else item.copy_text
        if not self.owner.copy(text):
            self.owner.feedback("Couldn't open the clipboard.")
            return
        what = f"{item.copy_what} as Markdown" if markdown else item.copy_what
        self.owner.feedback(f"Copied {what}.")

    def _on_filter_key(self, event):
        if event.GetKeyCode() in (wx.WXK_DOWN, wx.WXK_UP) and self.shown:
            self.list.SetFocus()
            return
        event.Skip()

    def _on_list_key(self, event):
        key = event.GetKeyCode()
        if key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            self.activate()
            return
        if key == ord("C") and event.ControlDown() and not event.AltDown():
            # Ctrl+Shift+C is Copy as Markdown, which only links have.
            self.copy_selected(markdown=event.ShiftDown() and self.category == lists.LINKS)
            return
        event.Skip()

    def _on_list_char(self, event):
        """Typing in the list narrows it: the letter goes to the filter box,
        and focus with it, as in the other lists."""
        key = event.GetUnicodeKey()
        if (key != wx.WXK_NONE and key >= 32 and chr(key).isprintable()
                and not event.ControlDown() and not event.AltDown()):
            self.filter.SetFocus()
            self.filter.AppendText(chr(key))
            return
        event.Skip()


class ListsDialog(wx.Dialog):
    """Tools, Lists (Ctrl+Shift+I, #279): everything of one kind in a chat:
    Code Blocks, Links, Changed Files, Commands, Decisions, Tasks and
    Subagents (#468).

    The kinds are a list of their own at the top, each with its count, so
    Tab and Shift+Tab always reach it on Windows and on a Mac (a native tab
    strip isn't a Tab stop on a Mac, #280). Arrowing it shows that kind
    below; Enter goes to its list. From anywhere in the dialog, the next or
    previous kind is Ctrl+Tab / Ctrl+Shift+Tab or Ctrl+Page Down / Page Up
    on Windows, and Cmd+Shift+] / Cmd+Shift+[ or Cmd+Page Down / Page Up on a
    Mac; on Windows, Ctrl+1 to Ctrl+8 go straight to one. Each leaves you on
    that kind's list.

    "Show items from" chooses this message or the whole chat.
    ``build(category, scope)`` gives a kind's ``lists.ListItem`` list. A link
    chosen with Open is in ``chosen_link`` once the dialog has closed.
    ``open_subagent(subagent, parent, closed, still_on)`` shows a subagent's
    conversation over the dialog once it's read, if ``still_on()`` says the
    list is still on it, then calls ``closed`` (#468). ``only_message``: there's
    one message to list from, so Show items from can't be changed.
    """

    def __init__(self, parent, title: str, build, copy, feedback,
                 category: str = lists.CODE, scope: str = lists.SCOPE_CHAT,
                 unavailable=None, open_subagent=None, only_message: bool = False):
        super().__init__(parent, title=f"Lists: {title}", size=dialog_size(parent, 820, 660),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._build = build
        #: Kinds this chat can't fill yet, and the line each says instead of
        #: an empty list that would look like "none" (a Codex chat's commands).
        self.unavailable = dict(unavailable or {})
        self.copy = copy  # (text) -> bool
        self.feedback = feedback
        self.open_subagent = open_subagent
        self.chosen_link = None
        self.chosen_containing_folder = False
        self._built = {}  # (kind, scope) -> its items
        #: Which platform's keys switch kinds (tests choose either).
        self.platform = sys.platform
        self.scope = scope if scope in dict(lists.SCOPES) else lists.SCOPE_CHAT
        sizer = wx.BoxSizer(wx.VERTICAL)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(wx.StaticText(self, label="&Show items from:"), 0,
                wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.scope_choice = wx.Choice(self, choices=[label for _id, label in lists.SCOPES])
        set_accessible_name(self.scope_choice, "Show items from")
        self.scope_choice.SetSelection([s for s, _l in lists.SCOPES].index(self.scope))
        # One message is all there is to list (Express, #971).
        self.scope_choice.Enable(not only_message)
        row.Add(self.scope_choice, 0)
        sizer.Add(row, 0, wx.ALL, 8)
        sizer.Add(wx.StaticText(self, label="&Kinds:"), 0, wx.LEFT, 8)
        self.kinds = wx.ListBox(self, style=wx.LB_SINGLE,
                                choices=[lists.TITLES[c] for c in lists.CATEGORY_IDS])
        set_accessible_name(self.kinds, "Kinds")
        # Every kind in view without scrolling: at 175% the text grows more
        # than 96 scaled pixels allow, and the sixth kind (Tasks, #231) was
        # cut in half. A row is the font's height; 96 stays the least.
        rows = len(lists.CATEGORY_IDS) * self.kinds.GetCharHeight() + dip(self, -1, 6).height
        self.kinds.SetMinSize((-1, max(dip(self, -1, 96).height, rows)))
        sizer.Add(self.kinds, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        # The kinds' pages, one shown at a time; the Kinds list chooses.
        self.book = wx.Simplebook(self)
        self.pages = []
        for tab in lists.CATEGORY_IDS:
            page = ListsPage(self.book, self, tab)
            self.book.AddPage(page, lists.TITLES[tab])
            self.pages.append(page)
        # No border of its own: each page's controls keep 8 pixels from its
        # edges, so they line up with Kinds above and Close below (#288).
        sizer.Add(self.book, 1, wx.EXPAND)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        # Alt+S is Show items from and Alt+K Kinds; every page has Filter,
        # List, Details and Copy, and Links Open and Markdown, so E it is.
        buttons.Add(wx.Button(self, wx.ID_CANCEL, "Clos&e"), 0)
        sizer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.scope_choice.Bind(wx.EVT_CHOICE, lambda e: self.set_scope(
            lists.SCOPES[self.scope_choice.GetSelection()][0]))
        self.kinds.Bind(wx.EVT_LISTBOX, lambda e: self._show_kind(self.kinds.GetSelection()))
        self.kinds.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.current().list.SetFocus())
        self.kinds.Bind(wx.EVT_KEY_DOWN, self._on_kinds_key)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        # Only the controls take focus, never the panels around them (with
        # real keys on a Mac, Control+Tab landed on the book itself, #280).
        self.book.SetCanFocus(False)
        for page in self.pages:
            page.SetCanFocus(False)
        self._index = lists.CATEGORY_IDS.index(category) if category in lists.CATEGORY_IDS else 0
        self._fill_all()
        self._show_kind(self._index)
        wx.CallAfter(lambda: self and self.current().list.SetFocus())

    @property
    def category(self) -> str:
        return self.current().category

    def Destroy(self):
        # A "No … match." still waiting to be said isn't said into a closed
        # dialog: the window itself goes a moment later, at idle time.
        for page in self.pages:
            page._forget_no_match()
        return super().Destroy()

    def current(self) -> ListsPage:
        return self.pages[self._index]

    def _fill_all(self):
        """Every kind, for the current scope, so the Kinds list can say how
        many each has. Each kind is built once per scope."""
        for page in self.pages:
            key = (page.category, self.scope)
            if key not in self._built:
                self._built[key] = self._build(page.category, self.scope)
            page.fill(self._built[key])
        self._label_kinds()

    def rebuild(self, category: str, keep=None):
        """Build one kind again, for the current scope, keeping its filter;
        ``keep`` as for ``ListsPage.fill``."""
        for page in self.pages:
            if page.category == category:
                self._built[(category, self.scope)] = self._build(category, self.scope)
                page.fill(self._built[(category, self.scope)], keep)
        self._label_kinds()

    def _label_kinds(self):
        for index, page in enumerate(self.pages):
            if page.category in self.unavailable and not page.items:
                text = f"{page.title}, not available"
            else:
                text = f"{page.title} ({len(page.items)})"
            if self.kinds.GetString(index) != text:
                set_row_text(self.kinds, index, text)

    def set_scope(self, scope: str):
        """Every kind now shows ``scope``."""
        self.scope = scope
        self._fill_all()

    def _show_kind(self, index: int):
        if not 0 <= index < len(self.pages):
            return
        self._index = index
        # Showing another page moves focus into it, so arrowing the Kinds
        # list would leave it (found with real keys on a Mac, #280). Keep
        # the focus where it was unless that control is now hidden.
        focus = wx.Window.FindFocus()
        if self.kinds.GetSelection() != index:
            self.kinds.SetSelection(index)
        if self.book.GetSelection() != index:
            self.book.ChangeSelection(index)
        self.Layout()
        if focus is self.kinds and wx.Window.FindFocus() is not self.kinds:
            self.kinds.SetFocus()

    def select_category(self, index: int, focus_list: bool = True):
        """Show the kind at ``index`` (wrapping around), and go to its list."""
        self._show_kind(index % len(self.pages))
        if focus_list:
            self.current().list.SetFocus()

    def _on_kinds_key(self, event):
        if event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and not event.HasAnyModifiers():
            self.current().list.SetFocus()  # Enter on a kind: into its list
            return
        event.Skip()

    def _on_char_hook(self, event):
        step = self._switch_step(event, self.platform)
        if step is not None:
            kind, value = step
            self.select_category(value if kind == "to" else self._index + value)
            return
        if plain_enter(event):
            # Windows gives Enter in a list box to the dialog (its default
            # button, or a beep) before the list's own key handler sees it,
            # so Enter on a kind or a row did nothing there (#468).
            focus = wx.Window.FindFocus()
            if focus is self.kinds:
                self.current().list.SetFocus()
                return
            if focus is self.current().list:
                self.current().activate()
                return
        event.Skip()

    @staticmethod
    def _switch_step(event, platform=None):
        """("by", ±1) for the next or previous kind, ("to", n) for kind n,
        or None (``page_switch_step``): Ctrl+1 to Ctrl+8 go to a kind."""
        return page_switch_step(event, len(lists.CATEGORY_IDS), platform)


class FindResultsDialog(wx.Dialog):
    """Find in All Sessions' results (#109): what was searched, then each
    message found ("Build, Claude, yesterday 10:42: …the migration ran…").
    Enter or Go to Message loads that session on that message.

    The first list on the one list control (``list_control``, #876): named
    Results, its label, everywhere, with what was searched as its description
    (#797), where the name used to carry it on a Mac and Linux."""

    def __init__(self, parent, results, now=None, app_name="The Chat Place"):
        super().__init__(parent, title=results.title(app_name),
                         size=dialog_size(parent, 820, 520), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._matches = list(results.matches)
        #: The match to go to once the dialog has closed, or None.
        self.chosen = None
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="&Results:"), 0, wx.LEFT | wx.TOP, 8)
        self.results = AccessibleList(
            self, ListState("Results", description=results.summary(), empty_text="No results"),
            on_activate=lambda key: self.go())
        #: The list box itself.
        self.list = self.results.window
        self.results.update([Row(i, m.row(now)) for i, m in enumerate(self._matches)])
        sizer.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        sizer.Add(wx.StaticText(self, label="&Searched:"), 0, wx.LEFT | wx.TOP, 8)
        self.summary = _read_only_text(self, results.summary(), "Searched", min_height=40)
        sizer.Add(self.summary, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.go_btn = wx.Button(self, label="&Go to Message")
        self.go_btn.SetDefault()
        row.Add(self.go_btn, 0, wx.RIGHT, 6)
        row.Add(wx.Button(self, wx.ID_CANCEL, "C&lose"), 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.go_btn.Bind(wx.EVT_BUTTON, lambda e: self.go())
        wx.CallAfter(lambda: self and self.results.focus())

    def go(self):
        index = self.results.focused_key
        if index is not None and 0 <= index < len(self._matches):
            self.chosen = self._matches[index]
            _end_modal(self, wx.ID_OK)


class BackupScheduleDialog(wx.Dialog):
    """File, Backup, Backup Schedule (#437): back up by itself every day or week to
    a folder, keeping so many, encrypted if you like with a passphrase the
    system keeps for it (#442). Says plainly that it runs only while The
    Chat Place is open."""

    def __init__(self, parent, schedule, status: str = "", *, can_encrypt: bool = True,
                 has_passphrase: bool = False):
        from .. import backup
        super().__init__(parent, title="Backup Schedule", size=dialog_size(parent, 620, 500),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._backup = backup
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="&Back up automatically:"), 0, wx.LEFT | wx.TOP, 8)
        self.every = wx.Choice(self, choices=[backup.SCHEDULE_LABELS[s] for s in backup.SCHEDULES])
        self.every.SetSelection(backup.SCHEDULES.index(schedule.every))
        set_accessible_name(self.every, "Back up automatically")
        self.every.Bind(wx.EVT_CHOICE, lambda e: self._sync())
        sizer.Add(self.every, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        self.folder_label = wx.StaticText(self, label="&Folder for the backups:")
        sizer.Add(self.folder_label, 0, wx.LEFT | wx.TOP, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.folder = wx.TextCtrl(self, value=schedule.folder)
        set_accessible_name(self.folder, "Folder for the backups")
        row.Add(self.folder, 1, wx.RIGHT, 6)
        self.browse = wx.Button(self, label="B&rowse...")
        self.browse.Bind(wx.EVT_BUTTON, self._on_browse)
        row.Add(self.browse, 0)
        sizer.Add(row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        self.keep_label = wx.StaticText(self, label="Backups to &keep:")
        sizer.Add(self.keep_label, 0, wx.LEFT | wx.TOP, 8)
        self.keep = number_box(self, min=1, max=backup.MAX_KEEP, initial=schedule.keep)
        set_accessible_name(self.keep, "Backups to keep")
        sizer.Add(self.keep, 0, wx.LEFT | wx.RIGHT, 8)

        # Encrypted with a passphrase the system keeps (#442): typed once
        # here, then used by every scheduled backup with nobody there.
        self._can_encrypt, self._has_passphrase = can_encrypt, has_passphrase
        # Encrypted already but can't be here now (secret-tool gone, say):
        # kept on, so scheduled backups fail loudly rather than quietly
        # going unencrypted (#452 review).
        self._was_encrypted = bool(schedule.encrypt)
        self.new_passphrase = None
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.encrypt = wx.CheckBox(self, label="&Encrypt them with a passphrase kept on this computer")
        self.encrypt.SetValue(bool(schedule.encrypt) and can_encrypt)
        self.encrypt.Bind(wx.EVT_CHECKBOX, lambda e: self._sync())
        row.Add(self.encrypt, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.change_passphrase = wx.Button(self, label="Change &Passphrase...")
        self.change_passphrase.Bind(wx.EVT_BUTTON, lambda e: self._ask_passphrase(changing=True))
        row.Add(self.change_passphrase, 0)
        sizer.Add(row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 8)

        about = ("Scheduled backups run while The Chat Place is open; one that came due while "
                 "it was closed runs a couple of minutes after it starts. Choose a private "
                 "folder, ideally on another drive or in a cloud folder. Older backups this "
                 "computer made are removed to keep the number you choose, and only after a new "
                 "one checks out.\n\nEncrypted, they need the passphrase to open, but the "
                 "passphrase is kept on this computer for the schedule to use: anyone signed in "
                 "as you here could make or open them. If you forget it, the backups can't be "
                 "opened anywhere else.")
        if not can_encrypt:
            about += ("\n\nThis computer can't keep a passphrase protected, so scheduled "
                      "backups can't be encrypted here (on Linux, install secret-tool).")
        text = about + ("\n\n" + status if status else "")
        # Read-only text a screen reader can review by line, as Settings'
        # Speech problem box is.
        self.about = wx.TextCtrl(self, value=text,
                                 style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
        set_accessible_name(self.about, "About scheduled backups")
        self.about.SetMinSize(dip(self, -1, 110))
        sizer.Add(self.about, 1, wx.EXPAND | wx.ALL, 8)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        save = wx.Button(self, wx.ID_OK, "&Save")
        save.SetDefault()
        save.Bind(wx.EVT_BUTTON, self._on_save)
        buttons.Add(save, 0, wx.RIGHT, 6)
        buttons.Add(wx.Button(self, wx.ID_CANCEL, "Cancel"), 0)
        sizer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        self._sync()
        wx.CallAfter(self.every.SetFocus)

    def _sync(self):
        on = self.every.GetSelection() != 0
        for control in (self.folder_label, self.folder, self.browse, self.keep_label, self.keep):
            control.Enable(on)
        self.encrypt.Enable(on and self._can_encrypt)
        self.change_passphrase.Enable(on and self._can_encrypt and self.encrypt.GetValue()
                                      and (self._has_passphrase or self.new_passphrase is not None))

    def _ask_one(self, message, name):
        dialog = wx.PasswordEntryDialog(self, message, "Backup Schedule")
        for child in dialog.GetChildren():
            if isinstance(child, wx.TextCtrl):
                set_accessible_name(child, name)
        try:
            return dialog.GetValue() if dialog.ShowModal() == wx.ID_OK else None
        finally:
            dialog.Destroy()

    def _ask_passphrase(self, changing: bool = False) -> bool:
        """The scheduled backups' passphrase, typed twice. False if cancelled.
        An empty one is asked for again, with why (#452 review)."""
        while True:
            note = ("Backups already made keep the passphrase they were made with: keep the old "
                    "one until they've been removed.\n" if changing else "")
            first = self._ask_one(
                note + "If you forget it, these backups can't be opened anywhere else.\n"
                "Passphrase for scheduled backups:", "Passphrase for scheduled backups")
            if first is None:
                return False
            if not first:
                wx.MessageBox("Type a passphrase, or uncheck Encrypt.", "Backup Schedule",
                              wx.OK | wx.ICON_INFORMATION, self)
                continue
            again = self._ask_one("Type the passphrase again:", "Passphrase again")
            if again is None:
                return False
            if again == first:
                self.new_passphrase = first
                self._sync()
                return True
            wx.MessageBox("The two passphrases are different. Type it again.", "Backup Schedule",
                          wx.OK | wx.ICON_WARNING, self)

    def _on_browse(self, _event):
        start = self.folder.GetValue()
        dialog = wx.DirDialog(self, "Scheduled backups go in which folder?",
                              defaultPath=start if os.path.isdir(start) else "",
                              style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST)
        try:
            if dialog.ShowModal() == wx.ID_OK:
                self.folder.SetValue(dialog.GetPath())
        finally:
            dialog.Destroy()
        self.folder.SetFocus()

    def _on_save(self, event):
        if self.every.GetSelection() != 0:
            folder = self.folder.GetValue().strip()
            problem = self._backup.schedule_folder_problem(folder)
            if problem:
                wx.MessageBox(problem, "Backup Schedule", wx.OK | wx.ICON_WARNING, self)
                self.folder.SetFocus()
                return
            warning = self._backup.schedule_folder_warning(folder)
            if warning and not ask_yes_no(warning, "Backup Schedule", self, warning=True):
                self.folder.SetFocus()
                return
            # Encrypting with no passphrase kept yet: ask for one now.
            if (self.encrypt.GetValue() and not self._has_passphrase
                    and self.new_passphrase is None and not self._ask_passphrase()):
                self.encrypt.SetFocus()
                return
        event.Skip()

    def _on_key(self, event):
        if press_focused_button_on_a_mac(event):
            return
        event.Skip()

    def value(self):
        return self._backup.Schedule(self._backup.SCHEDULES[self.every.GetSelection()],
                                     self.folder.GetValue().strip(), self.keep.GetValue(),
                                     bool(self.encrypt.GetValue() and self._can_encrypt)
                                     or (self._was_encrypted and not self._can_encrypt))


class ChatChooserDialog(wx.Dialog):
    """A list of chats to act on, choosing which (#450, #461). Each row says
    whether it's chosen in its own text ("Restore:" or "Skip:"), so every
    screen reader reads it (a check list box's checks aren't exposed on
    Windows); Space switches the row, and Select All and Select None do all
    of them. The default button says how many: "Restore 3 Chats"."""

    SKIP = "Skip"

    def __init__(self, parent, *, title: str, verb: str, heading: str, heading_name: str,
                 rows, chosen: bool = True, say=None):
        super().__init__(parent, title=title, size=dialog_size(parent, 680, 520),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._title, self._verb = title, verb
        self._rows = list(rows)
        self.chosen = [chosen] * len(self._rows)
        self._say = say or (lambda text: None)
        sizer = wx.BoxSizer(wx.VERTICAL)
        # Its label just before it, which a screen reader takes its name from
        # (_read_only_text).
        sizer.Add(wx.StaticText(self, label=f"{heading_name}:"), 0,
                  wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.heading = _read_only_text(self, heading, heading_name.replace("&", ""),
                                       min_height=90)
        sizer.Add(self.heading, 0, wx.EXPAND | wx.ALL, 8)
        # One name for the list, its label's: with two, JAWS read the first
        # chat twice, each time under another (0.6.9 bld10).
        sizer.Add(wx.StaticText(self, label="Chat &list:"), 0, wx.LEFT | wx.RIGHT, 8)
        self.chats = AccessibleList(self, ListState("Chat list"), on_activate=self.toggle,
                                    takes_enter=False)
        #: The list box itself.
        self.list = self.chats.window
        self.chats.update(self._list_rows())
        # On the dialog, as every dialog here does: Space on the list
        # switches the row, and Enter presses the default button on every
        # platform (GTK would otherwise take it as activating the row, which
        # would switch it). A double-click switches the row too.
        self.Bind(wx.EVT_CHAR_HOOK, self._on_list_key)
        sizer.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        sizer.Add(WrappingText(self, f"Space switches a chat between {verb} and Skip."), 0,
                  wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self._add_options(sizer)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        select_all = wx.Button(self, label="Select &All")
        select_all.Bind(wx.EVT_BUTTON, lambda e: self._set_all(True))
        select_none = wx.Button(self, label="Select &None")
        select_none.Bind(wx.EVT_BUTTON, lambda e: self._set_all(False))
        buttons.Add(select_all, 0, wx.RIGHT, 6)
        buttons.Add(select_none, 0, wx.RIGHT, 6)
        buttons.AddStretchSpacer()
        self.go = wx.Button(self, wx.ID_OK, f"&{verb}")
        self.go.SetDefault()
        self.go.Bind(wx.EVT_BUTTON, self._on_go)
        buttons.Add(self.go, 0, wx.RIGHT, 6)
        buttons.Add(wx.Button(self, wx.ID_CANCEL, "Cancel"), 0)
        sizer.Add(buttons, 0, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self._update_go()
        wx.CallAfter(lambda: self and self.chats.focus())

    def _add_options(self, sizer):
        """Controls between the list and the buttons; none by default."""

    def _text(self, index: int) -> str:
        return f"{self._verb if self.chosen[index] else self.SKIP}: {self._rows[index]}"

    def _list_rows(self):
        return [Row(i, self._text(i)) for i in range(len(self._rows))]

    def _count(self) -> int:
        return sum(self.chosen)

    def _update_go(self):
        count = self._count()
        self.go.SetLabel(f"&{self._verb} {count} Chat{'s' if count != 1 else ''}")
        self.Layout()

    def toggle(self, index: int):
        if not 0 <= index < len(self._rows):
            return
        self.chosen[index] = not self.chosen[index]
        self.chats.update(self._list_rows(), Landing.on(index), announce={index})
        self._update_go()
        self._say(f"{self._verb if self.chosen[index] else self.SKIP}, "
                  f"{self._count()} of {len(self._rows)} chosen.")

    def _set_all(self, value: bool):
        self.chosen = [value] * len(self._rows)
        # Your row is read once: now if you're in the list (Alt+A), else as
        # the focus comes back to it from the button.
        self.chats.update(self._list_rows(), announce=range(len(self._rows)))
        self._update_go()
        self._say(f"{self._count()} of {len(self._rows)} chosen.")
        self.chats.focus()

    def _on_list_key(self, event):
        if press_focused_button_on_a_mac(event):
            return
        on_list = wx.Window.FindFocus() is self.list and not event.HasAnyModifiers()
        if on_list and event.GetKeyCode() == wx.WXK_SPACE:
            self.toggle(self.list.GetSelection())
            return
        if on_list and event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            click = wx.CommandEvent(wx.wxEVT_BUTTON, wx.ID_OK)
            click.SetEventObject(self.go)
            self.go.GetEventHandler().ProcessEvent(click)
            return
        event.Skip()

    def _on_go(self, event):
        if not self._count():
            wx.MessageBox(f"Choose at least one chat to {self._verb.lower()}, or Cancel.",
                          self._title, wx.OK | wx.ICON_INFORMATION, self)
            self.chats.focus()
            return
        event.Skip()

    def chosen_indexes(self):
        return [i for i, chosen in enumerate(self.chosen) if chosen]


class RestoreChooserDialog(ChatChooserDialog):
    """Restore from Backup's choice (#450): which of a backup's chats to
    restore, all chosen to begin with."""

    RESTORE = "Restore"

    def __init__(self, parent, heading: str, rows, say=None):
        super().__init__(parent, title="Restore from Backup", verb=self.RESTORE, heading=heading,
                         heading_name="About this &backup", rows=rows, chosen=True, say=say)
        self.restore = self.go


class ExportChatsDialog(ChatChooserDialog):
    """File, Export Chats (#461): which chats to export, and the format.
    None are chosen to begin with, so a long list isn't all exported by one
    Enter; the folder is asked for afterwards."""

    EXPORT = "Export"
    FORMAT_LABELS = ["Markdown", "Web page", "Plain text"]

    def __init__(self, parent, heading: str, rows, say=None, fmt: str = ""):
        self._initial_format = fmt
        super().__init__(parent, title="Export Chats", verb=self.EXPORT, heading=heading,
                         heading_name="About this e&xport", rows=rows, chosen=False, say=say)

    def _add_options(self, sizer):
        from .. import export
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(wx.StaticText(self, label="&Format:"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.format = wx.Choice(self, choices=self.FORMAT_LABELS)
        set_accessible_name(self.format, "Format")
        codes = [fmt for fmt, _part in export.FORMATS]
        self.format.SetSelection(codes.index(self._initial_format)
                                 if self._initial_format in codes else 0)
        row.Add(self.format, 0)
        sizer.Add(row, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)

    def chosen_format(self) -> str:
        from .. import export
        return export.FORMATS[max(0, self.format.GetSelection())][0]


class RewindDialog(wx.Dialog):
    """Retry from Here (#468; "Rewind to Here" until #596): what to take
    back to before one of your messages, the conversation, the files or
    both, with what that will do in words. ``plan`` is a
    ``rewind.RewindPlan``; ``choice`` holds what was chosen once the
    button is pressed. The button is Retry, or Put Files Back when Files
    only is chosen, so the choice that changes files names itself (#596).

    A choice that can't be done for this chat stays in the group, saying
    "(unavailable)", and What Happens says why; the button on it says so and
    the dialog stays open. One is always chosen, so Tab stops on the group
    (#428)."""

    RETRY_LABEL = "&Retry"
    FILES_LABEL = "&Put Files Back"

    def __init__(self, parent, plan, feedback=None):
        from .. import rewind
        self._plan = plan
        self._feedback = feedback or (lambda text: None)
        self._choices = [value for value, _label in rewind.CHOICES]
        said = plan.message.first_line(60)
        super().__init__(parent, title=f"Retry {plan.chat_title} from before your message: {said}",
                         size=dialog_size(parent, 640, 460),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.choice = ""
        labels = []
        for value, label in rewind.CHOICES:
            if not plan.allowed(value):
                label += " (unavailable)"
            labels.append(label)
        # The access key on the group's label (wx.RadioBox), so Alt+W goes
        # to the chosen option and a screen reader names the group.
        self.what = wx.RadioBox(self, label="&What goes back", choices=labels,
                                majorDimension=1, style=wx.RA_SPECIFY_COLS)
        self.what.SetSelection(self._choices.index(plan.default_choice()))
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.what, 0, wx.EXPAND | wx.ALL, 8)
        happens_label = wx.StaticText(self, label="What &happens:")
        sizer.Add(happens_label, 0, wx.LEFT | wx.RIGHT, 8)
        # Read-only text, not a label, so it's in the Tab order and read by
        # line like the other notes.
        self.happens = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
        set_accessible_name(self.happens, "What happens", read_only_box=True)
        self.happens.SetMinSize(dip(self, -1, 180))
        sizer.Add(self.happens, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        # Wide enough for either name, so the row doesn't move as it changes.
        go = wx.Button(self, wx.ID_OK, self.FILES_LABEL)
        go.SetMinSize(go.GetBestSize())
        go.SetDefault()
        self.go = go
        row.Add(go, 0, wx.RIGHT, 6)
        row.Add(wx.Button(self, wx.ID_CANCEL, "Cancel"), 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.what.Bind(wx.EVT_RADIOBOX, lambda e: self._describe())
        go.Bind(wx.EVT_BUTTON, lambda e: self._go())
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        if gtk_a11y.IS_LINUX:
            # As in Settings: wxGTK links a radio box's label to the control
            # after it at idle time, so Orca would read What Happens as
            # "What goes back". A few idle events at most.
            tries = [0]

            def unlink(event):
                event.Skip()
                tries[0] += 1
                if gtk_a11y.forget_labels(happens_label) or tries[0] >= 20:
                    self.Unbind(wx.EVT_IDLE, handler=unlink)
            self.Bind(wx.EVT_IDLE, unlink)
        self._describe()
        wx.CallAfter(lambda: self and self.what.SetFocus())

    def selected(self) -> str:
        return self._choices[max(0, self.what.GetSelection())]

    def _button_label_marked(self) -> str:
        """The button's label for the chosen option, with its "&"."""
        from .. import rewind
        return self.FILES_LABEL if self.selected() == rewind.FILES else self.RETRY_LABEL

    def button_label(self) -> str:
        """The button's name for the chosen option, without its "&"."""
        return self._button_label_marked().replace("&", "")

    def _describe(self):
        self.happens.ChangeValue(self._plan.describe(self.selected()))
        self.happens.SetInsertionPoint(0)
        label = self._button_label_marked()
        if self.go.GetLabel() != label:
            self.go.SetLabel(label)
            self.Layout()

    def _on_key(self, event):
        if (event.AltDown() and not (event.ControlDown() or event.ShiftDown())
                and event.GetKeyCode() == ord("W")):
            # Windows doesn't take a radio box's label's access key, so
            # Alt+W, shown on "What goes back", did nothing (#468).
            self.what.SetFocus()
            return
        if (event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
                and self._focus() is self.happens):
            # It says where to go, and doesn't press the button as Enter in a
            # read-only box otherwise does (default_button): nothing that may
            # change files should start from reading about it.
            self._feedback(f"Tab to {self.button_label()}, or to Cancel.")
            return
        if press_focused_button_on_a_mac(event):
            return
        event.Skip()

    def _focus(self):
        return wx.Window.FindFocus()

    def _go(self):
        choice = self.selected()
        if not self._plan.allowed(choice):
            wx.MessageBox(self._plan.describe(choice), self.GetTitle(),
                          wx.OK | wx.ICON_INFORMATION, self)
            self.what.SetFocus()
            return
        self.choice = choice
        _end_modal(self, wx.ID_OK)


def give_focus(window) -> None:
    """Avoid reading a tool twice when the dialog already restored focus."""
    if window and wx.Window.FindFocus() is not window:
        window.SetFocus()


#: What a host's Sign In says happened (``done(text, error, outcome)``): a
#: page opened, so Refresh is next; or nothing changed, so focus goes back
#: to Sign In.
SIGN_IN_OPENED = "opened"
SIGN_IN_UNCHANGED = "unchanged"

#: Why a chat started elsewhere can't change its tools here, Claude's or
#: Codex's: said by Delete in the list, as there's no button for it there.
READ_ONLY_TOOLS = ("This chat wasn't started in The Chat Place, so tools can't be turned on or "
                   "off for it here.")


class HandOffsDialog(wx.Dialog):
    """Session, Agent Conversation Hand-offs (#909): how replies go across
    and, when that's automatic, how many exchanges before it stops. One
    dialog, so nothing changes until OK. ``choice``: "approve", "each" (automatic,
    every reply said), "stops" (automatic, only stops said) or, with
    automatic off in Settings, "settings" (open Settings there); ``turn_limit``."""

    LIMIT_LABEL = "Turn &limit (exchanges before it stops):"

    def __init__(self, parent, title: str, choice: str, turn_limit: int, auto_allowed: bool):
        super().__init__(parent, title=f"Hand-offs: {title}", size=dialog_size(parent, 560, 300),
                         style=wx.DEFAULT_DIALOG_STYLE)
        from ..agents import MAX_TURN_LIMIT
        key = key_name(your_key("Ctrl+Shift+E"))
        choices = [("approve", f"Approve each hand-off ({key} passes each reply on)")]
        if auto_allowed:
            choices += [("each", "Automatic, saying every reply"),
                        ("stops", "Automatic, saying only when it stops or needs you")]
        else:
            choices.append(("settings", "Automatic is off in Settings (Agent conversations, on "
                                        "the Chats tab); choose to open Settings there"))
        self._choices = [value for value, _label in choices]
        sizer = wx.BoxSizer(wx.VERTICAL)
        self.how = wx.RadioBox(self, label="&How replies go across",
                               choices=[label for _value, label in choices],
                               majorDimension=1, style=wx.RA_SPECIFY_COLS)
        if not auto_allowed and choice != "approve":
            choice = "settings"
        self.how.SetSelection(self._choices.index(choice))
        sizer.Add(self.how, 0, wx.EXPAND | wx.ALL, 8)
        self.limit_label = wx.StaticText(self, label=self.LIMIT_LABEL)
        sizer.Add(self.limit_label, 0, wx.LEFT | wx.RIGHT, 8)
        self.limit = number_box(self, min=1, max=MAX_TURN_LIMIT, initial=turn_limit)
        set_accessible_name(self.limit, "Turn limit, in exchanges")
        sizer.Add(self.limit, 0, wx.LEFT | wx.RIGHT, 8)
        # The dialog's text, which a screen reader reads as it opens.
        sizer.Add(WrappingText(self, "Each reply passed from one agent to the next is one "
                                     "exchange."), 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.ok = wx.Button(self, wx.ID_OK)
        self.ok.SetDefault()
        row.Add(self.ok, 0, wx.RIGHT, 6)
        row.Add(wx.Button(self, wx.ID_CANCEL), 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.how.Bind(wx.EVT_RADIOBOX, lambda e: self._sync())
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        if gtk_a11y.IS_LINUX:
            # As in RewindDialog: wxGTK links the radio box's label to the
            # control after it at idle time.
            tries = [0]

            def unlink(event):
                event.Skip()
                tries[0] += 1
                if gtk_a11y.forget_labels(self.limit_label) or tries[0] >= 20:
                    self.Unbind(wx.EVT_IDLE, handler=unlink)
            self.Bind(wx.EVT_IDLE, unlink)
        self._sync()
        _fit_width(self)
        _fit_height(self)
        self.CentreOnParent()
        wx.CallAfter(lambda: self and self.how.SetFocus())

    @property
    def choice(self) -> str:
        return self._choices[max(0, self.how.GetSelection())]

    @property
    def turn_limit(self) -> int:
        return self.limit.GetValue()

    def _sync(self):
        """The limit only counts when hand-offs are automatic: Tab skips it
        otherwise."""
        automatic = self.choice in ("each", "stops")
        for control in (self.limit_label, self.limit):
            control.Enable(automatic)

    def _on_key(self, event):
        if (event.AltDown() and not (event.ControlDown() or event.ShiftDown())
                and event.GetKeyCode() == ord("H")):
            # Windows doesn't take a radio box's label's access key (#468).
            self.how.SetFocus()
            return
        if press_focused_button_on_a_mac(event):
            return
        event.Skip()


class ConnectedToolsDialog(wx.Dialog):
    """Tools, Connected Tools (#468): a Claude chat's MCP servers and claude.ai
    connectors, one per row, read in full ("claude.ai Microsoft Learn:
    connected, claude.ai connector, 3 tools"), with Sign In, Reconnect, Turn
    Off (or On) for This Chat and Refresh. The Details box below says more
    about the row you're on: its tools, or why it failed.

    The window does the work through ``host`` (``mcp_host.ClaudeConnectedTools``:
    ``load(done)``, ``sign_in(server, done)``, ``reconnect(server, done)``,
    ``set_off(server, off, done)``, ``note()`` and ``can_turn_off``, and
    ``refresh(done)`` where Refresh has to do more than load), whose
    ``done`` comes back on the UI thread once the work is finished; whoever
    opens it closes the host afterwards. Delete turns the row's server off for this chat (or on again),
    unless the host's ``delete_toggles`` is False (Codex, whose change is a new copy): then Delete
    says ``host.delete_text(server)`` and changes nothing (#596).
    """

    LOADING = "Reading this chat's connected tools..."
    #: Not on a Mac, where a button takes the focus only with Full Keyboard
    #: Access on: it was somewhere else, such as Details, and staying there
    #: didn't count as moving there. The list has it at once, as before.
    WAIT_ON_CLOSE = wx.Platform != "__WXMAC__"
    #: Tools slower than this after the dialog opens have ``LOADING`` said.
    SAY_LOADING_MS = 800

    def __init__(self, parent, title: str, host, feedback=None):
        super().__init__(parent, title=f"Connected Tools: {title}",
                         size=dialog_size(parent, 700, 540),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.host = host
        host.dialog = self
        self._feedback = feedback or (lambda text: None)
        self.rows = []
        self.loaded = False
        self._said_loading = False
        self.load_error = ""
        self._line = ""  # the row saying there are none, while there is one
        #: No tools of the user's own, only perhaps The Chat Place's session
        #: tools: the list then ends with a line saying why (#746).
        self._empty = False
        #: Why an action must wait ("" when none must).
        self.busy = ""
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="&Connected tools:"), 0, wx.LEFT | wx.TOP, 8)
        # Its name is its label; the screen reader says how many rows there are
        # itself (bld13's acceptance test).
        self.tools = AccessibleList(self, ListState("Connected tools"), style=wx.LB_HSCROLL,
                                    on_move=lambda key: self._show_selected(),
                                    on_ready=self._listed,
                                    on_unheard=lambda: wx.CallLater(400, self._say_loading))
        self.list = self.tools.window
        self.list.SetMinSize(dip(self, -1, 170))
        sizer.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.sign_in_btn = wx.Button(self, label="&Sign In")
        self.reconnect_btn = wx.Button(self, label="&Reconnect")
        if getattr(host, 'reconnect_label', None):
            self.reconnect_btn.SetLabel(host.reconnect_label)
        self.toggle_btn = wx.Button(self, label="Turn &Off for This Chat")
        # Claude's only: Codex's tools are chosen for each chat and start off.
        self.new_chats_btn = (wx.Button(self, label="Turn Off for &New Chats")
                              if getattr(host, 'can_set_new_chats', False) else None)
        self.refresh_btn = wx.Button(self, label="Re&fresh")
        for button in (self.sign_in_btn, self.reconnect_btn, self.toggle_btn, self.new_chats_btn,
                       self.refresh_btn):
            if button is not None:
                row.Add(button, 0, wx.RIGHT, 6)
        # A chat started elsewhere can't change its tools here, Claude's or
        # Codex's, and the note says so: a Turn Off for This Chat button there
        # only said "can't" once pressed (#729's acceptance test). Delete in
        # the list still says why.
        self.toggle_btn.Show(bool(host.can_turn_off))
        # Hidden isn't enough: Windows still pressed it on Alt+O, seen under
        # NVDA in the test VM. Disabled, and with no access key, it can't be.
        self.toggle_btn.Enable(bool(host.can_turn_off))
        if not host.can_turn_off:
            self.toggle_btn.SetLabel(self.toggle_btn.GetLabel().replace("&", ""))
        row.AddStretchSpacer()
        self.close_btn = wx.Button(self, wx.ID_CANCEL, "C&lose")
        row.Add(self.close_btn, 0)
        sizer.Add(row, 0, wx.EXPAND | wx.ALL, 8)
        sizer.Add(wx.StaticText(self, label="&Details:"), 0, wx.LEFT, 8)
        self.details = _read_only_text(self, "", "Details", min_height=130)
        sizer.Add(self.details, 1, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.sign_in_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_sign_in())
        self.reconnect_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_reconnect())
        self.toggle_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_toggle())
        if self.new_chats_btn is not None:
            self.new_chats_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_toggle_new_chats())
        self.refresh_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_refresh())
        self.list.Bind(wx.EVT_KEY_DOWN, self._on_list_key)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        self.reload()
        #: The focus is waiting on Close for the rows (``_focus_list``).
        self._on_close = self.WAIT_ON_CLOSE and not self.loaded
        if self._on_close:
            # The focus waits on Close and comes to the list after its rows.
            # JAWS read the first tool three times when it came to a list you
            # were already in (#861, 0.6.9's bld04). Not in Details, whose text
            # is the tool's by the time a screen reader reads it. The list is
            # disabled meanwhile, or Windows gives it the focus as the dialog
            # opens.
            self.list.Disable()
            self.close_btn.SetFocus()
        wx.CallAfter(self._focus_list)

    # -- what it shows ----------------------------------------------------------

    def _alive(self) -> bool:
        return bool(self) and not self.IsBeingDeleted()

    #: The row that stands for no tool: that there are none, or why they
    #: couldn't be read.
    _LINE = ("line",)

    def _focus_list(self):
        """As the dialog opens: into the list, once its rows are in."""
        if not self._alive():
            return
        if not self._on_close:
            self.tools.focus()
            return
        if not self.loaded:
            if not self.close_btn.HasFocus():
                self.close_btn.SetFocus()
            wx.CallLater(self.SAY_LOADING_MS, self._say_loading)
        self.list.Enable()
        self.tools.focus_when_ready()

    def _listed(self):
        """A read's rows (or its line) are in the list: the focus after them,
        if it was on its way, and what waited for them."""
        self.loaded = True
        self.busy = ""
        self.tools.arrival.land()
        self._show_selected()

    def _say_loading(self):
        """The tools are still being read, and nothing on the screen has said
        so to a screen reader: The Chat Place says it, once."""
        if self._alive() and not self.loaded and not self._said_loading and self.IsActive():
            self._said_loading = True
            self._feedback(self.LOADING)

    def _selected(self):
        index = self.list.GetSelection()
        return self.rows[index] if self.loaded and 0 <= index < len(self.rows) else None

    def _show_selected(self):
        server = self._selected()
        label = getattr(self.host, 'toggle_label', None)
        text = (label(server) if label else
                ("Turn &On for This Chat" if server is not None and server.off_for_chat
                 else "Turn &Off for This Chat"))
        # Not shown (a chat started elsewhere): no access key to press it by.
        self.toggle_btn.SetLabel(text if self.host.can_turn_off else text.replace("&", ""))
        if self.new_chats_btn is not None:
            wanted = ("Turn On for &New Chats" if server is not None and server.off_for_new
                      else "Turn Off for &New Chats")
            if self.new_chats_btn.GetLabel() != wanted:
                self.new_chats_btn.SetLabel(wanted)
        if server is None:
            if self.loaded and not self.load_error and self._empty:
                # The line saying there's nothing: how to add one (#746).
                from ..connected_tools_help import empty_help
                # The row's own text first, as for a tool's row.
                text = "\n\n".join((self._line,
                                    empty_help(self._provider()), self.host.note()))
            else:
                text = self.load_error or self.host.note()
            self.details.ChangeValue(text)
            self.details.SetInsertionPoint(0)
            return
        lines = [server.text()]
        if server.status == "failed" and server.error and not server.off_for_chat:
            lines.append(f"Why: {server.error}")
        if server.status == "needs-auth" and not server.off_for_chat:
            lines.append(getattr(self.host, 'provider_name', 'Claude') +
                         " can't use it until it's signed in. Sign In explains the next step.")
        if getattr(server, "off_for_new", False):
            lines.append("New chats start with this tool off, and The Chat Place doesn't tell "
                         "you when Claude can't use it.")
        if getattr(server, "not_in_folder", False):
            lines.append(self._not_here_text(server))
        if server.is_session_tools:
            lines.append("The Chat Place gives its own chats these tools, so commands such as "
                         "/wrap work. They can't be turned off here.")
        if server.tools and not server.off_for_chat:
            lines += ["", "Tools:"] + [f"  {name}" for name in server.tools]
        lines += ["", self.host.note()]
        self.details.ChangeValue("\n".join(lines))
        self.details.SetInsertionPoint(0)

    def _provider(self) -> str:
        return getattr(self.host, 'provider_name', 'Claude')

    def _tool_counts(self):
        """Each provider's count from its last read, kept by the window for
        this run (#746), or None where there's no window to keep it."""
        counts = getattr(getattr(self.host, 'frame', None), 'connected_tool_counts', None)
        return counts if isinstance(counts, dict) else None

    def _fill(self, rows, select=None, refreshed: bool = False, stay_on: str = "",
              announce: str = ""):
        """Show ``rows``, on row ``select``. None, as when the dialog opens,
        is the first of the user's own tools, or the line saying why there are
        none (#746). ``stay_on``: the name of the tool row ``select`` was,
        which can be on another row now. ``refreshed``: read again by Refresh,
        which goes to that line if the last tool has gone since. ``announce``:
        the name of the tool just changed, whose row is read if you're on it."""
        from ..connected_tools_help import empty_line, not_all_listed, own_tools
        self.rows = list(rows or [])
        self.load_error = ""
        mine = own_tools(self.rows)
        was_empty, self._empty = self._empty, not mine
        not_known = not_all_listed(self.rows)
        counts = self._tool_counts()
        if counts is not None:
            if not_known:
                # Nor an earlier chat's: this is the last one checked now.
                counts.pop(self._provider(), None)
            else:
                counts[self._provider()] = len(mine)
        if stay_on and not (0 <= (select or 0) < len(self.rows)
                            and self.rows[select or 0].name == stay_on):
            # A new idle Claude Code lists a turned-off tool after the rest,
            # and a tool added since can come before this one.
            select = next((i for i, r in enumerate(self.rows) if r.name == stay_on), select)
        lines = self._tool_rows()
        if self._empty:
            # A row of its own after any of The Chat Place's session tools, so
            # it's what's read as the list opens; no tool is selected on it.
            self._line = empty_line(self._provider(), counts, not_known=not_known)
            lines.append(Row(self._LINE, self._line, inert=True))
            # Also when the last tool has just gone (Refresh): the row you
            # were on is another now, and the line is what Refresh says.
            if select is None or (refreshed and not was_empty):
                select = len(self.rows)
        elif select is None:
            # Not always the first row: Codex lists its servers, then The Chat
            # Place's session tools, then ChatGPT's apps.
            select = next(i for i, r in enumerate(self.rows) if r is mine[0])
        landing = Landing.on(lines[max(0, min(select or 0, len(lines) - 1))].key)
        self.tools.update(lines, landing, announce=[r.key for r, tool in zip(lines, self.rows)
                                                    if tool.name == announce])
        self._show_selected()

    def _tool_rows(self):
        """A row for each tool, by its name."""
        return [Row(key, tool.text())
                for key, tool in zip(unique_keys([t.name for t in self.rows]), self.rows)]

    def _set_row(self, index: int, text: str):
        """Tool ``index``'s row reads ``text``, told if you're on it."""
        rows = self.tools.rows
        rows[index] = dataclasses.replace(rows[index], text=text)
        self.tools.update(rows, announce=[rows[index].key])

    def _failed(self, error: str):
        self.rows = []
        self._empty = False  # not known: the read failed
        self.load_error = f"Couldn't read the connected tools. {error}"
        self.tools.update([Row(self._LINE, self.load_error, inert=True)], Landing.on(self._LINE))
        self._show_selected()

    def on_refresh(self, read_again: bool = True):
        """Read the list again, staying on the same row and saying how it
        came out: focus stays on the button, so nothing else would."""
        server = self._selected()
        if server is None:
            # On the line saying there were none (#746), or that the list
            # couldn't be read: the first of the user's own once there are
            # some, such as the tool just added, not the session tools.
            self.reload(announce=True, read_again=read_again)
            return
        self.reload(self.list.GetSelection(), announce=True, read_again=read_again, stay_on=server.name)

    def refresh_when_free(self):
        """A refresh nobody pressed (a sign-in finished, #729's review):
        while something else is under way it waits for it, rather than
        showing a "Still ..." box titled for a button nobody pressed."""
        if not self._alive():
            return
        if self.busy:
            wx.CallLater(1000, self.refresh_when_free)
            return
        self.on_refresh(read_again=False)

    def reload(self, select=None, read_again: bool = False, announce: bool = False, stay_on: str = ""):
        from ..claude_mcp import tools_summary
        if self.busy:
            self._tell(self.busy, back_to=self.refresh_btn, title=self._title(self.refresh_btn))
            return
        self.busy = "Still reading the connected tools. Try again in a moment."
        self.loaded = self._said_loading = False
        self.tools.set_busy(self.LOADING)
        self.details.ChangeValue(self.host.note())

        def done(rows, error):
            if not self._alive():
                return
            if error:
                self._failed(error)
            else:
                self._fill(rows, select, refreshed=announce, stay_on=stay_on)
            if announce:
                # With nothing of the user's, the reason, as the list's row says it.
                self._feedback(self.load_error or (self._line if self._empty
                                                   else tools_summary(self.rows)))
        if read_again and hasattr(self.host, 'read_again'):
            self.host.read_again()
        # A Claude chat's Refresh starts a new idle Claude Code, which a load
        # doesn't need to; Codex reads its settings each time either way.
        ((announce and getattr(self.host, 'refresh', None)) or self.host.load)(done)

    # -- keys -------------------------------------------------------------------

    def _on_list_key(self, event):
        # A Mac's Delete key is Backspace.
        if (event.GetKeyCode() in (wx.WXK_DELETE, wx.WXK_NUMPAD_DELETE, wx.WXK_BACK)
                and not event.HasAnyModifiers()):
            # In Codex, changing a tool makes a whole new chat, too much for
            # one key: Delete says how instead (#596). A chat that can't
            # change its tools still hears why from on_toggle.
            if not getattr(self.host, 'delete_toggles', True) and self.host.can_turn_off:
                # The same checks as the button's first: while loading or
                # copying, after a failed read, or on a row with no tool.
                server = self._server_for("change", self.list, self.toggle_btn)
                if server is None:
                    return
                title = self._title(self.toggle_btn, server)
                if not getattr(server, "can_be_denied", True):
                    self._tell(f"{server.label} can't be turned off here.", title=title)
                    return
                self._tell(self.host.delete_text(server), title=title)
                return
            self.on_toggle()
            return
        event.Skip()

    def _on_key(self, event):
        if press_focused_button_on_a_mac(event):
            return
        event.Skip()

    # -- actions ----------------------------------------------------------------

    #: A message box's title when nothing more fitting is given.
    TITLE = "Connected Tools"
    #: Delete's box, in a chat whose tools can't change here.
    READ_ONLY_TITLE = "Tools"

    def _tell(self, text: str, icon=wx.ICON_INFORMATION, back_to=None, title: str = ""):
        """A message box, then focus on ``back_to`` (the list by default).
        ``title`` names what it's about ("Sign In: notion"): with this
        dialog's own title, "Connected Tools: hello dialog" was said twice,
        once for each window (#729's acceptance test)."""
        wx.MessageBox(text, title or self.TITLE, wx.OK | icon, self)
        if self._alive():
            give_focus(back_to or self.list)

    @staticmethod
    def _title(button, server=None, verb: str = "") -> str:
        """A message box's title for ``button``'s action (or ``verb``), on
        ``server``: "Sign In: notion", or "Reconnect" with no tool to name."""
        verb = verb or (button.GetLabelText() if isinstance(button, wx.Button)
                        else ConnectedToolsDialog.TITLE)
        label = getattr(server, "label", "") if server is not None else ""
        return f"{verb}: {label}" if label and not getattr(server, "informational", False) else verb

    def _server_for(self, action: str, back_to, button=None, verb: str = ""):
        """The selected server, or None after saying why there isn't one, in
        a box titled ``verb``, or for ``button`` (``back_to``, when it's a
        button)."""
        title = self._title(button or (back_to if isinstance(back_to, wx.Button) else None),
                            verb=verb)
        if self.busy:
            self._tell(self.busy, back_to=back_to, title=title)
            return None
        if self.load_error:
            self._tell(self.load_error + " Press Refresh to try again.", back_to=back_to,
                       title=title)
            return None
        server = self._selected()
        if server is not None and getattr(server, "informational", False):
            self._tell(server.text(), back_to=back_to, title=title)
            return None
        if server is None:
            self._tell(f"Select a connected tool to {action} first.", back_to=back_to, title=title)
        elif getattr(server, "placeholder", False):
            # Codex's "Apps unavailable" row: no tool to act on (#818).
            self._tell(f"{server.text()}. Press Refresh to try again.", back_to=back_to, title=title)
            return None
        return server

    @staticmethod
    def _not_here_text(server) -> str:
        return (f"{server.label} isn't in this chat's folder. It's listed so you can change "
                "whether new chats have it; nothing else applies to it here.")

    def _not_here(self, server, back_to, title: str = "") -> bool:
        """Says why, on a row listed only for the new-chats setting."""
        if not getattr(server, "not_in_folder", False):
            return False
        self._tell(self._not_here_text(server), back_to=back_to,
                   title=title or self._title(back_to, server))
        return True

    def _off_text(self, server) -> str:
        hint = getattr(self.host, 'turn_on_hint', "Turn it on first.")
        return f"{server.label} is off for this chat. {hint}"

    def on_sign_in(self):
        server = self._server_for("sign in to", self.sign_in_btn)
        if server is None or self._not_here(server, self.sign_in_btn):
            return
        title = self._title(self.sign_in_btn, server)

        def tell(text, icon=wx.ICON_INFORMATION, back_to=self.sign_in_btn):
            self._tell(text, icon, back_to=back_to, title=title)
        if server.missing and not server.off_for_chat:  # Codex: selected, then removed
            tell(server.text())
            return
        if server.missing:
            tell(self._off_text(server))
            return
        if server.is_session_tools:
            tell(f"{server.label} has nothing to sign in to.")
            return
        nothing = getattr(self.host, 'nothing_to_sign_in', None)
        if nothing and nothing(server):
            # Codex: a stdio server, or one with a token (#729).
            tell(nothing(server))
            return
        if server.status == "connected":
            tell(f"{server.label} is connected already.")
            return
        self.busy = "Still asking for sign-in information. Try again in a moment."

        def done(text, error, outcome=SIGN_IN_OPENED):
            """``outcome``, from the host, says where focus goes after the
            box: back to Sign In when nothing changed (the page declined,
            nothing to sign in to) or it failed, to Refresh once a page
            opened (#729's acceptance test). Said in a box, which screen
            readers always read, where a spoken line could be lost as focus
            moves back to this dialog."""
            if not self._alive():
                return
            self.busy = ""
            if error:
                tell(f"Couldn't start signing in to {server.label}. {error}", wx.ICON_WARNING)
            else:
                tell(text, back_to=self.sign_in_btn if outcome == SIGN_IN_UNCHANGED
                     else self.refresh_btn)
        self.host.sign_in(server, done)

    def on_reconnect(self):
        server = self._server_for("reconnect", self.reconnect_btn)
        if server is None or self._not_here(server, self.reconnect_btn):
            return
        title = self._title(self.reconnect_btn, server)
        if server.missing and not server.off_for_chat:  # Codex: selected, then removed
            self._tell(server.text(), back_to=self.reconnect_btn, title=title)
            return
        if server.off_for_chat or server.missing:
            self._tell(self._off_text(server), back_to=self.reconnect_btn, title=title)
            return
        index = self.list.GetSelection()
        self.busy = f"Still reconnecting {server.label}. Try again in a moment."
        self._set_row(index, f"{server.label}: reconnecting...")

        def done(rows, error):
            if not self._alive():
                return
            self.busy = ""
            if error:
                self._set_row(index, server.text())
                self._tell(f"Couldn't reconnect {server.label}. {error}", wx.ICON_WARNING,
                           back_to=self.reconnect_btn, title=title)
                return
            # As in on_toggle: a new idle Claude Code can list it on another
            # row, and the next Turn Off would be for the one now here.
            self._fill(rows, index, stay_on=server.name)
            now = next((r for r in self.rows if r.name == server.name), None)
            self._tell(now.text() if now is not None else f"{server.label} reconnected.",
                       back_to=self.list, title=title)
        self.host.reconnect(server, done)

    def on_toggle(self):
        # Reached by Delete in the list too; in a chat started elsewhere the
        # button isn't shown, so focus goes back to the list.
        shown = self.toggle_btn.IsShown()
        focus = wx.Window.FindFocus()
        back = self.toggle_btn if shown else self.list
        if focus is not None and focus.GetTopLevelParent() is self:
            back = focus
        # A box isn't titled for a button that isn't there.
        verb = "" if shown else self.READ_ONLY_TITLE
        server = self._server_for("turn off", back, self.toggle_btn if shown else None, verb)
        title = self._title(self.toggle_btn, server, verb)
        if server is None or self._not_here(server, back, title):
            return
        if not self.host.can_turn_off:
            self._tell(READ_ONLY_TOOLS, back_to=back, title=title)
            return
        if not getattr(server, "can_be_denied", True):
            self._tell(f"{server.label} can't be turned off here.", back_to=back, title=title)
            return
        index = self.list.GetSelection()
        # Turning one on again can need the list read afresh.
        self.busy = "Still changing that tool. Try again in a moment."

        def done(rows, error):
            if not self._alive():
                return
            self.busy = ""
            if error:
                self._tell(error, wx.ICON_WARNING, back_to=back, title=title)
                return
            # On the same tool: turned on again, a new idle Claude Code may
            # list it on another row.
            self._fill(rows, index, stay_on=server.name, announce=server.name)
            if focus is not None and focus.GetTopLevelParent() is self:
                give_focus(focus)
        self.host.set_off(server, not server.off_for_chat, done)

    def on_toggle_new_chats(self):
        """Turn Off (or On) for New Chats. The host says what it did: focus
        can be in the list, and not every screen reader reads a label change."""
        server = self._server_for("turn off", self.new_chats_btn)
        if server is None:
            return
        title = self._title(self.new_chats_btn, server)
        if not server.can_be_denied:
            self._tell(f"{server.label} can't be turned off here.", back_to=self.new_chats_btn,
                       title=title)
            return
        index = self.list.GetSelection()
        focus = wx.Window.FindFocus()

        def done(rows, error):
            if not self._alive():
                return
            if error:
                self._tell(error, wx.ICON_WARNING, back_to=self.new_chats_btn, title=title)
                return
            # Not announced: the row would be read on top of what the host
            # just said. It's there on say-line, and as you come back to it.
            self._fill(rows, index, stay_on=server.name)
            if focus is not None and focus.GetTopLevelParent() is self:
                give_focus(focus)
        self.host.set_off_for_new(server, not server.off_for_new, done)


#: After why a form can't be shown: what its two buttons then do. Neutral,
#: as Codex's connected tools ask through this dialog too.
FORM_PROBLEM_CHOICES = ("Decline tells the tool no. Answer Later leaves the turn waiting until "
                        "you come back and decline, or stop the turn.")


class ElicitationDialog(wx.Dialog):
    """A connected tool (an MCP server) asking for input mid-turn (#468),
    opened with Answer (Ctrl+Shift+A) like Claude's own requests.

    It opens on the server's message, read-only, to read by line. A form
    has one labelled control per thing it asks for, in the server's order:
    a text box for text and numbers, a check box for yes or no, a list to
    choose one from, and check boxes to choose several. Send checks what's
    needed and sends it; Decline refuses. Enter sends only from inside the
    form or on Send: a stray Enter in the message must not send what the
    server filled in for you, so it says where to go instead. With nothing to
    fill in it's the same, as Send is then the whole answer: "Delete the
    production table?" with no fields is confirmed by sending. A form that
    can't be shown has only Decline and Answer Later, and its note says what
    each does.

    A page to open has Open in Browser instead of the form, and opens on an
    Address box above the message. That box is The Chat Place's words about
    where the page really is, so a message can't get in first or pose as them.
    Enter in a read-only box says where to go here too, and never opens a page.
    Answer Later (Escape) leaves it waiting.

    ``title``: the window's title in place of "<tool> asks: <chat>", for a
    page The Chat Place asks about itself, such as Connected Tools' Sign In
    ("Sign In to notion", #729's acceptance test): "notion asks: hello"
    named the chat, not what the page was for. ``can_wait=False``: nothing
    is waiting for an answer, so there's no Answer Later, and Escape
    declines.
    """

    def __init__(self, parent, session_title: str, request, feedback=None, *, title: str = "",
                 can_wait: bool = True):
        from ..claude_mcp import is_web_url
        problem = request.form_problem()
        # A page to open is a few lines and a button: no room kept for a form.
        super().__init__(parent, title=title or f"{request.server_label} asks: {session_title}",
                         size=dialog_size(parent, 680, 380 if request.is_url or problem else 540),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.request = request
        self._feedback = feedback or (lambda text: None)
        self.action = ""
        self.content = None
        self.fields = request.fields()
        self._controls = {}  # key -> control, or [(value, check box)] for several
        # The room a form's words have: labels and descriptions wrap to it,
        # as the form only scrolls up and down. To the boxes' right edge, 8
        # pixels in from each side (the panel's 2 and a field's 6), keeping a
        # scroll bar's width in case the form needs one.
        self._wrap_width = (self.GetClientSize().width - 16
                            - max(wx.SystemSettings.GetMetric(wx.SYS_VSCROLL_X, self), 0))
        outer = wx.BoxSizer(wx.VERTICAL)
        self.can_open = request.is_url and is_web_url(request.url)
        self.address_text = self.note_text = None
        # A box sits right under its label, with the 2 pixels other dialogs
        # have, not a border's 8 more.
        box_flags = wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM
        if request.is_url:
            outer.Add(wx.StaticText(self, label="&Address:"), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
            # Its text is one line, so the line a screen reader reads as the
            # box gets focus includes both host and address. Not
            # wrapped, as a long address has no spaces: the box broke the
            # line after "Opens host:" (#729's review). Not a one-line box:
            # Tab and Shift+Tab went past one, and NVDA read it twice as the
            # dialog opened (#763). One line high, with the scroll bar for
            # sideways only.
            self.address_text = _read_only_text(self, request.address_text(), "Address",
                                                min_height=44,
                                                style=wx.TE_DONTWRAP | wx.TE_NO_VSCROLL)
            outer.Add(self.address_text, 0, box_flags, 8)
        elif problem:
            outer.Add(wx.StaticText(self, label="&Note:"), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
            # It never can be shown, so "answer later" needs saying what it's
            # for: leaving the request open, not a second try (#596).
            self.note_text = _read_only_text(self, f"{problem} {FORM_PROBLEM_CHOICES}", "Note",
                                             min_height=60)
            outer.Add(self.note_text, 0, box_flags, 8)
        outer.Add(wx.StaticText(self, label="&Message:"), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.message_text = _read_only_text(self, request.detail(), "Message", min_height=110)
        outer.Add(self.message_text, 0 if self.fields else 1, box_flags, 8)
        self.form_panel = None
        sizer = None
        #: Alt+letter -> a choose-several field's first box, as Windows doesn't
        #: reliably take a group's access key (What to Rewind's too), or a
        #: check box, as it would tick it as well: these move, and only move.
        self._group_keys = {}
        # The Message label and the buttons have these; each field then takes
        # one of its own (ui_text.choose_access_key).
        self._keys_taken = set("msdl")
        if self.fields:
            panel = self.form_panel = wx.ScrolledWindow(self, style=wx.VSCROLL)
            panel.SetScrollRate(0, 20)
            sizer = wx.BoxSizer(wx.VERTICAL)
            for f in self.fields:
                self._add_field(panel, sizer, f)
            panel.SetSizer(sizer)
            # 2 here and each field's 6 line up with the Message box's 8.
            outer.Add(panel, 1, wx.EXPAND | wx.ALL, 2)
        row = wx.BoxSizer(wx.HORIZONTAL)
        if request.is_url:
            self.send_btn = wx.Button(self, label="&Open in Browser")
            self.send_btn.Enable(self.can_open)
        elif problem:
            self.send_btn = None
        else:
            self.send_btn = wx.Button(self, label="&Send")
        self.decline_btn = wx.Button(self, label="&Decline")
        self.later_btn = wx.Button(self, wx.ID_CANCEL, "Answer &Later") if can_wait else None
        buttons = [b for b in (self.send_btn, self.decline_btn, self.later_btn) if b is not None]
        for button in buttons:
            row.Add(button, 0, wx.RIGHT if button is not buttons[-1] else 0, 6)
        # A form's Enter sends, from inside the form (_on_key; what's needed
        # is checked first); a page to open needs its button pressed, so a
        # stray Enter never opens a server's link.
        (self.decline_btn if request.is_url or problem else self.send_btn).SetDefault()
        outer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(outer)
        if self.form_panel is not None:
            # The form's own height, up to the size given; past that it
            # scrolls (as Claude's questions do, #176).
            self.form_panel.SetMinSize((-1, sizer.GetMinSize().height))
            _fit_height(self, max_height=self.GetSize().height)
            self.form_panel.SetMinSize((-1, -1))
            self.Layout()
            self.form_panel.FitInside()
        self.SetEscapeId(wx.ID_CANCEL if can_wait else self.decline_btn.GetId())
        if self.send_btn is not None:
            self.send_btn.Bind(wx.EVT_BUTTON, self._on_send)
        self.decline_btn.Bind(wx.EVT_BUTTON, self._on_decline)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        # Set as it starts, before it's shown, as the question dialog does.
        self.Bind(wx.EVT_INIT_DIALOG, self._on_init_dialog)

    def _add_field(self, panel, sizer, f):
        name = f.spoken_name()
        # A server's own words: an "&" is shown, not taken as an access key.
        # The key comes from the field's own name, never "(required)".
        key = choose_access_key(f.label, self._keys_taken)
        plain_label = f.label + (" (required)" if f.required else "")
        glyph = _check_box_glyph(self)
        box_width = self._wrap_width - glyph
        # A choose-several group's frame, and its 4 around each thing in it.
        in_group = self._wrap_width - dip_width(self, 12) - 8

        def words(text, width=self._wrap_width):
            return wx.StaticText(panel, label=_wrapped(panel, text, width).replace("&", "&&"))
        if f.kind == "boolean":
            control = wx.CheckBox(panel, label=mark_access_key(
                _wrapped(panel, plain_label, box_width), key))
            control.SetValue(f.default is True)
            set_accessible_name(control, name)
            sizer.Add(control, 0, wx.ALL, 6)
            if f.description:
                # Indented to the box's words, and ending where the boxes do.
                sizer.Add(words(f.description, self._wrap_width - 18), 0, wx.LEFT, 24)
                # A gap after it, so it reads with its own control (#468).
                sizer.AddSpacer(6)
            self._controls[f.key] = control
            if key:
                # Through _on_key, as Windows ticks a check box on its Alt key
                # as well as moving to it: seen with real keys, Alt+B went
                # unticked, ticked, unticked. A box a server ticked for you
                # could be turned off just by going to it.
                self._group_keys[ord(key.upper())] = control
            return
        if f.kind == "multi":
            # A group, as the question dialog's: the boxes are its siblings
            # and inside its rectangle, which is how JAWS and NVDA find a
            # group's label when Tab moves in. wx logs that they "should be"
            # its children. The first box's name says the rest: a screen
            # reader that doesn't read the group still hears it as you arrive.
            boxes = []
            chosen = f.default if isinstance(f.default, list) else []
            with wx.LogNull():
                group = wx.StaticBoxSizer(wx.VERTICAL, panel, mark_access_key(plain_label, key))
                for value, text in f.choices:
                    box = wx.CheckBox(panel, label=_wrapped(panel, text, in_group - glyph)
                                      .replace("&", "&&"))
                    box.SetValue(value in chosen)
                    set_accessible_name(box, f"{name}: {text}" if not boxes
                                        else f"{f.label}: {text}")
                    group.Add(box, 0, wx.ALL, 4)
                    boxes.append((value, box))
                if f.description:
                    group.Add(words(f.description, in_group), 0, wx.ALL, 4)
                sizer.Add(group, 0, wx.EXPAND | wx.ALL, 6)
            self._controls[f.key] = boxes
            if key and boxes:
                self._group_keys[ord(key.upper())] = boxes[0][1]
            return
        # The label just before its control, the description after it:
        # Windows names a list from the text just before it, and its access
        # key goes to the control after it.
        sizer.Add(wx.StaticText(panel, label=mark_access_key(
            _wrapped(panel, plain_label + ":", self._wrap_width), key)),
            0, wx.LEFT | wx.RIGHT | wx.TOP, 6)
        if f.kind == "choice":
            # A list, not radio buttons: Tab reaches it with nothing chosen
            # (#428), and "(none)" leaves an optional one unanswered.
            texts = ([] if f.required else ["(none)"]) + [text for _v, text in f.choices]
            control = wx.Choice(panel, choices=texts)
            # A long choice mustn't widen the form past the dialog.
            control.SetMinSize((min(control.GetBestSize().width, self._wrap_width), -1))
            values = [v for v, _t in f.choices]
            if f.default in values:
                control.SetSelection(values.index(f.default) + (0 if f.required else 1))
            elif not f.required:
                control.SetSelection(0)
        else:
            control = wx.TextCtrl(panel)
            if isinstance(f.default, (str, int, float)) and not isinstance(f.default, bool):
                control.ChangeValue(str(f.default))
        set_accessible_name(control, name)
        # No gap above: a box sits right under its label, as the Message box does.
        sizer.Add(control, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        if f.help_text():
            sizer.Add(words(f.help_text()), 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        self._controls[f.key] = control

    def values(self) -> dict:
        """What's entered, as claude_mcp.form_content takes it."""
        values = {}
        for f in self.fields:
            control = self._controls[f.key]
            if f.kind == "boolean":
                values[f.key] = control.GetValue()
            elif f.kind == "multi":
                values[f.key] = [value for value, box in control if box.GetValue()]
            elif f.kind == "choice":
                index = control.GetSelection() - (0 if f.required else 1)
                values[f.key] = f.choices[index][0] if 0 <= index < len(f.choices) else None
            else:
                values[f.key] = control.GetValue()
        return values

    def control_for(self, key: str):
        """The control to put focus on for a field (a set's first box)."""
        control = self._controls.get(key)
        return control[0][1] if isinstance(control, list) and control else control

    def _on_init_dialog(self, event):
        event.Skip()
        give_focus(self.address_text or self.note_text or self.message_text)

    def _focus(self):
        return wx.Window.FindFocus()

    def _enter_may_send(self, focus) -> bool:
        """Whether Enter may reach the default button with ``focus`` where it
        is. It may not from the Message box, where the dialog opens: Answer
        then Enter would send whatever the server filled in, even a "yes,
        delete it" it had already ticked. A form with no fields is no
        different: sending it is that yes. A page's default is Decline, and
        has no such worry."""
        if self.request.is_url or self.send_btn is None or isinstance(focus, wx.Button):
            return True
        while focus is not None:
            if focus is self.form_panel:
                return True
            focus = focus.GetParent()
        return False

    def _in_read_only_box(self, focus) -> bool:
        return focus is not None and any(
            focus is box for box in (self.address_text, self.note_text, self.message_text))

    def _where_to_go(self) -> str:
        """What Enter says where it mustn't do anything else."""
        if self.request.is_url and self.can_open:
            return "Tab to Open in Browser, or to Decline."
        if self.request.is_url or self.send_btn is None:
            return "Tab to Decline."
        return "Tab to the form, or to Send." if self.fields else "Tab to Send, or to Decline."

    def _on_key(self, event):
        # Not on a Mac, which has no access keys: Option and a letter types.
        if (sys.platform != "darwin" and event.AltDown()
                and not (event.ControlDown() or event.ShiftDown())
                and event.GetKeyCode() in self._group_keys):
            self._group_keys[event.GetKeyCode()].SetFocus()
            return
        if press_focused_button_on_a_mac(event):
            return
        if shift_enter_in_one_line_box(event, [c for c in self._controls.values()
                                               if isinstance(c, wx.TextCtrl)]):
            return
        if event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            focus = self._focus()
            # Here, before the box, which would press the default button
            # (default_button): Enter in a page's boxes never acts, it says
            # where to go (the user guide says so). It was written when a
            # read-only box kept Enter and said nothing, which sounds like a
            # broken key.
            if self._in_read_only_box(focus) and (self.request.is_url or self.send_btn is None):
                self._feedback(self._where_to_go())
                return
            if not self._enter_may_send(focus):
                self._feedback(self._where_to_go())
                return
        event.Skip()

    def _on_send(self, _event=None):
        from ..claude_mcp import ACCEPT, form_content
        if self.request.is_url:
            if self.can_open:
                self.action, self.content = ACCEPT, None
                self.EndModal(wx.ID_OK)
            return
        content, problem, wrong = form_content(self.fields, self.values(), with_field=True)
        if problem:
            wx.MessageBox(problem, self.GetTitle(), wx.OK | wx.ICON_INFORMATION, self)
            target = self.control_for(wrong) if wrong else None
            give_focus(target or self.send_btn)
            return
        self.action, self.content = ACCEPT, content
        self.EndModal(wx.ID_OK)

    def _on_decline(self, _event=None):
        from ..claude_mcp import DECLINE
        self.action, self.content = DECLINE, None
        self.EndModal(wx.ID_OK)
CHAT_OPTIONS_NOTE = (
    "Run as agent runs the chat as one of the agents Claude Code knows for its folder, with "
    "that agent's instructions and tools. Instructions are added to Claude's own for every turn "
    "in this chat. Output style changes how Claude writes its replies. More folders lets "
    "Claude work in other folders too; they show in Chat Permissions, where you can take one "
    "back.")
#: More Folders' one row when there are none.
NO_MORE_FOLDERS = "No more folders."
#: Added for a chat that already exists.
CHAT_OPTIONS_LATER_NOTE = "Changes apply from the chat's next turn."
#: A Codex chat's note. There's no "Folder edits mode": the folders are
#: writable only under Change Permission Mode's "Can edit files" choices
#: (#596).
CODEX_CHAT_OPTIONS_NOTE = (
    "Instructions are sent with each Codex turn. Codex can change files in these folders only "
    "when its permission mode lets it edit files.")
#: ...and once the chat has started.
CODEX_CHAT_OPTIONS_LATER_NOTE = ("A folder you remove is left out of the next turn. Changes apply "
                                 "when you choose OK.")


class ChatOptionsDialog(wx.Dialog):
    """A Claude chat's agent, instructions, output style and more folders
    (#468): from New Session and Continue Here before the chat starts, and
    Chat, Chat Settings, Chat Options for a chat of The Chat Place's own.

    The agents and styles are the folder's, from Claude Code (``choices``, a
    ``chat_options.ChatChoices``); when they aren't known yet,
    ``load_choices(folder, done)`` gets them and calls ``done(choices)`` on
    the UI thread (None if Claude Code couldn't say), and maybe again with
    fresher ones. ``model`` is the chat's own, which an agent's is measured
    against."""

    def __init__(self, parent, chat_title: str, folder: str, options=None, folders=(),
                 choices=None, load_choices=None, existing: bool = False, feedback=None,
                 model: str = "", provider: str = "claude", busy=None,
                 billing: str = "subscription"):
        from ..chat_options import ChatOptions
        super().__init__(parent, title=f"Chat Options: {chat_title}" if chat_title
                         else "Chat Options", size=dialog_size(parent, 620, 670),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._provider = provider
        self._folder = folder
        self._options = options or ChatOptions()
        if provider in ('codex', 'codex-api'):
            self._options = ChatOptions(instructions=self._options.instructions)
        self._choices = choices
        self._chat_model = model
        #: How the chat is charged (#658): on API credits an agent's own
        #: model is charged to the credits too, so it isn't refused.
        self._billing = billing
        self._feedback = feedback or (lambda text: None)
        #: What to say instead of closing on OK, "" when it may close.
        self._busy = busy
        self._agent_values = [""]
        self._style_values = [""]
        sizer = wx.BoxSizer(wx.VERTICAL)
        grid = wx.FlexGridSizer(cols=2, vgap=8, hgap=8)
        grid.AddGrowableCol(1, 1)
        # "Run as agent", not "Agent": an agent conversation and a subagent
        # are other things (#596).
        grid.Add(wx.StaticText(self, label="Run as &agent:"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.agent = wx.Choice(self)
        set_accessible_name(self.agent, "Run as agent")
        grid.Add(self.agent, 1, wx.EXPAND)
        # The chosen agent's whole description, to read by line: the list
        # names the agent only, as a description cut to fit it stopped
        # mid-word ("searching for c…").
        grid.Add(wx.StaticText(self, label="Agent descri&ption:"), 0, wx.ALIGN_TOP)
        self.agent_about = _read_only_text(self, "", "Agent description", min_height=60)
        grid.Add(self.agent_about, 1, wx.EXPAND)
        self.agent.Bind(wx.EVT_CHOICE, lambda e: self._show_agent_about())
        grid.Add(wx.StaticText(self, label="Output &style:"), 0, wx.ALIGN_CENTER_VERTICAL)
        self.style = wx.Choice(self)
        set_accessible_name(self.style, "Output style")
        grid.Add(self.style, 1, wx.EXPAND)
        sizer.Add(grid, 0, wx.EXPAND | wx.ALL, 10)
        if provider in ('codex', 'codex-api'):
            grid.ShowItems(False)
            sizer.Hide(grid)

        sizer.Add(wx.StaticText(self, label="&Instructions for this chat:"), 0, wx.LEFT, 10)
        # Enter starts a new line, as in the reply box; Ctrl+Enter is OK.
        self.instructions = TypingBox(self, value=self._options.instructions)
        set_accessible_name(self.instructions, "Instructions for this chat")
        # No SetMaxLength: on Windows it silently drops the end of a long
        # paste, and GTK's multi-line box has none. OK says they're too long.
        self.instructions.SetMinSize(dip(self, -1, 110))
        sizer.Add(self.instructions, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        sizer.Add(wx.StaticText(self, label="More &folders:"), 0, wx.LEFT, 10)
        # The folders chosen; the list shows a row saying there are none
        # rather than nothing, which a screen reader read as "unknown" (#468).
        self._folders = list(folders)
        self.folders = wx.ListBox(self, choices=self._folders or [NO_MORE_FOLDERS],
                                  style=wx.LB_SINGLE)
        # The name is the label; the hint is its description, read after the
        # name and role (bld13's acceptance test). The name needs an
        # accessible of its own: SetName doesn't reach JAWS and NVDA for a
        # list box.
        set_accessible_name(self.folders, "More folders")
        set_list_description(self.folders, "Delete removes one")
        set_list_items_accessible(self.folders, lambda: "More folders",
                                  lambda index: None)
        self.folders.SetMinSize(dip(self, -1, 70))
        self.folders.SetSelection(0)
        sizer.Add(self.folders, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.add_folder_btn = wx.Button(self, label="A&dd Folder...")
        self.remove_folder_btn = wx.Button(self, label="&Remove")
        row.Add(self.add_folder_btn, 0, wx.RIGHT, 6)
        row.Add(self.remove_folder_btn, 0)
        sizer.Add(row, 0, wx.ALL, 10)

        sizer.Add(wx.StaticText(self, label="A&bout these options:"), 0, wx.LEFT, 10)
        note = (CODEX_CHAT_OPTIONS_NOTE + (" " + CODEX_CHAT_OPTIONS_LATER_NOTE if existing else "")
                if provider in ('codex', 'codex-api') else
                CHAT_OPTIONS_NOTE + (" " + CHAT_OPTIONS_LATER_NOTE if existing else ""))
        self.note = _read_only_text(self, note, "About these options", min_height=90)
        sizer.Add(self.note, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        buttons = wx.StdDialogButtonSizer()
        ok = wx.Button(self, wx.ID_OK)
        ok.SetDefault()
        ok.Bind(wx.EVT_BUTTON, lambda e: self.on_ok())
        buttons.AddButton(ok)
        buttons.AddButton(wx.Button(self, wx.ID_CANCEL))
        buttons.Realize()
        sizer.Add(buttons, 0, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self._fill_choices()
        self._update_remove()
        self.add_folder_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_add_folder())
        self.remove_folder_btn.Bind(wx.EVT_BUTTON, lambda e: self.remove_folder())
        self.folders.Bind(wx.EVT_KEY_DOWN, self._on_folders_key)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        if load_choices is not None and provider == "claude":
            if folder and os.path.isdir(folder):
                wx.CallAfter(load_choices, folder, self._choices_loaded)
            elif choices is None:
                wx.CallAfter(self._feedback, "Choose an existing folder first to see its "
                                             "agents and output styles.")
        wx.CallAfter(lambda: self and (self.instructions if provider in ('codex', 'codex-api') else self.agent).SetFocus())

    # -- the agent and style choices

    def _fill_choices(self):
        """The Agent and Output Style choices from what's known, keeping
        what's chosen (the chat's own, even if the folder no longer has it)."""
        from ..chat_options import AGENT_NONE_LABEL, STYLE_DEFAULT_LABEL, style_label
        agent = self._agent_values[self.agent.GetSelection()] \
            if self.agent.GetCount() and self.agent.GetSelection() >= 0 else self._options.agent
        style = self._style_values[self.style.GetSelection()] \
            if self.style.GetCount() and self.style.GetSelection() >= 0 \
            else self._options.output_style
        choices = self._choices
        agents = list(choices.agents) if choices is not None else []
        self._agent_values = [""] + [a.name for a in agents]
        labels = [AGENT_NONE_LABEL] + [a.label() for a in agents]
        if agent and agent not in self._agent_values:
            self._agent_values.append(agent)
            labels.append(f"{agent} (not found in this folder)" if choices is not None
                          else agent)
        self.agent.Set(labels)
        self.agent.SetSelection(self._agent_values.index(agent))
        styles = list(choices.styles) if choices is not None else []
        mine = STYLE_DEFAULT_LABEL
        if choices is not None and choices.current_style:
            mine += f" ({style_label(choices.current_style)})"
        self._style_values = [""] + styles
        labels = [mine] + [style_label(s) for s in styles]
        if style and style not in self._style_values:
            self._style_values.append(style)
            labels.append(f"{style} (not found in this folder)" if choices is not None
                          else style)
        self.style.Set(labels)
        self.style.SetSelection(self._style_values.index(style))
        self._show_agent_about()

    def _show_agent_about(self):
        """The Agent Description box, for the agent chosen."""
        from ..chat_options import AGENT_LOADING_ABOUT, AGENT_NONE_ABOUT, AGENT_UNKNOWN_ABOUT
        name = self._agent_values[max(0, self.agent.GetSelection())]
        agents = self._choices.agents if self._choices is not None else ()
        agent = next((a for a in agents if a.name == name), None)
        if not name:
            text = AGENT_NONE_ABOUT
        elif agent is not None:
            text = agent.about()
        elif self._choices is None:
            text = AGENT_LOADING_ABOUT
        else:
            text = AGENT_UNKNOWN_ABOUT
        self.agent_about.ChangeValue(text)
        self.agent_about.SetInsertionPoint(0)

    def _choices_loaded(self, choices):
        if not self or self.IsBeingDeleted():
            return
        known = self._choices
        if choices is None:
            if known is None:
                self._feedback("Couldn't get this folder's agents and output styles from "
                               "Claude Code.")
            return
        if choices == known:
            return  # the refresh found nothing new: nothing to say or redraw
        self._choices = choices
        self._fill_choices()
        if self.IsShown():
            self._feedback("This folder's agents and output styles are ready." if known is None
                           else "This folder's agents and output styles were updated.")

    # -- more folders

    def _on_folders_key(self, event):
        if event.GetKeyCode() in (wx.WXK_DELETE, wx.WXK_NUMPAD_DELETE) \
                and not event.HasAnyModifiers():
            self.remove_folder()
            return
        event.Skip()

    def _update_remove(self):
        self.remove_folder_btn.Enable(bool(self._folders))

    def _show_folders(self, index: int):
        """The list, as ``self._folders`` has it, on row ``index``."""
        self.folders.Set(self._folders or [NO_MORE_FOLDERS])
        self.folders.SetSelection(max(0, min(index, len(self._folders) - 1)))
        self._update_remove()

    def add_folder(self, folder: str) -> bool:
        """Add ``folder`` to More Folders; False (and said why) if it can't be."""
        from ..chat_options import folder_problem
        folder = os.path.abspath(folder) if folder else folder
        problem = folder_problem(folder)
        if problem:
            self._feedback(problem)
            return False
        same = workplaces.folder_key
        if self._folder and same(folder) == same(self._folder):
            self._feedback("That's the chat's own folder; the AI works there already.")
            return False
        if any(same(folder) == same(f) for f in self._folders):
            self._feedback(f"{folder} is in the list already.")
            return False
        self._folders.append(folder)
        self._show_folders(len(self._folders) - 1)
        self._feedback(f"Added {folder}.")
        return True

    def on_add_folder(self):
        with wx.DirDialog(self, "Choose an additional folder for this chat",
                          defaultPath=self._folder if os.path.isdir(self._folder) else "",
                          style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                self.add_folder(dlg.GetPath())
        (self.folders if self._folders else self.add_folder_btn).SetFocus()

    def remove_folder(self):
        index = self.folders.GetSelection()
        if not self._folders or index == wx.NOT_FOUND:
            self._feedback("No folder selected." if self._folders else "No more folders.")
            return
        folder = self._folders.pop(index)
        count = len(self._folders)
        if not count:
            self.add_folder_btn.SetFocus()  # Remove is about to be disabled
        self._show_folders(index)
        self._feedback(f"Removed {folder}." + ("" if count else " None left."))

    # -- OK

    def _on_key(self, event):
        if (event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)
                and event.ControlDown() and not event.AltDown()):
            self.on_ok()
            return
        if press_focused_button_on_a_mac(event):
            return
        event.Skip()

    def on_ok(self):
        """OK and Ctrl+Enter: closes, unless the choices can't be kept, when it
        stays open on the control at fault and says why. Focus first, so that
        reading the control doesn't cut off the reason."""
        from ..chat_options import agent_problem, instructions_problem
        name = self._agent_values[max(0, self.agent.GetSelection())]
        agents = self._choices.agents if self._choices is not None else ()
        agent = next((a for a in agents if a.name == name), None)
        for problem, control in ((agent_problem(agent, self._chat_model, self._billing),
                                  self.agent),
                                 (instructions_problem(self.instructions.GetValue()),
                                  self.instructions)):
            if problem:
                control.SetFocus()
                self._feedback(problem)
                return
        # A Codex chat's options change only between turns: OK during one
        # lost what you'd typed (#596), so it stays open and says so.
        busy = self._busy() if self._busy is not None else ""
        if busy:
            self._feedback(busy)
            return
        _end_modal(self, wx.ID_OK)

    def options(self):
        """The ``chat_options.ChatOptions`` chosen (without ``fresh``)."""
        from ..chat_options import ChatOptions, clean_instructions
        agent = self._agent_values[max(0, self.agent.GetSelection())]
        style = self._style_values[max(0, self.style.GetSelection())]
        return ChatOptions(agent, clean_instructions(self.instructions.GetValue()), style)

    def chosen_folders(self):
        return list(self._folders)


#: How often, in seconds, an answer being written is shown as it grows.
STREAM_EVERY = 0.75

#: The questions list's one row before anything is asked.
ASIDE_NONE_YET = "No questions yet."


class AskAsideDialog(wx.Dialog):
    """Chat, Ask Aside (Ctrl+Shift+Y, #468): a question about a chat,
    answered without joining it.

    ``ask(question, on_event)`` starts one question and returns something
    with ``cancel()``, or a string saying why it couldn't; ``on_event(event)``
    (an ``aside.AsideEvent``) is then called on the UI thread. ``say(text)``
    speaks an answer (the answer to a key press), ``copy(text)`` copies.
    ``history`` is the chat's list of ``aside.AsideItem``, kept by the window
    while the app is open, so closing and coming back finds them; the dialog
    adds to it and clears it in place. ``cost_words(event)``: what an aside
    on API credits cost, as said, or "" (#663); given to ``say`` as
    ``cost=`` when there is one, and said with "Stopped asking"."""

    def __init__(self, parent, chat_title: str, ask, say=None, copy=None, feedback=None, provider='Claude', history=None,
                 cost_words=None):
        super().__init__(parent, title=f"Ask Aside about {chat_title}",
                         size=dialog_size(parent, 680, 600),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._ask = ask
        self.provider = provider
        self._cost_words = cost_words or (lambda event: "")
        self._say = say or (lambda text, failed=False, **_cost: None)
        self._copy = copy or (lambda text: True)
        self._feedback = feedback or (lambda text: None)
        self.items = [] if history is None else history
        self._runner = None
        self._asking = None  # the AsideItem being answered
        self._closed = False
        self._streamed_at = 0.0
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="Your &question:"), 0, wx.LEFT | wx.TOP, 10)
        # Enter starts a new line, as in the reply box; Ctrl+Enter asks.
        self.question = TypingBox(self)
        set_accessible_name(self.question, "Your question")
        self.question.SetMinSize(dip(self, -1, 70))
        sizer.Add(self.question, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.ask_btn = wx.Button(self, label="&Ask")
        row.Add(self.ask_btn, 0)
        sizer.Add(row, 0, wx.ALL, 10)

        sizer.Add(wx.StaticText(self, label="Questions and a&nswers:"), 0, wx.LEFT, 10)
        # A row saying so while nothing's been asked: a screen reader read
        # the empty list as "unknown" (#468).
        self.history = wx.ListBox(self, choices=[ASIDE_NONE_YET], style=wx.LB_SINGLE)
        self.history.SetSelection(0)
        # The name is the label; the hint is its description (bld13's
        # acceptance test). The name needs an accessible of its own: SetName
        # doesn't reach JAWS and NVDA for a list box.
        set_accessible_name(self.history, "Questions and answers")
        set_list_description(self.history, "Enter reads one")
        set_list_items_accessible(self.history, lambda: "Questions and answers",
                                  lambda index: None)
        self.history.SetMinSize(dip(self, -1, 90))
        sizer.Add(self.history, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        sizer.Add(wx.StaticText(self, label="Ans&wer:"), 0, wx.LEFT | wx.TOP, 10)
        from ..aside import aside_intro
        self.answer = _read_only_text(self, aside_intro(provider), "Answer", min_height=150)
        sizer.Add(self.answer, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.copy_btn = wx.Button(self, label="&Copy Answer")
        buttons.Add(self.copy_btn, 0, wx.RIGHT, 6)
        self.clear_btn = wx.Button(self, label="Clea&r List")
        buttons.Add(self.clear_btn, 0, wx.RIGHT, 6)
        close = wx.Button(self, wx.ID_CANCEL, "Close")
        buttons.Add(close, 0)
        sizer.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 10)
        self.SetSizer(sizer)
        # Escape is handled in the char hook: while asking, it stops first.
        self.SetEscapeId(wx.ID_NONE)
        self.ask_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_ask())
        self.copy_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_copy())
        self.clear_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_clear())
        close.Bind(wx.EVT_BUTTON, lambda e: self.on_close(stop_first=False))
        self.Bind(wx.EVT_CLOSE, lambda e: self.on_close(stop_first=False))
        self.history.Bind(wx.EVT_LISTBOX, lambda e: self._show_selected())
        self.history.Bind(wx.EVT_KEY_DOWN, self._on_history_key)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        kept = len(self.items)
        if kept:
            # Coming back to this chat's questions, on the newest.
            self.history.Set([item.row() for item in self.items])
            self.history.SetSelection(kept - 1)
            self._show_selected()
        self._update_clear()

        def arrive():
            if self:
                self.question.SetFocus()
                if kept:
                    self._feedback(f"{kept} earlier question{'s' if kept != 1 else ''} in the "
                                   "list.")
        wx.CallAfter(arrive)

    @property
    def asking(self) -> bool:
        return self._asking is not None

    def _update_clear(self):
        self.clear_btn.Enable(bool(self.items) and not self.asking)

    def on_clear(self):
        """Clear List: this chat's questions go, here and for later ones."""
        from ..aside import aside_intro
        if self.asking or not self.items:
            return
        count = len(self.items)
        self.items.clear()
        self.history.Set([ASIDE_NONE_YET])
        self.history.SetSelection(0)
        self.answer.ChangeValue(aside_intro(self.provider))
        self.question.SetFocus()  # before the button it's on turns off
        self._update_clear()
        self._feedback(f"Cleared {count} question{'s' if count != 1 else ''}.")

    def settle(self):
        """As the dialog goes: stop what's being answered, and mark it so. Its
        answer can't reach a closed dialog, so its row would say "asking…" for
        good when the list came back."""
        self.stop()
        for item in self.items:
            if item.asking:
                item.asking, item.failed, item.answer = False, True, "Stopped."

    def _on_key(self, event):
        code = event.GetKeyCode()
        if code in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and event.ControlDown() \
                and not event.AltDown():
            if self.asking:
                # Not Stop: a next question typed while the answer comes
                # would otherwise cancel it, and be lost.
                self._feedback(f"{self.provider} is still answering. Escape stops it.")
                return
            self.on_ask()
            return
        if code == wx.WXK_ESCAPE and not event.HasAnyModifiers():
            self.on_close()
            return
        if plain_enter(event) and wx.Window.FindFocus() is self.history:
            # Here, not only in the list's own key handler: Windows gives a
            # list box's Enter to the dialog first (#468).
            self._read_history_item()
            return
        if press_focused_button_on_a_mac(event):
            return
        event.Skip()

    def _on_history_key(self, event):
        if plain_enter(event):
            self._read_history_item()
            return
        event.Skip()

    def _read_history_item(self):
        """Enter on a question: its answer, in the Answer box."""
        if self._selected() is not None:
            self._show_selected()
            self._focus_answer()

    def _selected(self):
        index = self.history.GetSelection()
        return self.items[index] if 0 <= index < len(self.items) else None

    def _show_selected(self):
        item = self._selected()
        if item is not None:
            self.answer.ChangeValue(item.full())
            self.answer.SetInsertionPoint(0)

    def _focus_answer(self):
        """To the Answer box, on its answer's first line (after the question)."""
        from ..aside import answer_start
        self.answer.SetFocus()
        item = self._selected()
        position = 0 if item is None else answer_start(
            self.answer.GetValue(), item.shown_answer(), self.answer.GetLastPosition())
        self.answer.SetInsertionPoint(position)
        self.answer.ShowPosition(position)

    def _refresh_row(self, item, streaming: bool = False):
        index = self.items.index(item)
        focus = wx.Window.FindFocus()
        if not streaming:  # the row says "asking…" until the answer is whole
            set_row_text(self.history, index, item.row())
        if self.history.GetSelection() == index and not (streaming and focus is self.answer):
            self.answer.ChangeValue(item.full())

    def on_ask(self):
        """Ask (Ctrl+Enter), or Stop while a question is being answered."""
        from ..aside import AsideItem, question_problem, with_earlier
        if self.asking:
            self.stop()
            return
        question = self.question.GetValue().strip()
        if not question:
            self._feedback("Type a question first.")
            self.question.SetFocus()
            return
        problem = question_problem(question, self.provider)
        if problem:
            self.question.SetFocus()
            self._feedback(problem)
            return
        item = AsideItem(question, provider=self.provider)
        started = self._ask(with_earlier(question, self.items),
                            lambda event: self._event(item, event))
        if isinstance(started, str) or started is None:
            self._feedback(started or f"Couldn't ask {self.provider}.")
            return
        self._runner, self._asking = started, item
        if not self.items:
            self.history.Clear()  # the "none yet" row
        self.items.append(item)
        self.history.Append(item.row())
        self.history.SetSelection(len(self.items) - 1)
        self._show_selected()
        self.question.ChangeValue("")
        self.ask_btn.SetLabel("&Stop")
        set_accessible_name(self.ask_btn, "Stop")
        if wx.Window.FindFocus() is self.clear_btn:
            self.question.SetFocus()  # Ctrl+Enter works from anywhere: it's about to turn off
        self._update_clear()
        self._feedback(f"Asking {self.provider}.")

    def _event(self, item, event):
        """An ``aside.AsideEvent`` for ``item``, on the UI thread."""
        if not self or self.IsBeingDeleted():
            return
        if event.kind == "sent":
            return  # the window says "Sent on API credits" (#663)
        if event.kind == "text":
            if item.asking:
                item.answer = event.text
                # Not on every word: rewriting the row and the box moves a
                # screen reader's place in them. Never the one with focus;
                # the whole answer replaces it when it comes.
                now = time.monotonic()
                if now - self._streamed_at >= STREAM_EVERY:
                    self._streamed_at = now
                    self._refresh_row(item, streaming=True)
            return
        item.asking = False
        item.failed = event.kind != "done"
        item.answer = event.text
        if item is self._asking:
            self._asking, self._runner = None, None
            self.ask_btn.SetLabel("&Ask")
            set_accessible_name(self.ask_btn, "Ask")
            self._update_clear()
        index = self.items.index(item)
        self.history.SetSelection(index)
        self._refresh_row(item)
        self._show_selected()
        if self._closed:
            return  # closed while it was being answered: nothing to say
        cost = self._cost_words(event)
        if item.failed and item.answer == "Stopped.":
            from ..billing import cost_sentence
            self._feedback(f"Stopped asking. {cost_sentence(cost)}" if cost
                           else "Stopped asking.")
            return
        # The answer to a key press: said, and in the Answer box to read by
        # line, where focus goes, unless you've started the next question.
        if not self.question.GetValue().strip():
            self._focus_answer()
        if cost:
            self._say(item.answer, failed=item.failed, cost=cost)
        else:
            self._say(item.answer, failed=item.failed)

    def stop(self):
        """Stop the question being answered, if one is."""
        runner = self._runner
        if runner is not None:
            runner.cancel()

    def on_copy(self):
        item = self._selected()
        if item is None or item.asking or item.failed or not item.answer:
            self._feedback("No answer to copy yet.")
            return
        if self._copy(item.answer):
            self._feedback("Copied the answer.")
        else:
            self._feedback("Couldn't open the clipboard.")

    def on_close(self, stop_first: bool = True):
        """Escape: while asking, stop asking and stay; otherwise close. Close
        and closing the window (Alt+F4) stop it and close (``stop_first``
        False)."""
        if self.asking:
            self.stop()
            if stop_first:
                return
        self._closed = True
        _end_modal(self, wx.ID_CANCEL)
