# Logs the WinEvents (MSAA) fired by windows of the named process for -Seconds, with time, event, window class,
# object id, child id, and the object's name where it can be read. Out-of-context hook, so it runs in its own process.
param([int]$ProcessId = 0, [string]$Process = 'ListPrototype', [int]$Seconds = 120, [string]$Out = 'C:\vmtest\acc\winevents.txt')
Add-Type -ReferencedAssemblies Accessibility, System.Windows.Forms -TypeDefinition @'
using System; using System.Runtime.InteropServices; using System.Text; using System.Collections.Generic; using Accessibility;
public static class WE {
  public delegate void P(IntPtr hook, uint ev, IntPtr hwnd, int idObject, int idChild, uint thread, uint time);
  [DllImport("user32.dll")] public static extern IntPtr SetWinEventHook(uint min, uint max, IntPtr mod, P cb, uint pid, uint tid, uint flags);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("oleacc.dll")] static extern int AccessibleObjectFromEvent(IntPtr h, int id, int child, [MarshalAs(UnmanagedType.Interface)] out IAccessible acc, [MarshalAs(UnmanagedType.Struct)] out object c);
  public static List<string> Lines = new List<string>();
  public static P Keep;
  public static void Start(uint pid) { Keep = new P(Cb); SetWinEventHook(0x0001, 0x7FFFFFFF, IntPtr.Zero, Keep, pid, 0, 2); }
  static string Name(uint ev) {
    switch (ev) { case 0x8005: return "FOCUS"; case 0x8006: return "SELECTION"; case 0x8007: return "SELECTIONADD"; case 0x8008: return "SELECTIONREMOVE"; case 0x800C: return "NAMECHANGE"; case 0x8000: return "CREATE"; case 0x8001: return "DESTROY"; case 0x8004: return "REORDER"; case 0x800A: return "STATECHANGE"; case 0x800E: return "VALUECHANGE"; case 0x800D: return "DESCRIPTIONCHANGE"; case 0x0004: return "MENUSTART"; case 0x0005: return "MENUEND"; case 0x0006: return "MENUPOPUPSTART"; case 0x0007: return "MENUPOPUPEND"; case 0x0003: return "FOREGROUND"; case 0x8002: return "SHOW"; case 0x8003: return "HIDE"; }
    return "0x" + ev.ToString("X");
  }
  public static void Cb(IntPtr hook, uint ev, IntPtr hwnd, int idObject, int idChild, uint thread, uint time) {
    if (ev == 0x800B) return; // location changes: noise
    var c = new StringBuilder(64); GetClassName(hwnd, c, 64);
    string nm = "";
    if (ev != 0x8001) { try { IAccessible a; object ch; if (AccessibleObjectFromEvent(hwnd, idObject, idChild, out a, out ch) == 0 && a != null) nm = a.get_accName(ch); } catch { nm = "?"; } }
    Lines.Add(DateTime.Now.ToString("HH:mm:ss.fff") + " " + Name(ev) + " " + c + " obj=" + idObject + " child=" + idChild + " name='" + nm + "'");
  }
}
'@
$p = if ($ProcessId) { Get-Process -Id $ProcessId } else { Get-Process $Process -ErrorAction SilentlyContinue | Select-Object -First 1 }
if (-not $p) { "no $Process"; return }
[WE]::Start([uint32]$p.Id)
$end = (Get-Date).AddSeconds($Seconds)
while ((Get-Date) -lt $end) { [System.Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 20; if ([WE]::Lines.Count -gt 0) { Add-Content $Out ([WE]::Lines.ToArray()) -Encoding UTF8; [WE]::Lines.Clear() } }
