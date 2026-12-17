# The native reference for the list prototype (dev-notes/list-control.md): Windows' own list box
# or list view (WinForms over the real Win32 controls, with classic Win32 menus), running the same
# scenarios on the same keys as tools/listproto/app.py, done the plain way each control offers:
# rows changed with Items[i] = text (list box: delete and insert) or Item.Text (list view:
# LVM_SETITEMTEXT), inserted and removed with Items.Insert and RemoveAt, sorted and filtered by
# refilling and selecting your row. What a screen reader says here is what Windows' own control
# gives by default.
#
#   powershell -STA -File native.ps1 [-Control ListBox|ListView]
param([ValidateSet('ListBox', 'ListView')][string]$Control = 'ListBox')
Add-Type -AssemblyName System.Windows.Forms

function New-Chats { [ordered]@{
  release  = @('Release notes for 2.3', 'WeatherApp', 'needs you', '')
  flaky    = @('Flaky upload test', 'PhotoSync', 'idle', '')
  radar    = @('Fix the radar loop', 'WeatherApp', 'working', '')
  prompt   = @('Why does my prompt take two seconds to appear?', 'dotfiles', 'idle', '')
  budget   = @('Budget check', 'Claude API credits', 'idle', '')
  shopping = @('Shopping list', 'shopping', 'idle', '')
  review   = @('Code review of the sync change', 'PhotoSync', 'needs you', '')
  plan     = @('Plan the 3.0 release', 'WeatherApp', 'idle', '')
  garden   = @('Garden planner', 'home', 'working', '')
  tax      = @('Tax questions for this year', 'home', 'idle', '')
  notes    = @('Meeting notes', 'home', 'idle', '')
} }
$chats = New-Chats
$script:order = [Collections.Generic.List[string]]@('release', 'flaky', 'radar', 'prompt', 'budget', 'shopping', 'review', 'plan')
$script:sorted = $false; $script:only = $null; $script:shown = @()
$pieces = 'Counting now. One', 'Counting now. One, two', 'Counting now. One, two, three', 'Counting now. One, two, three, four', 'Counting now. One, two, three, four, five.'

function RowText($k) { $c = $chats[$k]; $t = "$($c[0]), Claude, $($c[1]), $($c[2])"; if ($c[3]) { $t += ", $($c[3])" }; $t }
function Visible {
  $keys = @($script:order | Where-Object { -not $script:only -or $chats[$_][1] -eq $script:only })
  if ($script:sorted) { $keys = @($keys | Sort-Object { $chats[$_][0] }) }
  ,$keys
}

$f = New-Object Windows.Forms.Form
$f.Text = "Native reference: $Control"; $f.Width = 900; $f.Height = 520; $f.KeyPreview = $true
$before = New-Object Windows.Forms.Button; $before.Text = '&Before'; $before.SetBounds(10, 10, 100, 28)
$label = New-Object Windows.Forms.Label; $label.Text = '&Chats:'; $label.SetBounds(10, 44, 200, 20)
if ($Control -eq 'ListBox') {
  $list = New-Object Windows.Forms.ListBox
} else {
  $list = New-Object Windows.Forms.ListView
  $list.View = 'Details'; $list.HeaderStyle = 'None'; $list.FullRowSelect = $true; $list.MultiSelect = $false; $list.HideSelection = $false
  [void]$list.Columns.Add('Chats', 840)
}
$list.SetBounds(10, 66, 860, 340)
$after = New-Object Windows.Forms.Button; $after.Text = '&After'; $after.SetBounds(10, 414, 100, 28)
$status = New-Object Windows.Forms.StatusBar
$f.Controls.AddRange(@($before, $label, $list, $after, $status))

