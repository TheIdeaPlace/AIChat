"""The kept formatted page's own modal loop (#693), on a real dialog.

wx's ShowModal ended at once each time the kept page was shown again, so
run_kept runs a loop of its own. These drive it for real, with the web view
left out (CI's machines can't draw WebView2 pages).
"""
import contextlib
import faulthandler
import os
import sys
import threading
import time

import pytest
import wx

from tests.markers import msaa, windows_layout
from thechatplace.ui import dialogs

#: A page is kept, and runs a loop of its own, on Windows only
#: (dialogs._reuse_pages); how a loop that isn't the running one is told to
#: end differs on each system, and only Windows' is used.
kept_page_platform = pytest.mark.skipif(sys.platform != "win32",
                                        reason="a formatted page is kept on Windows only")


class _Kept(dialogs.FormattedMessageDialog):
    """A real FormattedMessageDialog's loop and endings, without a web view."""

    def __init__(self, parent):
        wx.Dialog.__init__(self, parent, title="Message")
        self._own_loop = None
        self._own_result = wx.ID_CANCEL
        self._parked = False
        self._focus_on_show = False
        self._watchdog = None
        self._page_file = None
        wx.Button(self, wx.ID_CANCEL, "&Close")
        self.Bind(wx.EVT_CLOSE, self._on_close_kept)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key_kept)
        self.Bind(wx.EVT_WINDOW_DESTROY, self._on_destroy_kept)


class _Key:
    def __init__(self, code):
        self.code, self.skipped = code, False

    def GetKeyCode(self):
        return self.code

    def Skip(self):
        self.skipped = True


def _frame():
    frame = wx.Frame(None, title="Main")
    wx.TextCtrl(frame)
    frame.Show()  # wx.WindowDisabler leaves hidden windows alone
    return frame


def _after(page, call, ms=50):
    """``call``, a little after the kept page's own loop has started running
    (run_kept): ending the page before that does nothing, and it would then
    stay open for ever (as a wx dialog ended before its modal session had
    begun did on a Mac, #912)."""
    def running():
        loop = getattr(page, "_own_loop", None) if page else None
        return loop is not None and loop.IsRunning()
    wx.CallLater(ms, _once(running, call))


def test_it_shows_again_and_again_and_returns_each_result(app):
    frame = _frame()
    page = _Kept(frame)
    try:
        for code in (wx.ID_CANCEL, dialogs.ID_PLAIN_TEXT, wx.ID_CANCEL):
            seen = {}

            def during(code=code, seen=seen):
                seen["shown"] = page.IsShown()
                seen["modal"] = page.IsModal()
                seen["main_enabled"] = frame.IsEnabled()
                page.EndModal(code)

            _after(page, during)
            assert page.run_kept() == code
            # Shown and modal while open, the main window disabled behind it.
            assert seen == {"shown": True, "modal": True, "main_enabled": False}
            assert not page.IsShown() and not page.IsModal() and frame.IsEnabled()
    finally:
        page.Destroy()
        frame.Destroy()


def test_escape_closes_it_and_other_keys_go_on(app):
    frame = _frame()
    page = _Kept(frame)
    try:
        other = _Key(ord("A"))

        def press():
            page._on_key_kept(other)
            page._on_key_kept(_Key(wx.WXK_ESCAPE))

        _after(page, press)
        assert page.run_kept() == wx.ID_CANCEL
        assert other.skipped
    finally:
        page.Destroy()
        frame.Destroy()


def test_alt_f4_hides_it_and_never_destroys_it(app):
    frame = _frame()
    page = _Kept(frame)
    try:
        _after(page, lambda: page.Close())
        assert page.run_kept() == wx.ID_CANCEL
        assert page and not page.IsBeingDeleted() and not page.IsShown()
    finally:
        page.Destroy()
        frame.Destroy()


def test_a_parked_page_is_never_shown(app):
    # Nothing loaded into it: it would be a blank window.
    frame = _frame()
    page = _Kept(frame)
    try:
        page._parked = True
        assert page.run_kept() == wx.ID_CANCEL
        assert not page.IsShown() and frame.IsEnabled()
    finally:
        page.Destroy()
        frame.Destroy()


def test_end_modal_without_a_loop_does_nothing(app):
    frame = _frame()
    page = _Kept(frame)
    try:
        page.EndModal(wx.ID_CANCEL)
        page.EndModal(wx.ID_CANCEL)
        assert not page.IsModal()
    finally:
        page.Destroy()
        frame.Destroy()


