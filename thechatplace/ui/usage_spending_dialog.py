"""Tools, Usage and Spending (Ctrl+Shift+4; Cmd+Option+4 on a Mac).

Every usage and spending figure for every provider, one row each, grouped
under a heading row per provider, whichever chat is loaded. The rows come
from ``providers.usage_figures``: this window never knows a provider by name,
so a new provider's figures and buttons appear here once it registers a
source.

Modal, as Usage and Context and API Keys are: it's opened to read and
closed, and nothing in the main window needs to change while it's open. The
figures are read on a worker thread and come back through ``wx.CallAfter``;
until then the list's one row says they're being read.
"""
from __future__ import annotations

import datetime
import threading
from typing import Callable, Optional

import wx

from ..providers import usage_figures
from .a11y import set_accessible_name, set_rows, tie_label, unheard, widest_row
from .dialogs import _end_modal
from .sizes import dialog_size

READING = "Reading usage and spending."
TITLE = "Usage and Spending"
#: How long the window waits for the first read before opening with READING.
FIRST_READ_WAIT = 0.5


def _ask_yes_no(parent, text: str, title: str) -> bool:
    with wx.MessageDialog(parent, text, title, wx.YES_NO | wx.NO_DEFAULT
                          | wx.ICON_QUESTION) as dialog:
        return dialog.ShowModal() == wx.ID_YES


def _tell(parent, text: str, title: str) -> None:
    with wx.MessageDialog(parent, text, title, wx.OK | wx.ICON_INFORMATION) as dialog:
        dialog.ShowModal()


