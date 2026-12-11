# Prints the list box's own text for its selected row and its caret row in the window titled like
# "List prototype" (what JAWS reads from a list box), so a run can tell held text from written text.
Add-Type @'
using System; using System.Runtime.InteropServices; using System.Text;
public static class LBT {
  public delegate bool EP(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EP f, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr p, EP f, IntPtr l);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr SendMessage(IntPtr h, int m, IntPtr w, StringBuilder l);
  [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, int m, IntPtr w, IntPtr l);
}
'@
$script:top = [IntPtr]::Zero
[LBT]::EnumWindows({ param($h, $l) $s = New-Object Text.StringBuilder 512; [void][LBT]::GetWindowText($h, $s, 512); if ($s.ToString() -like 'List prototype*') { $script:top = $h; return $false }; $true }, [IntPtr]::Zero) | Out-Null
if ($script:top -eq [IntPtr]::Zero) { 'no prototype window'; return }
$script:lb = [IntPtr]::Zero
[LBT]::EnumChildWindows($script:top, { param($h, $l) $c = New-Object Text.StringBuilder 64; [void][LBT]::GetClassName($h, $c, 64); if ($c.ToString() -eq 'ListBox') { $script:lb = $h; return $false }; $true }, [IntPtr]::Zero) | Out-Null
if ($script:lb -eq [IntPtr]::Zero) { 'no list box'; return }
$sel = [int][LBT]::SendMessage($script:lb, 0x0188, [IntPtr]::Zero, [IntPtr]::Zero)   # LB_GETCURSEL
$caret = [int][LBT]::SendMessage($script:lb, 0x019F, [IntPtr]::Zero, [IntPtr]::Zero) # LB_GETCARETINDEX
$t = New-Object Text.StringBuilder 4096
[void][LBT]::SendMessage($script:lb, 0x0189, [IntPtr]$sel, $t)                        # LB_GETTEXT
"selected=$sel caret=$caret text=[$($t.ToString())]"