def test_the_loop_ends_if_the_page_is_destroyed_while_open(app):
    frame = _frame()
    page = _Kept(frame)
    _after(page, lambda: page.Destroy())
    assert page.run_kept() == wx.ID_CANCEL
    frame.Destroy()


def _under_another_dialog(frame, page, end_page):
    """Run the kept page with a wx dialog opened over it (from CallAfter, as
    a permission request's is), and call ``end_page`` while that dialog's
    loop is the one running. What happened, and run_kept's result (None if
    the page had to be ended by the safety net)."""
    over = wx.Dialog(frame, title="Over the page")
    seen = {}

    def end():
        seen["page_modal_under"] = page.IsModal()
        seen["over_modal"] = over.IsModal()
        try:
            end_page()
        except Exception as exc:  # noqa: BLE001 - wx's assertion, as the watchdog's timer gets it
            seen["raised"] = type(exc).__name__
        wx.CallLater(50, lambda: over.EndModal(wx.ID_OK))

    def open_over():
        wx.CallLater(50, _once(lambda: _session_begun(over), end))
        over.ShowModal()

    def net():
        # Still open long after the dialog over it closed: stuck.
        loop = page and getattr(page, "_own_loop", None)
        if loop is not None:
            seen["stuck"] = True
            loop.ScheduleExit()

    wx.CallAfter(open_over)
    wx.CallLater(3000, net)
    result = page.run_kept()
    over.Destroy()
    return seen, (None if seen.get("stuck") else result)


@kept_page_platform
def test_ended_under_another_dialog_it_closes_when_that_dialog_does(app):
    """#870's review: the watchdog giving a dead page up (_give_up, from a
    timer) while a dialog of ours was open over it called Exit() on a loop
    that wasn't the running one. wx refuses that, so the page stayed open,
    dead, with every other window disabled. It's told to end instead, and
    does as soon as the dialog over it closes."""
    frame = _frame()
    page = _Kept(frame)
    try:
        seen, result = _under_another_dialog(
            frame, page, lambda: page.EndModal(dialogs.ID_PLAIN_TEXT))
        assert seen == {"page_modal_under": True, "over_modal": True}, seen
        assert result == dialogs.ID_PLAIN_TEXT
        assert not page.IsShown() and not page.IsModal() and frame.IsEnabled()
    finally:
        page.Destroy()
        frame.Destroy()


@kept_page_platform
def test_destroyed_under_another_dialog_its_loop_still_ends(app):
    frame = _frame()
    page = _Kept(frame)
    try:
        seen, result = _under_another_dialog(frame, page, page.Destroy)
        assert seen == {"page_modal_under": True, "over_modal": True}, seen
        assert result == wx.ID_CANCEL
        assert frame.IsEnabled()
    finally:
        frame.Destroy()


class _Stages:
    """What a test of nested modal dialogs has done so far, with times, so a
    run that sticks says where: ``_or_fail_soon`` prints it."""

    def __init__(self, what):
        self.what = what
        self.started = time.monotonic()
        self.lines = []

    def __call__(self, text):
        self.lines.append(f"{time.monotonic() - self.started:8.3f}s {text}")

    def report(self) -> str:
        return f"{self.what}:\n  " + "\n  ".join(self.lines or ["nothing yet"])


@contextlib.contextmanager
def _or_fail_soon(capfd, stages, seconds=30):
    """A ShowModal that never returns ends the run in ``seconds``, saying
    which test and case it was, each stage it reached and every thread's
    stack, on the real stderr, rather than sitting until the job's time limit
    (how main went red, #894). A thread's timer, as the run's own hang
    reporter is (conftest, 300 seconds): a thread stuck in native code
    answers no signal."""
    with capfd.disabled():
        err = sys.stderr

        def give_up():
            try:
                err.write(f"\n\nStuck for {seconds} seconds: {stages.report()}\nEvery thread:\n")
                err.flush()
                faulthandler.dump_traceback(file=err, all_threads=True)
                err.flush()
            finally:
                os._exit(1)

        timer = threading.Timer(seconds, give_up)
        timer.daemon = True
        timer.start()
        try:
            yield
        finally:
            timer.cancel()


