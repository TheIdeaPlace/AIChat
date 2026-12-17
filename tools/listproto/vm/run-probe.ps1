# Drives probe.steps on the prototype already launched (vmtest launch brings it to the front; the
# control's log is on through the user's LISTPROTO_LOG variable), then prints the report and the log.
$log = 'C:\vmtest\rec\control.log'
$steps = Join-Path $env:TEMP 'probe-run.steps'
@('g List prototype') + (Get-Content C:\vmtest\files\probe.steps) | Set-Content $steps -Encoding UTF8
& C:\vmtest\files\drive.ps1 -Steps $steps 2>&1 | Where-Object { $_ -match 'MARK|ran |VOID|said' }
'===== control log'
Get-Content $log -ErrorAction SilentlyContinue
Get-Process ListPrototype -ErrorAction SilentlyContinue | Stop-Process -Force
