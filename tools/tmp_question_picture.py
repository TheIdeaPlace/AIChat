import sys, tempfile, pathlib
from types import SimpleNamespace
sys.path[:0] = ["tests", "."]
import wx
app = wx.App()
from thechatplace.ui.dialogs import QuestionDialog
long = ("Keeps the branch, runs every check again on each platform, and waits for the last one before it "
        "merges, so nothing goes in that hasn't been tested whole")
o = [{"label": "Wait for every check", "description": long}, {"label": "Merge now", "description": "Faster"}]
req = SimpleNamespace(said="", questions=lambda: [
    {"header": "Merge", "question": "How should this go in?", "options": o},
    {"header": "Checks", "question": "Which checks?", "multiSelect": True, "options": o}])
f = wx.Frame(None)
for name, size in (("normal", None), ("narrow", (480, 560))):
    d = QuestionDialog(f, "Probe", req)
    if size: d.SetSize(size)
    d.Show(); d.Raise()
    for _ in range(20): wx.Yield(); wx.MilliSleep(30)
    r = d.GetScreenRect(); s = wx.ScreenDC(); b = wx.Bitmap(r.width, r.height); m = wx.MemoryDC(b)
    m.Blit(0, 0, r.width, r.height, s, r.x, r.y); m.SelectObject(wx.NullBitmap)
    b.SaveFile(f"question-{name}.png", wx.BITMAP_TYPE_PNG); d.Destroy()
