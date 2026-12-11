<#
.SYNOPSIS
    RPTTS 0.9.1: sets up Kokoro's Japanese and Mandarin readers (optional), in their own Python environment:

        .venv-languages   misaki 0.9.4 (hexgrad, Apache-2.0), the grapheme-to-phoneme library Kokoro's own pipeline
                          uses: Japanese with MeCab (fugashi) and the UniDic-lite dictionary, Mandarin with jieba and
                          pypinyin. No PyTorch and no models: dictionaries only, run on the processor by g2p_worker\.

    Kokoro's Japanese and Mandarin voices are already in its voice pack; without this environment RPTTS can't read
    those languages for them. A separate script from setup_engines.ps1, so that adding it didn't change the other
    environments' setup stamps (an update would have run their setups again). Run it again any time: finished steps
    are skipped.

.PARAMETER Installed
    For a copy installed by the RPTTS installer: uses the uv in tools\ and Pythons of its own, logs to
    setup-languages.log, and marks the finished environment with rptts-setup.txt (the SHA-256 of this script and its
    requirements file), which RPTTS.iss compares to decide whether an update has to run it again.

.PARAMETER Pause
    Wait for Enter before closing when run manually.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\setup_languages.ps1
#>
[CmdletBinding()]
param(
    [switch]$Installed,
    [switch]$Pause
)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location $root

$Venv = ".venv-languages"
$Python = "3.12"                      # misaki 0.9.4 needs Python < 3.13
$Req = "requirements-languages.txt"
$Size = "about 300 MB"                # on disk, mostly UniDic-lite's dictionary (about 70 MB to download)

function Step($text) { Write-Host ""; Write-Host "== $text" -ForegroundColor Cyan }
function Wait-Close { if ($Pause) { Read-Host "Press Enter to close" | Out-Null } }
function Fail($text) {
    Write-Host "[ERROR] $text" -ForegroundColor Red
    Wait-Close
    exit 1
}
if ($Installed) {
    try { Start-Transcript -Path "$root\setup-languages.log" -Force | Out-Null } catch { }
    trap { Fail "$_ (line $($_.InvocationInfo.ScriptLineNumber))" }
}
. "$root\setup_common.ps1"

# uv: the installer's copy, else one on PATH (it can also download the exact Python this was tested with)
$uv = $null
if ($Installed) {
    $uv = "$root\tools\uv.exe"
    if (-not (Test-Path $uv)) { Fail "$uv is missing. Run the RPTTS installer again." }
    $env:UV_PYTHON_INSTALL_DIR = "$root\python"
    $env:UV_CACHE_DIR = "$root\uv-cache"
    $env:UV_LINK_MODE = "copy"
} else {
    $uvCmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($uvCmd) { $uv = $uvCmd.Source; Write-Host "Using uv ($uv)" }
}
$again = if ($Installed) { "click Retry Download in RPTTS, or run the installer again" } else { "run setup_languages.ps1 again" }

function Find-OwnPython($version) {
    # an installer copy keeps its own Pythons; only real folders count (see setup_rvc.ps1 about uv's version links)
    Get-ChildItem "$root\python" -Directory -Filter "cpython-$version.*" -ErrorAction SilentlyContinue |
        Where-Object { -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) -and (Test-Path "$($_.FullName)\python.exe") } |
        Sort-Object Name | Select-Object -Last 1 | ForEach-Object { "$($_.FullName)\python.exe" }
}
function Remove-VersionLinks {
    # uv's "3.12"-style folder links; removing one leaves the Python it points to in place
    Get-ChildItem "$root\python" -Directory -ErrorAction SilentlyContinue |
        Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint } |
        ForEach-Object { [IO.Directory]::Delete($_.FullName) }
}
function Find-Python($version) {
    if ($Installed) {
        Remove-VersionLinks
        $found = Find-OwnPython $version
        if (-not $found) {
            $code = Invoke-Watched $uv @("python", "install", $version, "--no-bin", "--no-registry") "Python $version"
            Remove-VersionLinks
            $found = Find-OwnPython $version
            if ($found -and $code -ne 0) {
                # Inno Setup 6.7 turns on Windows' RedirectionGuard, and the programs it starts inherit it: they can't
                # follow a folder link made without administrator rights, such as the one uv makes beside the Python
                # it has just installed (os error 448). Python itself is complete, and only its real folder is used.
                Write-Host "Python $version is installed. The 'minor version link' error just above is expected when the RPTTS installer runs this, and harmless." -ForegroundColor Green
            }
        }
        return $found
    }
    try {
        $exe = & py "-$version" -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $exe) { return "$exe".Trim() }
    } catch { }
    if ($uv) {
        & $uv python install $version
        $exe = & $uv python find $version 2>$null
        if ($LASTEXITCODE -eq 0 -and $exe) { return "$exe".Trim() }
    }
    return $null
}

function Install-Packages($vpy, [string[]]$packages, $what) {
    if ($uv) {
        $code = Invoke-Watched $uv (@("pip", "install", "--python", $vpy) + $packages) $what
    } else {
        & $vpy -m pip install --disable-pip-version-check @packages
        $code = $LASTEXITCODE
    }
    if ($code -ne 0) { Fail "Installing $what failed. Check your internet connection, then $again." }
}

Step "Japanese and Mandarin readers for Kokoro ($Venv, $Size the first time)"
$venvDir = "$root\$Venv"
Start-EnvironmentSetup $venvDir
$vpy = "$venvDir\Scripts\python.exe"
if (-not (Test-Path $vpy)) {
    $py = Find-Python $Python
    if (-not $py -and $Installed) { Fail "Couldn't download Python $Python. Check your internet connection, then $again." }
    if (-not $py) { Fail "Python $Python was not found, and uv isn't there to download it. Install uv (https://docs.astral.sh/uv/) or Python $Python." }
    Write-Host "Using $py"
    Send-SetupProgress "install" -what "Creating the readers' environment"
    if ($uv -and -not $Installed) { & $uv venv --python $py $venvDir } else { & $py -m venv $venvDir }
    if ($LASTEXITCODE -ne 0) { Fail "Couldn't create $venvDir" }
}
Step "Downloading and installing the Japanese and Mandarin dictionary packages"
Install-Packages $vpy @("-r", "$root\$Req") "the Japanese and Mandarin readers"
Step "Checking the Japanese and Mandarin dictionaries"
Send-SetupProgress "verify" -what "Checking the Japanese and Mandarin dictionaries"
# (-W: jieba's first import warns about escape sequences in its own code, which is harmless but looks like an error)
& $vpy -I -W ignore::SyntaxWarning -c "from misaki.cutlet import Cutlet; from misaki.zh import ZHG2P; Cutlet()(chr(26085)); ZHG2P()(chr(20320)); print('The Japanese and Mandarin readers are ready')"
if ($LASTEXITCODE -ne 0) { Fail "The readers' environment doesn't work (see above)." }
if ($Installed) {
    Set-Content -LiteralPath "$venvDir\rptts-setup.txt" -Value (Get-SetupStamp @($PSCommandPath, "$root\$Req", "$root\setup_common.ps1")) -Encoding Ascii -NoNewline
}
Complete-EnvironmentSetup $venvDir

if ($Installed -and $env:UV_CACHE_DIR -and (Test-Path $env:UV_CACHE_DIR)) {
    Remove-Item $env:UV_CACHE_DIR -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host ""
Write-Host "Done. Pick a Japanese or Mandarin voice of Kokoro in RPTTS." -ForegroundColor Green
Wait-Close