function Count { if ($Control -eq 'ListBox') { $list.Items.Count } else { $list.Items.Count } }
function FocusIndex { if ($Control -eq 'ListBox') { $list.SelectedIndex } else { if ($list.FocusedItem) { $list.FocusedItem.Index } else { -1 } } }
function MineKey { $i = FocusIndex; if ($i -ge 0 -and $i -lt $script:shown.Count) { $script:shown[$i] } else { $null } }
function SelectRow($i) {
  if ($i -lt 0) { return }
  if ($Control -eq 'ListBox') { $list.SelectedIndex = $i } else { $it = $list.Items[$i]; $it.Selected = $true; $it.Focused = $true; $it.EnsureVisible() }
}
function SetRow($i, $text) { if ($Control -eq 'ListBox') { $list.Items[$i] = $text } else { $list.Items[$i].Text = $text } }
function InsertRow($i, $text) { if ($Control -eq 'ListBox') { $list.Items.Insert($i, $text) } else { [void]$list.Items.Insert($i, $text) } }
function Refill($land) {
  # A sort or a filter: the rows written again, your row (or $land) selected.
  $mine = if ($land) { $land } else { MineKey }
  $keys = Visible
  $list.BeginUpdate(); $list.Items.Clear()
  foreach ($k in $keys) { if ($Control -eq 'ListBox') { [void]$list.Items.Add((RowText $k)) } else { [void]$list.Items.Add((RowText $k)) } }
  $list.EndUpdate()
  $script:shown = $keys
  $at = [array]::IndexOf($keys, $mine); if ($at -lt 0) { $at = 0 }
  if ($keys.Count) { SelectRow $at }
}
function Edit {
  # Rows in place: those gone removed, new ones inserted, changed ones rewritten.
  $keys = Visible; $mine = MineKey
  for ($i = $script:shown.Count - 1; $i -ge 0; $i--) { if ($keys -notcontains $script:shown[$i]) { $list.Items.RemoveAt($i) } }
  $now = [Collections.Generic.List[string]]@($script:shown | Where-Object { $keys -contains $_ })
  for ($i = 0; $i -lt $keys.Count; $i++) { if ($now.Count -le $i -or $now[$i] -ne $keys[$i]) { InsertRow $i (RowText $keys[$i]); $now.Insert($i, $keys[$i]) } }
  $script:shown = $keys
  for ($i = 0; $i -lt $keys.Count; $i++) {
    $want = RowText $keys[$i]
    $have = if ($Control -eq 'ListBox') { [string]$list.Items[$i] } else { $list.Items[$i].Text }
    if ($have -ne $want) { SetRow $i $want }
  }
  if ((FocusIndex) -lt 0 -and $keys.Count) { $at = [array]::IndexOf($keys, $mine); if ($at -lt 0) { $at = 0 }; SelectRow $at }
}
# A timer that runs $do once, with $arg, after $ms. No closures: event handlers run in this script's
# scope (the message loop runs inside ShowDialog, called from it), so they see its functions.
$script:timers = New-Object Collections.ArrayList
function Later([int]$ms, [scriptblock]$do, $arg = $null) {
  $t = New-Object Windows.Forms.Timer; $t.Interval = $ms; $t.Tag = @($do, $arg)
  $t.Add_Tick({ $this.Stop(); [void]$script:timers.Remove($this); & $this.Tag[0] $this.Tag[1] })
  [void]$script:timers.Add($t); $t.Start()
}


$menu = New-Object Windows.Forms.MainMenu
$view = $menu.MenuItems.Add('&View')
[void]$view.MenuItems.Add('Sort by &Title, or back', { $script:sorted = -not $script:sorted; Refill $null })
[void]$view.MenuItems.Add('Show only &WeatherApp, or all', { $script:only = if ($script:only) { $null } else { 'WeatherApp' }; Refill $null })
$f.Menu = $menu

$ctx = New-Object Windows.Forms.ContextMenu
[void]$ctx.MenuItems.Add('&Open'); [void]$ctx.MenuItems.Add('&Hide this chat', { $k = MineKey; if ($k) { [void]$script:order.Remove($k); Edit } })
$list.ContextMenu = $ctx

