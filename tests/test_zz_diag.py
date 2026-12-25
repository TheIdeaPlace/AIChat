from test_ui_mcp import *  # noqa
from test_ui_mcp import _slow_host, _opened
for _n in list(globals()):
    if _n.startswith("test_"):
        del globals()[_n]


def test_where_the_focus_is(frame, monkeypatch):
    from thechatplace.ui.dialogs import ConnectedToolsDialog
    for wait in (True, False):
        monkeypatch.setattr(ConnectedToolsDialog, "WAIT_ON_CLOSE", wait)
        host, asked = _slow_host()
        dialog = _opened(frame, host)
        a = dialog.tools.arrival
        names = {id(dialog.list): "list", id(dialog.close_btn): "close", id(dialog.details): "details"}
        now = wx.Window.FindFocus()
        print("DIAG", wait, "focus", names.get(id(now), now), "was", names.get(id(a._was), a._was),
              "pending", a._pending, "close accepts", dialog.close_btn.AcceptsFocus(), "active", dialog.IsActive())
        asked[0]([McpServer("notes", "connected")], "")
        pump(lambda: False, timeout=0.3)
        now = wx.Window.FindFocus()
        print("DIAG after", wait, names.get(id(now), now))
        dialog.Destroy()