def _session_begun(dialog) -> bool:
    """Whether ``dialog``'s ShowModal has got as far as running it modally,
    so that EndModal will end it.

    On a Mac that is later than its event loop starting. With no main loop
    running, as in the tests, wx's modal loop first empties the event queue
    and only then begins the dialog's modal session, and a timer or CallAfter
    can run while it empties. EndModal then is lost: the dialog is hidden and
    no session is told to stop, the session begins all the same, and
    ShowModal never returns. A test that ended a dialog from a timer set
    before its ShowModal hung that way on a slow runner (#912). The app has
    a main loop running, so wx skips that step there."""
    if sys.platform != "darwin":
        return dialog.IsModal()
    import ctypes
    from thechatplace.ui import mac_a11y
    try:
        app = mac_a11y._send(mac_a11y._runtime().objc_getClass(b"NSApplication"),
                             "sharedApplication")
        modal = mac_a11y._send(app, "modalWindow")
        window = mac_a11y._send(ctypes.c_void_p(dialog.GetHandle()), "window")
        return bool(modal) and modal == window
    except Exception:  # noqa: BLE001 - then as the other systems say
        return dialog.IsModal()


def _once(ready, step, waited=None):
    """``step``, run once ``ready()`` is true, looked at every 10 ms: for a
    step that ends a dialog or opens one over it, which must wait until the
    dialog under it is really being run modally (``_session_begun``).
    ``waited()``: called the first time it had to wait."""
    state = {"waited": False}

    def look():
        if ready():
            step()
            return
        if not state["waited"] and waited is not None:
            waited()
        state["waited"] = True
        wx.CallLater(10, look)
    return look


def _dialog_under_another(frame, finish, when, capfd, after=None, what=""):
    """Show a wx dialog modally, open another over it, and call
    ``finish(first, loop)``, as work finishing in the background does:
    ``loop`` is the first dialog's own event loop (``running_loop`` taken in
    it before the second opened). ``when``: "open", while the second is
    open, or "closing", just after the second was ended, in the same
    handler, when it's hidden (and on a Mac no longer modal: Windows still
    calls it modal) but its ShowModal hasn't returned. ``after(first)``:
    called once the second's ShowModal has returned, with the first on top
    again. What happened, and the first's ShowModal's result.

    Each step waits until the dialog it acts on is really being run modally
    (``_session_begun``), and says where it has got to (``_Stages``)."""
    first = wx.Dialog(frame, title="First")
    over = wx.Dialog(frame, title="Over it")
    seen = {}
    stage = _Stages(f"{what or 'a dialog under another'} [{when}]")
    presleep = os.environ.get("TCP_MODAL_VARIANT") == "presleep"  # LAB

    def state():
        return (f"over: session begun={_session_begun(over)} shown={over.IsShown()} "
                f"modal={over.IsModal()}; first: session begun={_session_begun(first)} "
                f"shown={first.IsShown()} modal={first.IsModal()}; "
                f"first's loop running={dialogs.running_loop() == seen.get('loop')}")

    def finishing():
        stage(f"finish called ({state()})")
        seen["over_shown"] = over.IsShown()
        seen["loop_is_firsts"] = dialogs.running_loop() == seen["loop"]
        finish(first, seen["loop"])
        seen["first_modal_after_finish"] = first.IsModal()
        stage(f"finish returned ({state()})")

    def while_open():
        stage(f"while_open, over is modal ({state()})")
        if when == "open":
            finishing()
        wx.CallLater(1 if presleep else 50, closing)
        stage("closing scheduled")

    def closing():
        stage(f"closing: over.EndModal next ({state()})")
        over.EndModal(wx.ID_OK)
        stage(f"over.EndModal returned ({state()})")
        if when == "closing":
            finishing()

    def open_over():
        seen["loop"] = dialogs.running_loop()
        stage(f"open_over, first is modal ({state()})")
        wx.CallLater(1 if presleep else 50, _once(
            lambda: _session_begun(over), while_open,
            lambda: stage(f"while_open came before over's session had begun: waiting "
                          f"({state()})")))
        if presleep:  # LAB: the timer is due as over's loop starts
            time.sleep(0.3)
        stage("while_open scheduled; over.ShowModal next")
        over.ShowModal()
        stage(f"over.ShowModal returned ({state()})")
        seen["first_modal_as_over_returned"] = first.IsModal()
        seen["loop_back"] = dialogs.running_loop() == seen["loop"]
        if after is not None:
            after(first)
            stage(f"after(first) returned ({state()})")

    wx.CallAfter(_once(
        lambda: _session_begun(first), open_over,
        lambda: stage("open_over came before first's session had begun: waiting")))
    try:
        with _or_fail_soon(capfd, stage):
            stage("first.ShowModal next")
            result = first.ShowModal()
            stage(f"first.ShowModal returned {result}")
            seen["modal_as_it_returned"] = first.IsModal()
            if after is not None:
                # Long enough for a look again that was still to come.
                loop = wx.GUIEventLoop()
                wx.CallLater(150, loop.Exit)
                loop.Run()
    finally:
        over.Destroy()
        first.Destroy()
    return seen, result


