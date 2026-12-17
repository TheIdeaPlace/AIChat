# Runs in the VM: opens JAWS Speech History (Insert+Space, H), reads its text from the page's
# data: URL through UI Automation, closes it and writes -Out. It doesn't clear the history (in JAWS 2027
# Insert+Space, Shift+H opens it again); callers split it at the marks drive.ps1 speaks.
param([string]$Out = 'C:\vmtest\rec\jaws-history.txt')
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms
Add-Type @'
using System; using System.Runtime.InteropServices;
public static class JK2 {
  [StructLayout(LayoutKind.Sequential)] public struct KI { public ushort vk; public ushort scan; public uint flags; public uint time; public IntPtr extra; }
  [StructLayout(LayoutKind.Explicit, Size = 40)] public struct IN { [FieldOffset(0)] public uint type; [FieldOffset(8)] public KI ki; }
  [DllImport("user32.dll")] static extern uint SendInput(uint n, IN[] i, int s);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr FindWindow(string c, string t);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, System.Text.StringBuilder s, int n);
  public static void Key(ushort vk, ushort scan, bool ext, bool up) { var a = new IN(); a.type = 1; a.ki.vk = vk; a.ki.scan = scan; a.ki.flags = (ext ? 1u : 0u) | (up ? 2u : 0u); SendInput(1, new[] { a }, Marshal.SizeOf(typeof(IN))); }
  public static string Title() { var s = new System.Text.StringBuilder(256); GetWindowText(GetForegroundWindow(), s, 256); return s.ToString(); }
}
'@
function Tap([uint16]$vk, [uint16]$scan) { [JK2]::Key($vk, $scan, $false, $false); Start-Sleep -Milliseconds 40; [JK2]::Key($vk, $scan, $false, $true) }
function Layer([uint16]$vk, [uint16]$scan, [bool]$shift) {
  [JK2]::Key(0x2D, 0x52, $true, $false); Start-Sleep -Milliseconds 60; Tap 0x20 0x39; Start-Sleep -Milliseconds 60; [JK2]::Key(0x2D, 0x52, $true, $true)
  Start-Sleep -Milliseconds 400
  if ($shift) { [JK2]::Key(0x10, 0x2A, $false, $false) }
  Tap $vk $scan
  if ($shift) { [JK2]::Key(0x10, 0x2A, $false, $true) }
}
Layer 0x48 0x23 $false
$text = $null
for ($i = 0; $i -lt 20 -and -not $text; $i++) {
  Start-Sleep -Milliseconds 700
  if ([JK2]::Title() -ne 'Speech History') { continue }
  $root = [System.Windows.Automation.AutomationElement]::FromHandle([JK2]::GetForegroundWindow())
  $all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
  $lines = @(); foreach ($e in $all) { $n = $e.Current.Name; if ($e.Current.ControlType -eq [System.Windows.Automation.ControlType]::Text -and $n.Trim()) { $lines += $n.Trim() } elseif ($n -like 'data:text/html;charset=utf-8;base64,*' -and -not $text) { $b = ($n.Substring(36) -replace ' - Web content$', ''); try { $text = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($b)) } catch {} } }
  if ($lines.Count -gt 0) { $text = $lines -join "<BR>" }
}
for ($k = 0; $k -lt 5; $k++) { $h = [JK2]::FindWindow($null, 'Speech History'); if ($h -eq [IntPtr]::Zero) { break }; [void][JK2]::PostMessage($h, 0x10, [IntPtr]::Zero, [IntPtr]::Zero); Start-Sleep -Milliseconds 700 }
# no clear: Insert+Space, Shift+H opens it again in JAWS 2027
if (-not $text) { $text = '(could not read Speech History)' }
$text = $text -replace '(?i)<br\s*/?>', "`n" -replace '<[^>]+>', '' -replace '&rsquo;', [string][char]0x2019 -replace '&amp;', '&' -replace '&quot;', '"' -replace '&#39;', "'" -replace '&lt;', '<' -replace '&gt;', '>'
New-Item -ItemType Directory -Force (Split-Path $Out) | Out-Null
Set-Content $Out $text -Encoding UTF8
"front after: $([JK2]::Title())"
