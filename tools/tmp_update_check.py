"""Throwaway: does the published OLD version, just installed, offer and install the published NEW one?"""
import ctypes, json, os, re, subprocess, sys, time
from ctypes import wintypes
from pywinauto import Desktop
OLD, NEW = sys.argv[1:3]
u = ctypes.WinDLL('user32', use_last_error=True)
for n in ('GetMenu', 'GetSubMenu'):
    getattr(u, n).restype = wintypes.HMENU
u.GetMenu.argtypes = [wintypes.HWND]; u.GetSubMenu.argtypes = [wintypes.HMENU, ctypes.c_int]
u.GetMenuItemCount.argtypes = [wintypes.HMENU]
u.GetMenuItemID.argtypes = [wintypes.HMENU, ctypes.c_int]; u.GetMenuItemID.restype = wintypes.UINT
u.GetMenuStringW.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.LPWSTR, ctypes.c_int, wintypes.UINT]
u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
ROOT = os.path.join(os.environ['LOCALAPPDATA'], 'TheChatPlace'); EXE = os.path.join(ROOT, 'current', 'TheChatPlace.exe')
bad = 0
def check(name, ok, more=''):
    global bad
    bad += not ok
    print('PASS' if ok else 'FAIL', name, more, flush=True)
def version():
    out = os.path.join(os.environ['RUNNER_TEMP'], 'smoke.json')
    if os.path.exists(out): os.remove(out)
    subprocess.run([EXE, '--smoke-test', out], timeout=120)
    return json.load(open(out, encoding='utf-8-sig'))['version']
def items(h, path=''):
    for i in range(u.GetMenuItemCount(h)):
        b = ctypes.create_unicode_buffer(300); u.GetMenuStringW(h, i, b, 300, 0x400)
        sub = u.GetSubMenu(h, i)
        if sub: yield from items(sub, path + b.value + ' > ')
        else: yield path + b.value, u.GetMenuItemID(h, i)
def windows():
    return [w for w in Desktop(backend='win32').windows() if w.is_visible() and w.window_text()]
def main_window():
    for w in windows():
        if u.GetMenu(w.handle) and 'Chat Place' in w.window_text(): return w
def update_items(w):
    return [(t, i) for t, i in items(u.GetMenu(w.handle)) if 'pdate' in t]
def texts(w):
    e = Desktop(backend='uia').window(handle=w.handle)
    return e, [c.window_text() for c in e.descendants() if c.window_text()]

subprocess.run([r'old\TheChatPlace-windows-Setup.exe', '--silent'], timeout=180)
time.sleep(6); subprocess.run(['taskkill', '/F', '/IM', 'TheChatPlace.exe'], capture_output=True)
v = version(); check(f'{OLD} is installed', v == OLD, v)
subprocess.Popen([EXE])
w = None; offered = []
for _ in range(90):
    time.sleep(1); w = w or main_window()
    if w:
        offered = update_items(w)
        if any(NEW in t for t, _ in offered): break
print('windows:', [x.window_text() for x in windows()]); print('Help:', offered)
hit = [x for x in offered if NEW in x[0]]
check(f'at start, Help offers {NEW} by itself', bool(hit), str(offered))
item = (hit or [x for x in offered if 'Check for' in x[0]])[0]
u.PostMessageW(w.handle, 0x111, item[1], 0)
box = None
for _ in range(60):
    time.sleep(1); box = next((x for x in windows() if x.window_text() == 'Update The Chat Place'), None)
    if box: break
check('it asks before installing', bool(box), str([x.window_text() for x in windows()]))
if box:
    e, t = texts(box); print('question:', t); check(f'the question names {NEW}', any(NEW in x for x in t))
    yes = [c for c in e.descendants(control_type='Button') if c.window_text().replace('&', '') == 'Yes'][0]
    try: yes.invoke()
    except Exception as err: print('invoke:', err); yes.click_input()
old_pid = w.process_id(); w2 = None; asked = 0
for _ in range(150):
    time.sleep(1)
    m = main_window()
    if m and m.process_id() != old_pid: w2 = m; break
print('windows after:', [x.window_text() for x in windows()])
check('it closed, updated and started again', bool(w2)); time.sleep(8)
print('windows later:', [x.window_text() for x in windows()])
if w2: print('Help now:', update_items(w2))
subprocess.run(['taskkill', '/F', '/IM', 'TheChatPlace.exe'], capture_output=True); time.sleep(2)
v = version(); check(f'{NEW} is what is installed now', v == NEW, v)
print('failed:', bad); sys.exit(bool(bad))
