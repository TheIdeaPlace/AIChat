# A one-off trial (never merged): does JAWS install, start and speak on a GitHub-hosted Windows runner?
# JAWS comes from Vispero's own download, its signature is checked before it runs, and it is started with
# no key, in its 40-minute mode. The installer is deleted afterwards and never kept as an artifact.
param([ValidateSet('install', 'start', 'speechlog', 'look')][string]$Do, [string]$SpeechLogSource)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Url = 'https://software.vfo.digital/JAWS/2027/2027.2610.428.400/69A563A5-77C2-47CE-A500-3388CFF30F91/J2027.2610.428.400-any.exe'
$jaws = 'C:\Program Files\Freedom Scientific\JAWS\2027'
$settings = "$env:APPDATA\Freedom Scientific\JAWS\2027\Settings\enu"

function Show-Windows {
    Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
    $root = [Windows.Automation.AutomationElement]::RootElement
    foreach ($w in $root.FindAll('Children', [Windows.Automation.Condition]::TrueCondition)) {
        try {
            $p = Get-Process -Id $w.Current.ProcessId -ErrorAction SilentlyContinue
            "WINDOW '$($w.Current.Name)' class=$($w.Current.ClassName) process=$($p.Name)"
            if ($p.Name -match 'jfw|FS|JAWS|Vispero|setup|install|msiexec') {
                $n = 0
                foreach ($c in $w.FindAll('Descendants', [Windows.Automation.Condition]::TrueCondition)) {
                    if ($n++ -gt 40) { break }
                    "    $($c.Current.ControlType.ProgrammaticName) '$($c.Current.Name)'$(if ($c.Current.HasKeyboardFocus) { ' FOCUSED' })"
                }
            }
        } catch { "    (gone: $($_.Exception.Message))" }
    }
    "Processes: $((Get-Process | Where-Object Name -match 'jfw|jhook|FS|JAWS|Vispero|UIAccess' | ForEach-Object { "$($_.Name)[$($_.Id)]" }) -join ', ')"
}

if ($Do -eq 'install') {
    Get-CimInstance Win32_OperatingSystem | ForEach-Object { "$($_.Caption) $($_.Version) $($_.OSArchitecture)" }
    "Sound devices: $(@(Get-CimInstance Win32_SoundDevice).Count)"
    $exe = Join-Path $env:RUNNER_TEMP 'jaws-setup.exe'
    $t = Get-Date
    Invoke-WebRequest $Url -OutFile $exe
    "Downloaded $([math]::Round((Get-Item $exe).Length / 1MB)) MB in $([int]((Get-Date) - $t).TotalSeconds)s"
    $sig = Get-AuthenticodeSignature $exe
    "Signature: $($sig.Status), $($sig.SignerCertificate.Subject)"
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Freedom Scientific|Vispero|VFO') { throw 'Not validly signed by the maker of JAWS; not run.' }
    $t = Get-Date
    $p = Start-Process $exe -ArgumentList '/Type', 'Silent' -PassThru
    $null = $p.Handle
    if (-not $p.WaitForExit(1200000)) { Show-Windows; throw 'The installer had not finished after 20 minutes.' }
    "Installer exit code $($p.ExitCode) (3010 or 1641 asks for a restart) after $([int]((Get-Date) - $t).TotalSeconds)s"
    # The launcher can hand over to another process.
    for ($i = 0; $i -lt 60 -and (Get-Process msiexec, *JAWS*setup*, FSSetup* -ErrorAction SilentlyContinue | Where-Object { $_.Id -ne $PID -and $_.SessionId -ne 0 }); $i++) { Start-Sleep 5 }
    Remove-Item $exe -Force -ErrorAction SilentlyContinue
    "jfw.exe there: $(Test-Path "$jaws\jfw.exe")"
    "Restart pending: $([bool](Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager' -Name PendingFileRenameOperations -ErrorAction SilentlyContinue)) (file renames), $(Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending') (Windows)"
    if (-not (Test-Path "$jaws\jfw.exe")) {
        Get-ChildItem 'C:\Program Files\Freedom Scientific', 'C:\Program Files\Freedom Scientific\*' -ErrorAction SilentlyContinue | ForEach-Object FullName
        Get-ChildItem "$env:TEMP", 'C:\Windows\Temp', "$env:ProgramData\Freedom Scientific" -Recurse -Include *.log -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTime -Descending | Select-Object -First 5 | ForEach-Object { "--- $($_.FullName)"; Get-Content $_.FullName -Tail 25 }
        throw 'JAWS is not installed.'
    }
    "JAWS $((Get-Item "$jaws\jfw.exe").VersionInfo.ProductVersion) installed"
}

if ($Do -eq 'start') {
    $t = Get-Date
    Start-Process "$jaws\jfw.exe"
    for ($i = 0; $i -lt 18; $i++) {
        Start-Sleep 5
        if ((Get-Process jfw -ErrorAction SilentlyContinue) -and (Test-Path $settings)) { break }
    }
    Start-Sleep 25
    "After $([int]((Get-Date) - $t).TotalSeconds)s: jfw running $([bool](Get-Process jfw -ErrorAction SilentlyContinue)), user settings there $(Test-Path $settings)"
    Show-Windows
    try {
        $api = New-Object -ComObject FreedomSci.JawsApi
        "JAWS's own API took a line to speak: $($api.SayString('trial marker one', $false))"
    } catch { "JAWS's own API: $($_.Exception.Message)" }
}

if ($Do -eq 'speechlog') {
    if (-not (Test-Path $settings)) { New-Item -ItemType Directory -Force $settings | Out-Null; 'Made the user settings folder; JAWS had not.' }
    Get-Process jfw -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Sleep 5
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $SpeechLogSource 'src\Install.ps1') -Version 2027
    if ($LASTEXITCODE) { throw 'The speech log did not install.' }
    Start-Process "$jaws\jfw.exe"
    Start-Sleep 40
    Show-Windows
    try {
        $api = New-Object -ComObject FreedomSci.JawsApi
        1..3 | ForEach-Object { $null = $api.SayString("trial marker $_", $false); Start-Sleep -Milliseconds 300 }
    } catch { "JAWS's own API: $($_.Exception.Message)" }
    Start-Sleep 4
    $log = "$env:LOCALAPPDATA\JAWS Speech Log\$(Get-Date -Format 'yyyy-MM-dd').txt"
    if (Test-Path $log) { "--- the speech log so far"; Get-Content $log -Encoding Unicode } else { 'No speech log was written.' }
}

if ($Do -eq 'look') {
    Show-Windows
    $log = "$env:LOCALAPPDATA\JAWS Speech Log\$(Get-Date -Format 'yyyy-MM-dd').txt"
    if (Test-Path $log) { "--- the whole speech log"; Get-Content $log -Encoding Unicode }
}