class UsageSpendingDialog(wx.Dialog):
    """``copy(text, one_line)`` copies; ``say(text)`` speaks and shows a
    message (the window's feedback). The rest are for tests: ``gather``,
    ``run_action``, ``actions``, ``balance_sources``, ``confirm(text, title)``
    and ``edit_balance(sources, keep)``, which calls ``keep(source_id, Balance
    or None)`` before it closes, or doesn't for Cancel."""

    def __init__(self, parent, copy: Callable[[str, bool], None], say: Callable[[str], None],
                 gather: Optional[Callable] = None, run_action: Optional[Callable] = None,
                 actions: Optional[list] = None, balance_sources: Optional[list] = None,
                 confirm: Optional[Callable[[str, str], bool]] = None,
                 edit_balance: Optional[Callable] = None,
                 plan_checks: Optional[dict] = None):
        super().__init__(parent, title=TITLE, size=dialog_size(parent, 760, 420),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self._copy, self._say = copy, say
        self._gather = gather or (lambda: usage_figures.gather())
        self._run_action = run_action or usage_figures.run_action
        self._confirm = confirm or (lambda text, title: _ask_yes_no(self, text, title))
        self._edit_balance = edit_balance or self._balance_dialog
        self._balance_sources = (balance_sources if balance_sources is not None
                                 else usage_figures.balance_sources())
        self._actions = list(actions if actions is not None else usage_figures.all_actions())
        self._plan_checks = plan_checks or {}
        self._actions.extend(action for action, _check in self._plan_checks.values())
        self._lines = [READING]
        self._groups = []
        #: Which read is the latest, so an older one finishing late is dropped.
        self._request = 0
        #: The latest read finished (request, groups), and which one is shown.
        self._read: Optional[tuple] = None
        self._shown = 0
        #: Being read again under Set Starting Balance, which has the focus.
        self._behind = False
        #: The row to go back to when READING is replaced; None for the one
        #: selected.
        self._row_before: Optional[int] = None

        sizer = wx.BoxSizer(wx.VERTICAL)
        label = wx.StaticText(self, label="&Usage and spending:")
        sizer.Add(label, 0, wx.LEFT | wx.TOP, 8)
        # A horizontal scroll bar only for a row wider than the screen can
        # give: _fit_rows widens the window to fit every row before that.
        self.list = wx.ListBox(self, style=wx.LB_SINGLE | wx.LB_HSCROLL, choices=self._lines)
        #: Every row is meant to be seen whole (tools/ui_probe.py checks it).
        self.list.rows_must_fit = True
        set_accessible_name(self.list, "Usage and spending")
        tie_label(label, self.list)
        sizer.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.action_buttons = {}
        for action in self._actions:
            button = wx.Button(self, label=action.label)
            button.Bind(wx.EVT_BUTTON, lambda e, a=action: self.on_action(a))
            row.Add(button, 0, wx.RIGHT, 6)
            self.action_buttons[action.id] = button
        self.balance_btn = wx.Button(self, label="Set Starting &Balance...")
        self.balance_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_balance())
        self.balance_btn.Enable(bool(self._balance_sources))
        row.Add(self.balance_btn, 0, wx.RIGHT, 6)
        self.refresh_btn = wx.Button(self, label="&Refresh")
        self.refresh_btn.Bind(wx.EVT_BUTTON, lambda e: self.refresh())
        row.Add(self.refresh_btn, 0, wx.RIGHT, 6)
        close = wx.Button(self, wx.ID_CANCEL, "C&lose")
        close.SetDefault()
        row.Add(close, 0)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        self.list.SetSelection(0)
        wx.CallAfter(self._focus_list)
        # The figures are local files, so they're nearly always read at once:
        # waiting a moment for them before the window shows means the list
        # opens on them. Shown with the reading row and then replaced, the
        # first row was said twice (NVDA reads the focus on the reading row
        # late, as the new text, and then the new selection; tools/nvda_speech.py).
        self.refresh().join(FIRST_READ_WAIT)
        self._apply_if_read()
        # A check started in an earlier window still announces its result,
        # but its callback cannot refresh this window.
        for action in self._actions:
            if usage_figures.action_running(action.id):
                wx.CallLater(250, self._watch_prior_check, action.id)

    def _watch_prior_check(self, action_id):
        if not self or self.IsBeingDeleted():
            return
        if usage_figures.action_running(action_id):
            wx.CallLater(250, self._watch_prior_check, action_id)
        else:
            self.refresh()

    def _focus_list(self):
        if self:
            self.list.SetFocus()

    # -- reading ------------------------------------------------------------------

    def refresh(self):
        """Read every figure again, on a worker thread."""
        self._request += 1
        request = self._request
        gather = self._gather

        def work():
            try:
                groups = gather()
            except Exception:  # noqa: BLE001 - said in the list, never a crash
                groups = None
            self._read = (request, groups)
            wx.CallAfter(self._loaded, request, groups)
        thread = threading.Thread(target=work, daemon=True, name="usage-and-spending")
        thread.start()
        return thread

    def _apply_if_read(self):
        read = self._read
        if read is not None:
            self._loaded(*read)

    def _loaded(self, request, groups):
        # The dialog may be gone (wx's wrapper is then false), a later read
        # under way, or this one shown already (before the window opened).
        if (not self or self.IsBeingDeleted() or request != self._request
                or request == self._shown):
            return
        self._shown = request
        self._groups = groups or []
        self._show(failed=groups is None)

    def _show(self, failed: bool = False):
        if failed:
            lines = ["The Chat Place couldn't read its usage and spending figures."]
        else:
            lines = []
            for group in self._groups:
                lines.append(group.name)
                busy = [a for a in group.actions if usage_figures.action_running(a.id)]
                check = self._plan_checks.get(group.source_id)
                if busy or (check and usage_figures.action_running(check[0].id)):
                    lines.append(f"{group.name}: checking now.")
                    continue
                lines += usage_figures.rows([group])[1:]
            if not lines:
                lines = ["No usage or spending figures yet."]
        self._write(lines)
        self._fit_rows()

    def _write(self, lines):
        self._lines = lines
        row = self.list.GetSelection() if self._row_before is None else self._row_before
        self._row_before = None
        row = min(max(row, 0), len(lines) - 1)
        if self._behind:
            # Nothing is said of it now: it's read when the focus comes back.
            with unheard(self.list):
                set_rows(self.list, lines, row)
        else:
            set_rows(self.list, lines, row)

    def _fit_rows(self):
        """The window made wide enough for its longest row, up to the
        screen's width: the starting balance row, at 852 pixels, was cut off
        in a 728-pixel list. Never made narrower, so it doesn't jump about
        on each refresh."""
        self.Layout()
        need = widest_row(self.list)
        have = self.list.GetClientSize().width
        if need <= have:
            return
        # A vertical scroll bar may come with more rows; room for it too.
        need += wx.SystemSettings.GetMetric(wx.SYS_VSCROLL_X, self.list)
        index = wx.Display.GetFromWindow(self)
        area = (wx.Display(index).GetClientArea() if index != wx.NOT_FOUND
                else wx.GetClientDisplayRect())
        size = self.GetSize()
        width = min(size.width + need - have, area.width)
        if width <= size.width:
            return
        self.SetSize(width, size.height)
        self.Layout()
        if self.IsShown():
            # Kept on the screen it's on.
            x = min(max(self.GetPosition().x, area.x), area.x + area.width - width)
            self.Move(x, self.GetPosition().y)
        else:
            self.CentreOnParent()

    @property
    def lines(self):
        return list(self._lines)

    # -- actions ------------------------------------------------------------------

    def on_action(self, action) -> bool:
        """Run a source's action (Check Claude now). True if it started."""
        title = action.label.replace("&", "")
        if usage_figures.action_running(action.id):
            self._say(f"Still running {title}.")
            return False
        if action.uses_plan_limit and not self._confirm(
                f"{action.warning}\n\nDo you want to continue?", title):
            return False
        # Running is kept for the whole app, not this window: closed and
        # opened again, it still says so rather than running a second one.
        if not usage_figures.start_action(action.id):
            self._say(f"Still running {title}.")
            return False
        self._show()
        run, say = self._run_action, self._say
        check = next((fn for item, fn in self._plan_checks.values() if item == action), None)
        if check:
            self._say(f"Running {title}.")

        def done(said):
            # Said through the window's feedback, which outlives this dialog:
            # a check that ends after the dialog closed is still announced.
            usage_figures.finish_action(action.id)
            say(said)
            if self and not self.IsBeingDeleted():
                self.refresh()

        def work():
            try:
                said = check() if check else run(action.id)
            except Exception:  # noqa: BLE001 - said, never a crash
                said = f"{title} didn't work."
            wx.CallAfter(done, said)
        threading.Thread(target=work, daemon=True, name="usage-action").start()
        return True

    # -- starting balances ------------------------------------------------------------

    def on_balance(self) -> bool:
        if not self._balance_sources:
            return False
        kept = []
        self._edit_balance(self._balance_sources,
                           lambda source_id, balance: kept.append(
                               self._keep_balance(source_id, balance)))
        if not kept:
            return False
        saved, said = kept[-1]
        self._say(said)
        return saved

    def _keep_balance(self, source_id, balance):
        """(whether it was saved, what to say). Called while Set Starting
        Balance is still open over this window, so that the list has the new
        figures before the focus comes back to it. Read after that, the row
        focus came back to was the old one, and JAWS read it: the balance just
        removed, or "No usage or spending figures yet." with one just saved."""
        try:
            usage_figures.set_starting_balance(source_id, balance)
        except OSError as exc:
            return False, f"The Chat Place couldn't save the starting balance: {exc}"
        self._refresh_behind()
        return True, "Starting balance saved." if balance else "Starting balance removed."

    def _refresh_behind(self):
        """Read every figure again while another dialog has the focus, and
        show them before this returns. If they take too long, the list says
        it's reading rather than keeping rows that may be wrong."""
        self._behind = True
        try:
            self.refresh().join(FIRST_READ_WAIT)
            self._apply_if_read()
            if self._shown != self._request:
                row = self.list.GetSelection()
                self._write([READING])
                self._row_before = row
        finally:
            self._behind = False

    def _balance_dialog(self, sources, keep):
        dialog = StartingBalanceDialog(self, sources, keep=keep)
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()

    # -- copying ---------------------------------------------------------------------

    def _on_char_hook(self, event):
        if event.GetKeyCode() in (ord("C"), ord("c")) and event.ControlDown() \
                and not event.AltDown() and wx.Window.FindFocus() is self.list:
            if event.ShiftDown():
                self.copy_all()
            else:
                self.copy_selected()
            return
        event.Skip()

    def copy_selected(self):
        index = self.list.GetSelection()
        if 0 <= index < len(self._lines):
            self._copy(self._lines[index], True)

    def copy_all(self):
        self._copy("\n".join(self._lines), False)