@pytest.mark.parametrize("again", range(int(os.environ.get("TCP_MODAL_REPEAT", "1"))))  # LAB
@pytest.mark.parametrize("when", ["open", "closing"])
def test_a_dialog_finished_under_another_closes_when_that_one_has(app, monkeypatch, capfd,
                                                                 when, again):
    """New Session's worktree made while More Options is open over it, a
    clone or a sound download done under a dialog that arrived meanwhile:
    it waits, and closes with its result once its own event loop is the
    running one again (#870).

    "closing" is the moment that hung on a Mac about one time in four
    (#894): the dialog over it has just been ended, so it's hidden and no
    longer modal, but its ShowModal hasn't returned and its loop is still
    the running one. Going by what that dialog looked like, the one under
    it was ended then, which wx refuses, leaving it hidden with its loop
    running for ever. Here the finish is called in that very moment, every
    time, on every system."""
    monkeypatch.setattr(dialogs, "END_MODAL_AGAIN_MS", 20)
    frame = _frame()
    try:
        seen, result = _dialog_under_another(
            frame, lambda first, loop: dialogs._end_modal_on_top(first, wx.ID_OK, loop), when,
            capfd, what="a dialog finished under another")
        assert seen["loop"] is not None
        # As it finished another loop was running, so it wasn't ended: not
        # then, and not before the dialog over it had returned.
        assert seen["loop_is_firsts"] is False
        assert seen["over_shown"] is (when == "open")
        assert seen["first_modal_after_finish"] is True
        assert seen["first_modal_as_over_returned"] is True
        assert seen["loop_back"] is True
        assert result == wx.ID_OK
        assert frame.IsEnabled()
    finally:
        frame.Destroy()


def test_a_dialog_cancelled_while_it_waited_is_not_ended_again(app, monkeypatch, capfd):
    """#894's review: the worktree is made under More Options, so New
    Session waits; More Options closes and you press Cancel before the next
    look. That look must leave it alone: ended again with OK, the session
    would start after Cancel."""
    monkeypatch.setattr(dialogs, "END_MODAL_AGAIN_MS", 60)
    ended = []
    real = dialogs._end_modal
    monkeypatch.setattr(dialogs, "_end_modal",
                        lambda dialog, code: (ended.append(code), real(dialog, code))[1])
    frame = _frame()
    try:
        seen, result = _dialog_under_another(
            frame, lambda first, loop: dialogs._end_modal_on_top(first, wx.ID_OK, loop), "closing",
            capfd, after=lambda first: first.EndModal(wx.ID_CANCEL),
            what="a dialog cancelled while it waited")
        assert result == wx.ID_CANCEL
        assert seen["first_modal_after_finish"] is True  # it did wait
        assert seen["modal_as_it_returned"] is False
        assert ended == []  # the look again, after Cancel, did nothing
    finally:
        frame.Destroy()
    # The first call still ends one that was never shown, as a test's is.
    frame = _frame()
    hidden = wx.Dialog(frame, title="Never shown")
    try:
        dialogs._end_modal_on_top(hidden, wx.ID_OK, 12345)
        assert ended == [wx.ID_OK] and hidden.GetReturnCode() == wx.ID_OK
        dialogs._end_modal_on_top(hidden, wx.ID_CANCEL, 12345, retry=True)
        assert ended == [wx.ID_OK]
    finally:
        hidden.Destroy()
        frame.Destroy()


