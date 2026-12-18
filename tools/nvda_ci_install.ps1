# EXPERIMENTAL (a spike): installs NVDA on a GitHub-hosted Windows runner for
# tools/nvda_speech.py, and seeds its settings so it starts with no welcome
# dialog, usage-statistics question or update check, and with the "silence"
# synth: a runner has no sound card, and NVDA's log has every utterance as
# text whatever the synth.
#
# The release is pinned, as the sr-test rig pins it (setup-rig.ps1): the
# installer's SHA-256 is checked, and its signature must be NV Access's,
# before it runs. NVDA is GPL-2.0; running it in CI needs no licence.
param(
    [string]$Url = 'https://github.com/nvaccess/nvda/releases/download/release-2026.2/nvda_2026.2.exe',
    [string]$Sha256 = 'f3f8d29974a88d687b3c4809be192219ec579c5bdabcda5aaf53635288bca824',
    [string]$Signer = 'NV Access Limited'
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$installer = Join-Path $env:RUNNER_TEMP (Split-Path $Url -Leaf)
$began = Get-Date
Invoke-WebRequest $Url -OutFile $installer
$hash = (Get-FileHash $installer -Algorithm SHA256).Hash.ToLower()
if ($hash -ne $Sha256) { throw "NVDA installer SHA-256 is $hash, not the pinned $Sha256." }
$sig = Get-AuthenticodeSignature $installer
$cn = if ($sig.SignerCertificate) { $sig.SignerCertificate.GetNameInfo([Security.Cryptography.X509Certificates.X509NameType]::SimpleName, $false) }
if ($sig.Status -ne 'Valid' -or $cn -ne $Signer) {
    throw "The installer is not validly signed by '$Signer' (status $($sig.Status), signer '$cn')."
}
$p = Start-Process $installer -ArgumentList '--install-silent' -PassThru
if (-not $p.WaitForExit(300000)) { throw 'The NVDA installer did not finish within 5 minutes.' }
$exe = Join-Path $env:ProgramFiles 'NVDA\nvda.exe'
if (-not (Test-Path $exe)) { throw "The NVDA installer exited $($p.ExitCode), but $exe isn't there." }
# The installer may start NVDA itself; the check starts its own, with a log.
Get-Process nvda* -ErrorAction SilentlyContinue | Stop-Process -Force

$dir = Join-Path $env:APPDATA 'nvda'
New-Item -ItemType Directory -Force $dir | Out-Null
$ini = @(
    'schemaVersion = 24',
    '[general]',
    "`tshowWelcomeDialogAtStartup = False",
    "`tplayStartAndExitSounds = False",
    '[update]',
    "`tautoCheck = False",
    "`tstartupNotification = False",
    "`tallowUsageStats = False",
    "`taskedAllowUsageStats = True",
    '[speech]',
    "`tsynth = silence",
    "`treportNotSupportedLanguage = off",
    '[keyboard]',
    "`tspeakTypedCharacters = 0",
    "`tspeakTypedWords = 0"
)
Set-Content (Join-Path $dir 'nvda.ini') -Value $ini -Encoding UTF8
"Installed NVDA $((Get-Item $exe).VersionInfo.ProductVersion) at $exe in $([int]((Get-Date) - $began).TotalSeconds)s; settings in $dir"
