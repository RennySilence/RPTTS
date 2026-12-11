<#
.SYNOPSIS
    Builds installer_output\RPTTS-Setup-<version>.exe (RPTTS.iss) and its checksum file, .exe.sha256.

.DESCRIPTION
    The version is RPTTS_VERSION in RTTS.py. A fresh exe is built into build\installer\RPTTS (the RPTTS.exe in this
    folder is not replaced), README.html is written next to it (installer\readme_html.py), then Inno Setup 6.7 packs
    it. Run setup_rvc.ps1 once first (the exe is built with .venv).

    Packed: the exe, the workers and their setup scripts, the voices made for RPTTS (models\vocal-fx,
    chatterbox-voices, qwen3-voices, pocket-voices), the README and THIRD_PARTY_LICENSES.txt (the licences of everything in the exe,
    written by installer\third_party_licenses.py). Never packed: downloaded voice models, imported character voices
    (models\rvc_voices) or settings.

    Releasing: a GitHub release tagged v<version> on RennySilence/RPTTS with the installer attached, NOT marked as a
    pre-release (the update check reads /releases/latest, which skips pre-releases and drafts).
    Test builds: -SetupName RPTTS-Setup-<name> names the output (so a release file of the same version is never
    replaced), e.g. make_installer.ps1 -SetupName RPTTS-Setup-session35-test.
    Test-build editions: -Edition amd-experimental builds "RPTTS <version> AMD Experimental" for the AMD volunteers
    (installer_output\RPTTS-Setup-<version>-AMD-Experimental.exe): the same code and features, the edition baked into
    the exe (build_exe.ps1 -Edition), kept off the public update channel (no update check, no self-update, the
    installer's update tick hidden) and never attached to a GitHub release (the public updater skips such files).
#>
param([string]$SetupName = "", [string]$Edition = "")
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
function Fail($text) { Write-Host "[ERROR] $text" -ForegroundColor Red; exit 1 }

$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { Fail "Inno Setup 6.7 isn't installed. Install it with: winget install JRSoftware.InnoSetup" }

$src = Get-Content "$root\RTTS.py" -Raw
$version = [regex]::Match($src, '(?m)^RPTTS_VERSION\s*=\s*"([^"]+)"').Groups[1].Value
$fileVersion = [regex]::Match($src, '(?m)^RPTTS_FILE_VERSION\s*=\s*"([^"]+)"').Groups[1].Value
if ($version -notmatch '^\d+\.\d+\.\d+(?:[A-Z]| Hotfix [1-9]\d*)?$') { Fail "RPTTS_VERSION in RTTS.py is invalid (found '$version')." }
if ($fileVersion -notmatch '^\d+\.\d+\.\d+(\.\d+)?$') { Fail "RPTTS_FILE_VERSION in RTTS.py should look like 1.2.3 or 1.2.3.4 (found '$fileVersion')." }
$display = $version
$Editions = @{ "amd-experimental" = "AMD Experimental" }        # keep in step with build_exe.ps1 $Editions
if ($Edition) {
    if (-not $Editions.ContainsKey($Edition)) { Fail "Unknown -Edition '$Edition' (known: $($Editions.Keys -join ', '))." }
    $display = "$version $($Editions[$Edition])"
}
# (PowerShell names ignore case: the output's name must not be called $setupName, which IS the -SetupName parameter;
# session 35's version did that, so a build without -SetupName made RPTTS-Setup-<version>.exe.exe)
$setupFile = "RPTTS-Setup-$($display.Replace(' ', '-')).exe"
if ($SetupName) {
    if ($SetupName -notmatch '^RPTTS-Setup-[A-Za-z0-9.-]+$') { Fail "-SetupName should look like RPTTS-Setup-session35-test (found '$SetupName')." }
    $setupFile = "$SetupName.exe"
}

# what RPTTS.iss packs that isn't in git
$kernel = "$root\tts_worker\kernels\rtts_w8a16.cp312-win_amd64.pyd"
if (-not (Test-Path $kernel)) { Fail "The Qwen3-TTS int8 kernel isn't built: run tts_worker\kernels\build_kernels.py with .venv-qwen3tts." }
foreach ($d in "vocal-fx", "chatterbox-voices", "qwen3-voices", "pocket-voices") {
    if (-not (Test-Path "$root\models\$d")) { Fail "models\$d (voices made for RPTTS) is missing." }
}
# README.html needs markdown-it-py, which the voice engines' environments have
$mdpy = $null
foreach ($v in ".venv-pocket", ".venv-chatterbox", ".venv-qwen3tts") {
    $p = "$root\$v\Scripts\python.exe"
    if (-not $mdpy -and (Test-Path $p)) {
        & $p -I -c "import markdown_it" 2>$null
        if ($LASTEXITCODE -eq 0) { $mdpy = $p }
    }
}
if (-not $mdpy) { Fail "No environment with markdown-it-py was found (set up Pocket TTS with setup_engines.ps1 -Engine pocket)." }

$stage = "$root\build\installer\RPTTS"
# (Windows PowerShell drops an empty argument when it starts a program, so -Edition only when there is one)
$editionArgs = @()
if ($Edition) { $editionArgs = @("-Edition", $Edition) }
& powershell -NoProfile -ExecutionPolicy Bypass -File "$root\build_exe.ps1" -OutDir $stage @editionArgs
if ($LASTEXITCODE -ne 0) { Fail "The exe couldn't be built (see above)." }

# sounddevice brings PortAudio for every platform; the x64 exe loads only libportaudio64bit.dll. The others stay out,
# the ASIO builds above all (they include Steinberg's ASIO SDK, under its own licence).
Get-ChildItem "$stage\_internal\_sounddevice_data\portaudio-binaries" -File |
    Where-Object { $_.Name -notin "libportaudio64bit.dll", "README.md" } | Remove-Item -Force

foreach ($old in "$stage\docs", "$stage\README.html") { if (Test-Path $old) { Remove-Item $old -Recurse -Force } }
& $mdpy -I "$root\installer\readme_html.py" "$root\README.md" $stage
if ($LASTEXITCODE -ne 0) { Fail "README.html couldn't be written (see above)." }

# the licences of everything packed into the exe; stops if a packed library has no licence text
& "$root\.venv\Scripts\python.exe" -I "$root\installer\third_party_licenses.py" $stage "$root\THIRD_PARTY_LICENSES.txt"
if ($LASTEXITCODE -ne 0) { Fail "THIRD_PARTY_LICENSES.txt couldn't be written (see above)." }

$editionDefine = @()
if ($Edition) { $editionDefine = @("/DEdition=$Edition") }
& $iscc "/DAppVer=$fileVersion" "/DAppDisplay=$display" @editionDefine "/DSetupName=$([IO.Path]::GetFileNameWithoutExtension($setupFile))" "/DExeDir=$stage" "$root\RPTTS.iss"
if ($LASTEXITCODE -ne 0) { Fail "Inno Setup failed (see above)." }

# The updater checks the SHA-256 GitHub lists for the uploaded file; this one is for the release notes / players
$setup = "$root\installer_output\$setupFile"
$hash = (Get-FileHash -Algorithm SHA256 $setup).Hash.ToLower()
[IO.File]::WriteAllText("$setup.sha256", "$hash  $setupFile`n", [Text.UTF8Encoding]::new($false))

Write-Host ""
Write-Host "Done: $setup" -ForegroundColor Green
Write-Host "SHA-256: $hash"
if ($Edition) {
    Write-Host "This is a test build (RPTTS $display): publish it only as a GitHub PRE-release (never Latest, never on a regular release)."
    exit 0
}
$release = [regex]::Match($src, '(?m)^RPTTS_RELEASE\s*=\s*"([^"]+)"').Groups[1].Value
Write-Host "To release it: a GitHub release tagged v$release on RennySilence/RPTTS with this file attached."
Write-Host "Don't mark it as a pre-release: RPTTS's update check only sees the latest full release."
