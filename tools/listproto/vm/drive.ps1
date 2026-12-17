# Runs in the VM, in the signed-in session. Sends keys to whatever has focus, never activating a
# window between keys. Prints, for each step, the NVDA speech logged after it (if NVDA is running).
#   k <SendKeys>  key(s)       t <text> type (letters as keys, others as Unicode)
#   w <seconds>   wait         n <SendKeys> with Insert held (screen reader key)
#   A             the Applications (context menu) key
#   l <label>     no key: just report the speech logged since the previous step
#   f <title>     bring the window whose title contains <title> to the front ONCE (like Alt+Tab)
param([Parameter(Mandatory)][string]$Steps, [string]$Log = 'C:\vmtest\rec\nvda.log')
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
function CaretLine { $el = [System.Windows.Automation.AutomationElement]::FocusedElement; $tp = $null; if (-not $el.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern, [ref]$tp)) { return 'no text pattern' }; $r = $tp.GetSelection()[0].Clone(); $r.ExpandToEnclosingUnit([System.Windows.Automation.Text.TextUnit]::Line); $r.GetText(80).Replace("`r",'').Replace("`n",'') }
Add-Type -AssemblyName System.Windows.Forms
Add-Type @'
using System; using System.Runtime.InteropServices; using System.Text;
public static class DK {
  [StructLayout(LayoutKind.Sequential)] public struct KI { public ushort vk; public ushort scan; public uint flags; public uint time; public IntPtr extra; }
  [StructLayout(LayoutKind.Sequential)] public struct MI { public int dx; public int dy; public uint data; public uint flags; public uint time; public IntPtr extra; }
  [StructLayout(LayoutKind.Explicit, Size = 40)] public struct IN { [FieldOffset(0)] public uint type; [FieldOffset(8)] public KI ki; [FieldOffset(8)] public MI mi; }
  [DllImport("user32.dll", SetLastError = true)] static extern uint SendInput(uint n, IN[] i, int s);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  static void Send(ushort vk, ushort scan, uint flags) { var a = new IN(); a.type = 1; a.ki.vk = vk; a.ki.scan = scan; a.ki.flags = flags; SendInput(1, new[] { a }, Marshal.SizeOf(typeof(IN))); }
  public static void Char(char c) { Send(0, c, 4); Send(0, c, 6); }
  public static void InsTab() { Insert(false); System.Threading.Thread.Sleep(80); Send(0x09, 0x0F, 0); System.Threading.Thread.Sleep(40); Send(0x09, 0x0F, 2); System.Threading.Thread.Sleep(80); Insert(true); }
  public static void Apps() { Send(0x5D, 0x5D, 1); Send(0x5D, 0x5D, 3); }
  public static void Insert(bool up) { Send(0x2D, 0x52, 1u | (up ? 2u : 0u)); }
  public static void Nudge() { var a = new IN(); a.type = 0; a.mi.flags = 1; SendInput(1, new[] { a }, Marshal.SizeOf(typeof(IN))); }
  public delegate bool EP(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EP f, IntPtr l);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  public static string Title() { var s = new StringBuilder(512); GetWindowText(GetForegroundWindow(), s, 512); return s.ToString(); }
}
'@
function LogLen { if (Test-Path $Log) { $f = [IO.File]::Open($Log, 'Open', 'Read', 'ReadWrite, Delete'); try { $f.Length } finally { $f.Close() } } else { 0 } }
function ReadFrom([long]$pos) {
  if (-not (Test-Path $Log)) { return @() }
  $fs = [IO.File]::Open($Log, 'Open', 'Read', 'ReadWrite, Delete')
  try { [void]$fs.Seek($pos, 'Begin'); $sr = New-Object IO.StreamReader($fs, [Text.Encoding]::UTF8); $txt = $sr.ReadToEnd() } finally { $fs.Close() }
  $out = @()
  foreach ($m in [regex]::Matches($txt, "Speaking \[(.*?)\]\r?\n")) { $out += $m.Groups[1].Value }
  $out
}
$pos = LogLen
$n = 0
foreach ($raw in Get-Content $Steps -Encoding UTF8) {
  $n++
  $line = $raw.TrimEnd()
  if (-not $line.Trim() -or $line.TrimStart().StartsWith('#')) { continue }
  $op = $line.Substring(0, 1); $arg = if ($line.Length -gt 2) { $line.Substring(2) } else { '' }
  switch -CaseSensitive ($op) {
    'N' { $script:cnt = 0; [DK]::EnumWindows({ param($h, $l) $s = New-Object Text.StringBuilder 512; [void][DK]::GetWindowText($h, $s, 512); if ([DK]::IsWindowVisible($h) -and $s.ToString() -like "*$arg*") { $script:cnt++ }; $true }, [IntPtr]::Zero) | Out-Null; "[$n] windows titled '$arg': $script:cnt" }
    'g' { if ([DK]::Title() -notlike "*$arg*") { "[$n] VOID: expected '$arg' in front, found '$([DK]::Title())'. Stopping."; exit } }
    'p' { [System.Windows.Forms.SendKeys]::SendWait($arg.Replace('{SPACE}', ' ')); Start-Sleep -Milliseconds 120; "[$n] p $arg" }
    'r' { $e = [System.Windows.Automation.AutomationElement]::FocusedElement; $tg = $null; $x = ''; if ($e.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$tg)) { $x = " toggle=" + $tg.Current.ToggleState }; "[$n] focus: $($e.Current.ControlType.ProgrammaticName -replace 'ControlType.','') '$($e.Current.Name)' id=$($e.Current.AutomationId)$x" }
    'c' { "[$n] caret line: [" + (CaretLine) + ']' }
    'w' { Start-Sleep -Milliseconds ([int]([double]$arg * 1000)) }
    'f' {
      $p = Get-Process | Where-Object { $_.MainWindowTitle -like "*$arg*" } | Select-Object -First 1
      if (-not $p) { throw "No window titled like '$arg'." }
      [DK]::Nudge(); [void][DK]::SetForegroundWindow($p.MainWindowHandle); Start-Sleep -Milliseconds 600
      "[$n] front: $([DK]::Title())"
    }
    'F' {
      $script:hit = [IntPtr]::Zero
      [DK]::EnumWindows({ param($h, $l) $s = New-Object Text.StringBuilder 512; [void][DK]::GetWindowText($h, $s, 512); if ([DK]::IsWindowVisible($h) -and $s.ToString() -like "*$arg*") { $script:hit = $h; return $false }; $true }, [IntPtr]::Zero) | Out-Null
      if ($script:hit -eq [IntPtr]::Zero) { throw "No window titled like '$arg'." }
      [DK]::Nudge(); [void][DK]::SetForegroundWindow($script:hit); Start-Sleep -Milliseconds 600
      "[$n] front: $([DK]::Title())"
    }
    'k' { [System.Windows.Forms.SendKeys]::SendWait($arg.Replace('{SPACE}', ' ')) }
    'l' { }
    'A' { [DK]::Apps() }
    'T' { [DK]::InsTab() }
    'M' {
      # A scenario starts: said through JAWS's API, so it lands in Speech History in order and the
      # history can be split by scenario afterwards. Printed for NVDA, whose log is read per step.
      "[$n] MARK $arg"
      if (Get-Process jfw -ErrorAction SilentlyContinue) {
        try { if (-not $script:jaws) { $script:jaws = New-Object -ComObject FreedomSci.JawsApi }; [void]$script:jaws.SayString("MARK $arg", $false) } catch { "[$n] JAWS API: $_" }
      }
    }
    'X' { $o = & powershell -NoProfile -ExecutionPolicy Bypass -File $arg 2>&1 | Out-String; "[$n] ran $arg : $($o.Trim())" }
    'n' { try { [DK]::Insert($false); Start-Sleep -Milliseconds 60; [System.Windows.Forms.SendKeys]::SendWait($arg); Start-Sleep -Milliseconds 60 } finally { [DK]::Insert($true) } }
    't' {
      foreach ($ch in $arg.ToCharArray()) {
        if ([char]::IsLetterOrDigit($ch)) { [System.Windows.Forms.SendKeys]::SendWait([string]$ch) } else { [DK]::Char($ch) }
        Start-Sleep -Milliseconds 150
      }
    }
    default { throw "line ${n}: unknown op '$op'" }
  }
  if ($op -ceq "M" -or $op -ceq "w" -or $op -ceq "F" -or $op -ceq "f" -or $op -ceq "c" -or $op -ceq "p" -or $op -ceq "r" -or $op -ceq "g" -or $op -ceq "N" -or $op -ceq "X") { continue }
  # wait for speech, then report what NVDA logged since the previous step
  Start-Sleep -Milliseconds 1800
  $end = LogLen; $said = ReadFrom $pos; $pos = $end
  "$(Get-Date -f HH:mm:ss.f) [$n] $op $arg  | title: $([DK]::Title())"
  foreach ($s in $said) { "      said: $s" }
}
