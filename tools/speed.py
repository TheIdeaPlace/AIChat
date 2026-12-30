import ctypes, sys, time, statistics
sys.path[:0]=['tests','tools','.']
import wx
app=wx.App()
from win_events import Watcher
from thechatplace import row_look
from thechatplace.list_model import ListState, Row
from thechatplace.ui import row_drawing
from thechatplace.ui.list_control import AccessibleList, Policy
u=row_drawing._user
def pump(s):
    end=time.monotonic()+s
    while time.monotonic()<end: wx.YieldIfNeeded(); time.sleep(.005)
parts=[("title","Walk chat 71 with a name"),("provider","Claude"),("charged","Claude subscription"),("folder","Website"),("status","idle"),("activity","active 4 days ago"),("kind","Chat Place session")]
rows=[Row(n,", ".join(t for _,t in parts)+f" {n}",look=row_look.chat(parts)) for n in range(85)]
for lines in (1,2,1,2):
    f=wx.Frame(None,size=(400,640)); l=AccessibleList(f,ListState("x"),Policy(),lines=lines)
    z=wx.BoxSizer(); z.Add(l.window,1,wx.EXPAND); f.SetSizer(z); f.Show(); f.Raise(); l.update(rows); l.focus(); pump(.4)
    h=l.window.GetHandle(); key,paint=[],[]
    for n in range(12):
        for vk in (0x22,0x21):
            a=time.perf_counter(); u.SendMessageW(h,0x100,vk,1); b=time.perf_counter(); l.window.Update(); c=time.perf_counter()
            key.append((b-a)*1000); paint.append((c-b)*1000); pump(.01)
    print(lines,"key ms",round(statistics.median(key),2),max(map(lambda x:round(x,1),key)),"paint ms",round(statistics.median(paint),2),round(max(paint),1))
    u.SendMessageW(h,0x100,0x24,1); pump(.2)
    with Watcher() as w:
        w.take(); u.SendMessageW(h,0x100,0x22,1); l.window.Update(); pump(.3)
        print(lines,"events",[e[1:] for e in w.take()])
    if lines==2:
        d=l._backing.drawing
        import cProfile,pstats
        p=cProfile.Profile(); p.enable()
        for n in range(20): l.window.Refresh(); l.window.Update()
        p.disable(); pstats.Stats(p).sort_stats("tottime").print_stats(12)
        for name in ("_page",):
            p=cProfile.Profile(); p.enable()
            for n in range(20): u.SendMessageW(h,0x100,0x22 if n%2 else 0x21,1)
            p.disable(); pstats.Stats(p).sort_stats("tottime").print_stats(8)
    f.Destroy(); pump(.1)
