# Runs in the VM, in the signed-in session, with JAWS or NVDA already running: every target (the
# prototype on each backing, and Windows' own list box and list view through native.ps1) through
# scenarios.steps, one after another. Writes C:\vmtest\rec\out\<sr>-<run>-<target>.txt (drive.ps1's
# report; with NVDA, its speech after each step) and, under JAWS, <...>.jaws.txt (Speech History).
param([Parameter(Mandatory)][ValidateSet('nvda', 'jaws')][string]$Sr, [int]$Run = 1,
      [string[]]$Targets = @('listbox', 'listbox-rows', 'listctrl', 'listctrl-virtual', 'dataview', 'native-ListBox', 'native-ListView'))
$ErrorActionPreference = 'Continue'
$out = 'C:\vmtest\rec\out'
New-Item -ItemType Directory -Force $out | Out-Null
$exe = 'C:\vmtest\apps\ListPrototype\ListPrototype.exe'
function Stop-Targets {
  Get-Process ListPrototype -ErrorAction SilentlyContinue | Stop-Process -Force
  Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -like '*native.ps1*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
  Start-Sleep 1
}
foreach ($t in $Targets) {
  Stop-Targets
  if ($t -like 'native-*') {
    $control = $t.Substring(7)
    Start-Process powershell -ArgumentList '-NoProfile', '-STA', '-ExecutionPolicy', 'Bypass', '-File', 'C:\vmtest\files\native.ps1', '-Control', $control
    $title = "Native reference: $control"
  } else {
    Start-Process $exe -ArgumentList '--backing', $t
    $title = 'List prototype'
  }
  Start-Sleep 7
  $steps = Join-Path $env:TEMP "steps-$t.steps"
  # Brought to the front once, as Alt+Tab would, then never again.
  @("F $title", 'w 2', "M target-$t") + (Get-Content C:\vmtest\files\scenarios.steps) | Set-Content $steps -Encoding UTF8
  $name = "$Sr-$Run-$t"
  & C:\vmtest\files\drive.ps1 -Steps $steps *> (Join-Path $out "$name.txt")
  if ($Sr -eq 'jaws') {
    & C:\vmtest\files\jh2.ps1 -Out (Join-Path $out "$name.jaws-full.txt") | Out-Null
  }
  Stop-Targets
  "$name done"
}
