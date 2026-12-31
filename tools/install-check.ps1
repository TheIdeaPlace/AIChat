$ErrorActionPreference = 'Stop'
$script:bad = 0
$root = "$env:LOCALAPPDATA\TheChatPlace"
$data = "$env:APPDATA\TheChatPlace"
function Check($name, $ok, $more = '') {
  if (-not $ok) { $script:bad++ }
  Write-Host ("{0}  {1}  {2}" -f $(if ($ok) { 'PASS' } else { 'FAIL' }), $name, $more)
}
function Setup($exe) {
  $p = Start-Process $exe -ArgumentList '--silent' -PassThru
  if (-not $p.WaitForExit(180000)) { throw "$exe didn't finish" }
  Write-Host "$exe exit $($p.ExitCode)"
  Start-Sleep 5
  Get-Process TheChatPlace -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "running after setup: $($_.Path)"; $_ | Stop-Process -Force }
  Start-Sleep 2
}
function Version {
  $out = "$env:RUNNER_TEMP\smoke.json"; Remove-Item $out -ErrorAction SilentlyContinue
  $p = Start-Process "$root\current\TheChatPlace.exe" -ArgumentList '--smoke-test', $out -Wait -PassThru
  $r = Get-Content $out -Raw | ConvertFrom-Json
  "$($r.version) | $($r.build) | exit $($p.ExitCode)"
}
function Run-App {
  $p = Start-Process "$root\current\TheChatPlace.exe" -PassThru
  $title = ''
  foreach ($i in 1..40) { Start-Sleep 1; $p.Refresh(); if ($p.HasExited) { break }; $title = $p.MainWindowTitle; if ($title -and $i -gt 15) { break } }
  $alive = -not $p.HasExited
  if ($alive) { [void]$p.CloseMainWindow(); if (-not $p.WaitForExit(20000)) { Write-Host 'had to be stopped'; $p | Stop-Process -Force } }
  Start-Sleep 2
  "$alive | $title"
}
function Uninstall-Entries {
  @(Get-ChildItem HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall -ErrorAction SilentlyContinue | Get-ItemProperty | Where-Object { $_.PSChildName -eq 'TheChatPlace' -or $_.DisplayName -like '*Chat Place*' })
}
function Seed {
  New-Item -ItemType Directory -Force $data | Out-Null
  '{"version": 1, "groups": [{"name": "Kept group", "sessions": ["local_one", "local_two"]}]}' | Set-Content "$data\groups.json" -Encoding utf8NoBOM
  '{"version": 1, "prompts": [{"name": "Kept prompt", "text": "Say hello."}]}' | Set-Content "$data\prompts.json" -Encoding utf8NoBOM
  '{"session_order": "title", "express_count": 17, "announce_own": false}' | Set-Content "$data\speech.json" -Encoding utf8NoBOM
}
function Kept($when) {
  $raw = Get-Content "$data\groups.json" -Raw; Write-Host "groups.json: $($raw -replace '\s+', ' ')"
  $g = $raw | ConvertFrom-Json
  $q = Get-Content "$data\prompts.json" -Raw | ConvertFrom-Json
  $s = Get-Content "$data\speech.json" -Raw | ConvertFrom-Json
  Check "$when`: your groups are kept" ($g.groups[0].name -eq 'Kept group' -and $g.groups[0].sessions.Count -eq 2)
  Check "$when`: your prompts are kept" ($q.prompts[0].name -eq 'Kept prompt')
  Check "$when`: your settings are kept" ($s.session_order -eq 'title' -and $s.express_count -eq 17 -and $s.announce_own -eq $false)
}
function Uninstall {
  $p = Start-Process "$root\Update.exe" -ArgumentList '--uninstall', '--silent' -PassThru
  [void]$p.WaitForExit(120000); Start-Sleep 5
  Write-Host "uninstall exit $($p.ExitCode)"
}
$new = (Get-ChildItem new -Filter '*Setup.exe' -Recurse).FullName
$pkg = (Get-ChildItem new -Filter '*bld02*-full.nupkg' -Recurse).FullName
$old = (Resolve-Path old\TheChatPlace-windows-Setup.exe).Path
Write-Host "new: $new`npackage: $pkg"
$is7 = '0.7.0*bld02*exit 0'