class StartingBalanceDialog(wx.Dialog):
    """Set Starting Balance: promotional or bought API credit, as an amount
    and the date it started, for one of the providers whose spending The Chat
    Place records. Usage and Spending then says about how much is left.
    ``result`` is (source id, Balance), or (source id, None) for Remove;
    ``keep`` is called with it just before the dialog closes."""

    def __init__(self, parent, sources, tell: Optional[Callable[[str], None]] = None,
                 today: Optional[datetime.date] = None,
                 keep: Optional[Callable] = None):
        super().__init__(parent, title="Set Starting Balance",
                         style=wx.DEFAULT_DIALOG_STYLE)
        self._sources = list(sources)
        self._tell = tell or (lambda text: _tell(self, text, "Set Starting Balance"))
        self._today = today
        self._keep = keep
        self.result = None
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label="&Provider:"), 0, wx.LEFT | wx.TOP | wx.RIGHT, 8)
        self.provider = wx.Choice(self, choices=[s.name for s in self._sources])
        set_accessible_name(self.provider, "Provider")
        sizer.Add(self.provider, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        sizer.Add(wx.StaticText(self, label="&Amount in dollars:"), 0,
                  wx.LEFT | wx.TOP | wx.RIGHT, 8)
        self.amount = wx.TextCtrl(self)
        set_accessible_name(self.amount, "Amount in dollars")
        sizer.Add(self.amount, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        sizer.Add(wx.StaticText(self, label="Start &date (year-month-day):"), 0,
                  wx.LEFT | wx.TOP | wx.RIGHT, 8)
        self.start = wx.TextCtrl(self)
        set_accessible_name(self.start, "Start date (year-month-day)")
        sizer.Add(self.start, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        sizer.Add(wx.StaticText(self, label=(
            "Spending The Chat Place records from the start date on is taken from the "
            "balance.\nSpending outside The Chat Place isn't counted.")), 0, wx.ALL, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        save = wx.Button(self, wx.ID_OK, "&Save")
        save.SetDefault()
        self.remove_btn = wx.Button(self, label="&Remove Balance")
        cancel = wx.Button(self, wx.ID_CANCEL, "Cancel")
        for button in (save, self.remove_btn, cancel):
            row.Add(button, 0, wx.LEFT, 6)
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizerAndFit(sizer)
        self.SetEscapeId(wx.ID_CANCEL)
        save.Bind(wx.EVT_BUTTON, lambda e: self.on_save())
        self.remove_btn.Bind(wx.EVT_BUTTON, lambda e: self.on_remove())
        self.provider.Bind(wx.EVT_CHOICE, lambda e: self._fill())
        if self._sources:
            self.provider.SetSelection(0)
        self._fill()
        wx.CallAfter(self._focus_first)

    def _focus_first(self):
        if self:
            self.provider.SetFocus()

    def _focus_field(self, field):
        if not self or self.IsBeingDeleted():
            return
        target = self.start if field == usage_figures.START_FIELD else self.amount
        if wx.Window.FindFocus() is not target:
            target.SetFocus()

    def _source(self):
        index = self.provider.GetSelection()
        return self._sources[index] if 0 <= index < len(self._sources) else None

    def _fill(self):
        """The chosen provider's saved balance, or today and no amount."""
        source = self._source()
        balance = usage_figures.starting_balance(source.id) if source else None
        self.amount.SetValue(f"{balance.amount:.2f}" if balance else "")
        # Nothing to remove for a provider without one (changed only from
        # the Provider list, so focus is never on it then).
        self.remove_btn.Enable(balance is not None)
        day = balance.start if balance else (self._today or datetime.date.today())
        self.start.SetValue(day.isoformat())

    def on_save(self) -> bool:
        source = self._source()
        if source is None:
            return False
        balance, why, field = usage_figures.check_balance(
            self.amount.GetValue(), self.start.GetValue(), self._today)
        if balance is None:
            self._tell(why)
            # Once the message has closed and Windows has put the focus back
            # where it was (a posted activation, so after ShowModal returns):
            # then one move, and none if it's back on that field already. Moved
            # straight away, it was sometimes moved back, and read twice.
            wx.CallAfter(self._focus_field, field)
            return False
        self._finish(source.id, balance)
        return True

    def on_remove(self) -> bool:
        source = self._source()
        if source is None:
            return False
        self._finish(source.id, None)
        return True

    def _finish(self, source_id, balance):
        self.result = (source_id, balance)
        try:
            if self._keep is not None:
                self._keep(source_id, balance)
        finally:
            _end_modal(self, wx.ID_OK)
