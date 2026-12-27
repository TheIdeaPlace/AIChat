import sys, time, pytest
wx = pytest.importorskip("wx")
from test_ui_hidden import env, frame, fake_runner  # noqa
from test_ui_favorites import load, mark, let_go, go
from fake_env import pump

def test_plain(frame):
    for ms in (1, 5, 20, 100):
        got = []
        a = time.monotonic(); wx.CallLater(ms, lambda: got.append(time.monotonic()))
        print("DBG plain", ms, pump(lambda: got, 2), [g - a for g in got])
        got = []
        a = time.monotonic(); frame._later(ms, lambda: got.append(time.monotonic()))
        print("DBG later", ms, pump(lambda: got, 2), [g - a for g in got])

def test_favs(frame, env, monkeypatch):
    load(frame, env); mark(frame, monkeypatch, 1)
    for ms in (1, 5, 20, 100):
        got = []
        a = time.monotonic(); frame._later(ms, lambda: got.append(time.monotonic()))
        print("DBG marked", ms, pump(lambda: got, 2), [g - a for g in got])

def test_real(frame, env, monkeypatch):
    from test_ui_shift_enter import shown
    load(frame, env); mark(frame, monkeypatch, 1); let_go(monkeypatch)
    frame.unload_session(); shown(frame); frame.focus_sessions()
    from thechatplace.ui import favorites_dialog as module
    late = []
    def give_up():
        for w in wx.GetTopLevelWindows():
            if isinstance(w, module.FavoriteMessagesDialog) and w.IsModal():
                late.append(True); w.EndModal(wx.ID_CANCEL)
    made = module.FavoriteMessagesDialog.ShowModal
    def show(self):
        wx.CallLater(400, self.go); return made(self)
    monkeypatch.setattr(module.FavoriteMessagesDialog, "ShowModal", show)
    g = wx.CallLater(8000, give_up)
    a = time.monotonic(); frame.on_favorite_messages(); g.Stop()
    print("DBG real modal closed after", time.monotonic() - a, "late", late)