$first = (Get-ChildItem first -Filter '*Setup.exe' -Recurse).FullName
Write-Host '== 0. bld01 installed, with Muse Code on, then bld02 over it'
Seed
Setup $first
$v = Version; Check 'bld01 is installed' ($v -like '0.7.0*bld01*exit 0') $v
$s = Get-Content "$data\speech.json" -Raw | ConvertFrom-Json
$s | Add-Member -Force muse_enabled $true; $s | Add-Member -Force codex_remember_model $true
$s | ConvertTo-Json -Depth 9 | Set-Content "$data\speech.json" -Encoding utf8NoBOM
$r = Run-App; Check 'bld01 opens' ($r -like 'True*') $r
Setup $new
$v = Version; Check 'bld02 replaced bld01' ($v -like $is7) $v
$r = Run-App; Check 'bld02 opens' ($r -like 'True*') $r
Kept 'From bld01 to bld02'
$s = Get-Content "$data\speech.json" -Raw | ConvertFrom-Json
Check 'Muse Code is still on, and the Codex choice kept' ($s.muse_enabled -eq $true -and $s.codex_remember_model -eq $true)
Uninstall
Remove-Item $data -Recurse -Force

Write-Host '== A. 0.6.9 installed, then bld02 over it, then 0.6.9 again, then bld02 again'
Seed
Setup $old
$v = Version; Check '0.6.9 is installed' ($v -like '0.6.9*') $v
$r = Run-App; Check '0.6.9 opens' ($r -like 'True*') $r
Kept 'After 0.6.9 ran'
Setup $new
$v = Version; Check 'bld02 replaced it' ($v -like $is7) $v
$r = Run-App; Check 'bld02 opens' ($r -like 'True*') $r
Kept 'After the upgrade'
$s = Get-Content "$data\speech.json" -Raw | ConvertFrom-Json
$s | Add-Member -Force muse_enabled $true; $s | Add-Member -Force codex_remember_model $true
$s | ConvertTo-Json -Depth 9 | Set-Content "$data\speech.json" -Encoding utf8NoBOM
$r = Run-App; Check 'bld02 opens with Muse Code turned on and not installed' ($r -like 'True*') $r
Kept 'With Muse Code on'
$e = Uninstall-Entries; Check 'one entry in Installed apps' ($e.Count -eq 1) (($e | ForEach-Object { "$($_.DisplayName) $($_.DisplayVersion)" }) -join '; ')
$went = $true; try { Setup $old } catch { $went = $false; Write-Host "$_"; Get-Process *ChatPlace*Setup* -ErrorAction SilentlyContinue | Stop-Process -Force }
$v = Version; Check "0.6.9's installer over bld02 puts 0.6.9 back" ($v -like '0.6.9*') $v
if ($v -notlike '0.6.9*') { Uninstall; Setup $old; $v = Version; Check 'uninstalling bld02 first, then 0.6.9 is back' ($v -like '0.6.9*') $v }
$r = Run-App; Check '0.6.9 opens on what bld02 saved' ($r -like 'True*') $r
Kept 'Back in 0.6.9'
Get-Content "$data\speech.json" -Raw | Write-Host
Setup $new
$v = Version; Check 'bld02 goes in once more' ($v -like $is7) $v
$r = Run-App; Check 'and opens' ($r -like 'True*') $r
Kept 'Back in bld02'
Uninstall
Check 'uninstalled: the app is gone' (-not (Test-Path "$root\current\TheChatPlace.exe"))
Kept 'After uninstalling'

Write-Host '== B. 0.6.9 updated in place, by its own updater'
Setup $old
$v = Version; Check '0.6.9 is installed again' ($v -like '0.6.9*') $v
New-Item -ItemType Directory -Force "$root\packages" | Out-Null
Copy-Item $pkg "$root\packages"
$p = Start-Process "$root\Update.exe" -ArgumentList 'apply', '--silent', '--norestart', '--package', "`"$root\packages\$(Split-Path $pkg -Leaf)`"" -PassThru
[void]$p.WaitForExit(180000); Start-Sleep 3
$v = Version; Check 'its updater put bld02 in' ($v -like $is7) $v
$r = Run-App; Check 'bld02 opens after the update' ($r -like 'True*') $r
Kept 'After the update'
Uninstall

Write-Host '== C. bld02 on a PC that never had it'
Remove-Item $data -Recurse -Force -ErrorAction SilentlyContinue
Setup $new
$v = Version; Check 'bld02 is installed' ($v -like $is7) $v
$r = Run-App; Check 'it opens with nothing saved before' ($r -like 'True*') $r
Uninstall
Get-Content "$env:LOCALAPPDATA\TheChatPlace\velopack.log", "$env:TEMP\velopack*.log" -Tail 25 -ErrorAction SilentlyContinue
Write-Host "FAILED: $script:bad"
if ($script:bad) { exit 1 }
