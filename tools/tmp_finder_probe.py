import subprocess, sys, os, tempfile, pathlib
sys.path[:0] = ["tests", "."]
if len(sys.argv) > 1:
    import wx, faulthandler; faulthandler.enable()
    import test_mac_pasteboard as t
    app = wx.App()
    kind = sys.argv[1]
    d = pathlib.Path(tempfile.mkdtemp()); f = d / "GHManage"
    f.write_text("x")
    t._copy([f], name="", references=kind != "path")
    if kind == "gone": f.unlink()
    from thechatplace.ui import mac_a11y
    print("macOS says", mac_a11y.pasteboard_files(), flush=True)
    wx.TheClipboard.Open()
    print("supported", wx.TheClipboard.IsSupported(wx.DataFormat(wx.DF_FILENAME)), flush=True)
    data = wx.FileDataObject()
    print("GetData", wx.TheClipboard.GetData(data), list(data.GetFilenames()), flush=True)
    text = wx.TextDataObject()
    print("text", wx.TheClipboard.GetData(text), repr(text.GetText()), flush=True)
    os._exit(0)
for kind in ("path", "reference", "gone"):
    r = subprocess.run([sys.executable, __file__, kind], capture_output=True, text=True)
    print("==", kind, "exit", r.returncode); print(r.stdout); print(r.stderr[-1500:])