def test_a_dialog_finished_with_nothing_over_it_closes_at_once(app):
    frame = _frame()
    first = wx.Dialog(frame, title="First")
    try:
        seen = {}

        def finish():
            dialogs._end_modal_on_top(first, wx.ID_OK, dialogs.running_loop())
            seen["shown_after"] = first.IsShown()  # ended in the call, not later

        wx.CallAfter(_once(lambda: _session_begun(first), finish))
        assert first.ShowModal() == wx.ID_OK
        assert seen == {"shown_after": False}
        # Never shown (a test's dialog), or with no loop noted: ended as before.
        ended = []
        real = dialogs._end_modal
        dialogs._end_modal = lambda dialog, code: ended.append(code)
        try:
            dialogs._end_modal_on_top(first, wx.ID_CANCEL, None)
            dialogs._end_modal_on_top(first, wx.ID_CANCEL, 12345)
        finally:
            dialogs._end_modal = real
        assert ended == [wx.ID_CANCEL, wx.ID_CANCEL]
    finally:
        first.Destroy()
        frame.Destroy()


@windows_layout
def test_focus_goes_back_where_it_was(app):
    frame = _frame()
    frame.Show()
    box = frame.GetChildren()[0]
    page = _Kept(frame)
    try:
        _after(page, lambda: page.EndModal(wx.ID_CANCEL))
        page.run_kept(came_from=box)
        wx.Yield()
        assert wx.Window.FindFocus() is box
    finally:
        page.Destroy()
        frame.Destroy()


def test_never_back_into_the_hidden_page(app):
    # #693 review: a page that loaded while hidden may hold focus itself;
    # going back there would send every key into an invisible window.
    frame = _frame()
    page = _Kept(frame)
    inside = wx.Button(page, label="In the page")
    went = []
    monkey = dialogs._return_to
    dialogs._return_to = went.append
    try:
        _after(page, lambda: page.EndModal(wx.ID_CANCEL))
        page.run_kept(came_from=inside)
        assert went == [None]
    finally:
        dialogs._return_to = monkey
        page.Destroy()
        frame.Destroy()


class _View(wx.Panel):
    """Just enough of a web view to build a real FormattedMessageDialog."""

    def __init__(self, parent):
        super().__init__(parent)
        self.SetLabel("wxWebView")  # as wx titles the real one
        self.scripts, self.focused = [], 0

    def EnableAccessToDevTools(self, _on):
        pass

    def AddScriptMessageHandler(self, _name):
        pass

    def AddUserScript(self, script):
        self.scripts.append(script)

    def SetPage(self, _html, _base):
        pass

    def LoadURL(self, _url):
        pass

    def GetCurrentTitle(self):
        return "Message"

    def RunScript(self, _script):
        return True, ""

    def SetFocus(self):
        self.focused += 1


class _Event:
    def __init__(self, text=""):
        self.text = text

    def GetString(self):
        return self.text

    def GetURL(self):
        return "about:blank"


def _real_page(monkeypatch, frame, watch):
    import wx.html2
    monkeypatch.setattr(wx.html2.WebView, "New", staticmethod(lambda parent, backend=None: _View(parent)))
    monkeypatch.setattr(dialogs, "_watch_pages", lambda: watch)
    return dialogs.FormattedMessageDialog(frame, "Message", "<p>x</p>")


def test_mac_and_linux_pages_still_answer_escape_and_take_focus(app, monkeypatch):
    # #693 review: with nothing watching, the page's own events still work.
    frame = _frame()
    page = _real_page(monkeypatch, frame, watch=False)
    try:
        assert page._watchdog is None
        assert dialogs._HEARTBEAT not in page.view.scripts
        page.Show()
        page._on_loaded(_Event())
        assert page._loaded and page.view.focused
        ended = []
        monkeypatch.setattr(page, "EndModal", ended.append)
        page._on_script_message(_Event("escape"))
        page._on_navigated(_Event())
        wx.Yield()
        assert ended == [wx.ID_CANCEL]
    finally:
        page.Destroy()
        frame.Destroy()


@msaa
def test_the_web_views_window_has_no_title_to_read(app, monkeypatch):
    # #693: JAWS said "wxWebView", wx's title for it, on the way into the page.
    frame = _frame()
    page = _real_page(monkeypatch, frame, watch=True)
    try:
        assert page.view.GetLabel() == ""
    finally:
        page.Destroy()
        frame.Destroy()


def test_a_page_that_loads_while_hidden_is_focused_only_on_showing(app, monkeypatch):
    frame = _frame()
    page = _real_page(monkeypatch, frame, watch=True)
    try:
        page._on_loaded(_Event())
        assert page._loaded and page._focus_on_show and not page.view.focused
    finally:
        page.Destroy()
        frame.Destroy()