$f.Add_KeyDown({
  param($s, $e)
  if (-not $e.Control) { return }
  $mine = MineKey
  switch ($e.KeyCode) {
    'D1' { $list.Items.Clear(); $script:shown = @(); Later 1500 { Refill $script:order[$script:order.Count - 1]; SelectRow ((Count) - 1) } }
    'D2' { Later 1000 { $k = MineKey; $at = [Math]::Max(0, $script:order.IndexOf($k) - 1); if ($script:order.Contains('garden')) { [void]$script:order.Remove('garden'); [void]$script:order.Remove('tax') } else { $script:order.InsertRange($at, [string[]]@('garden', 'tax')) }; Edit } }
    'D3' { Later 1000 { $v = Visible; $at = [array]::IndexOf($v, (MineKey)); if ($at -gt 0) { [void]$script:order.Remove($v[$at - 1]); Edit } } }
    'D4' { Later 1000 { $k = MineKey; $c = $chats[$k]; $c[2] = @{ 'idle' = 'working'; 'working' = 'needs you'; 'needs you' = 'idle' }[$c[2]]; Edit } }
    'D5' { for ($n = 0; $n -le 5; $n++) { Later (1000 + 400 * $n) { param($a) $c = $chats[$a[0]]; if ($a[1] -lt 5) { $c[2] = 'working'; $c[3] = $pieces[$a[1]] } else { $c[2] = 'idle' }; Edit } @($mine, $n) } }
    'D6' { Later 1000 { $k = MineKey; $c = $chats[$k]; $c[2] = if ($c[2] -ne 'needs you') { 'needs you' } else { 'idle' }; Edit } }
    'D7' { Later 1000 { $script:only = if ($script:only) { $null } else { 'WeatherApp' }; Refill $null } }
    'D8' { Later 1000 { $script:sorted = -not $script:sorted; Refill $null } }
    'D9' { Later 1000 { $list.AccessibleDescription = if ($list.AccessibleDescription) { $null } else { '2 working, 2 need you' } } }
    'D0' { Later 1000 { if ($script:order.Contains('notes')) { [void]$script:order.Remove('notes'); $script:order.Add('plan') } else { [void]$script:order.Remove('plan'); $script:order.Add('notes') }; Edit } }
    'D' {
      $d = New-Object Windows.Forms.Form; $d.Text = 'Columns'; $d.Width = 360; $d.Height = 160; $d.FormBorderStyle = 'FixedDialog'
      $ok = New-Object Windows.Forms.Button; $ok.Text = 'OK'; $ok.DialogResult = 'OK'; $ok.SetBounds(150, 70, 80, 28)
      $cancel = New-Object Windows.Forms.Button; $cancel.Text = 'Cancel'; $cancel.DialogResult = 'Cancel'; $cancel.SetBounds(240, 70, 80, 28)
      $d.AcceptButton = $ok; $d.CancelButton = $cancel; $d.Controls.AddRange(@($ok, $cancel))
      Later 800 { foreach ($k in @($chats.Keys)) { $chats[$k][3] = if ($chats[$k][3] -eq 'checked') { '' } else { 'checked' } }; Edit }
      [void]$d.ShowDialog($f)
    }
    'M' { $script:inMenu = $true; Later 800 { if ($script:inMenu) { $k = MineKey; if ($k) { [void]$script:order.Remove($k); Edit } } }; $ctx.Show($list, (New-Object Drawing.Point(20, 20))); $script:inMenu = $false }
    'R' { $script:chats = New-Chats; $script:order = [Collections.Generic.List[string]]@('release', 'flaky', 'radar', 'prompt', 'budget', 'shopping', 'review', 'plan'); $script:sorted = $false; $script:only = $null; Refill $null }
  }
})
# Filled once the window is shown: a list view's item states set before its window exists are lost
# (it started on the first row, not yours, in the VM).
$f.Add_Shown({ Refill 'radar'; $list.Focus() })
[void]$f.ShowDialog()
