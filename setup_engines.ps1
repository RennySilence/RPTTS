<#
.SYNOPSIS
    Sets up RPTTS's PyTorch voice engines, each in its own Python environment so their libraries can't clash
    with RTTS's, with each other or with the character voices (.venv-rvc):

        .venv-chatterbox   Chatterbox, Chatterbox Turbo, Chatterbox Nano  (Resemble AI, MIT)
        .venv-pocket       Pocket TTS                                      (Kyutai; code MIT, weights CC BY 4.0)
        .venv-qwen3tts     Qwen3-TTS 0.6B / 1.7B with faster-qwen3-tts     (Alibaba Qwen, Apache-2.0; MIT)
        .venv-translate    "Translate my speech": CTranslate2 + SentencePiece on the processor, no PyTorch
                           (OpenNMT, MIT; Google, Apache-2.0). The translation models download in RTTS.

    The voice files themselves are downloaded by RTTS the first time a voice is picked (pinned, SHA-256 checked).
    Run it again any time: finished steps are skipped. Needs setup_rvc.ps1 to have made .venv first (source copy).

.PARAMETER Engine
    chatterbox, pocket, qwen3, translate or all (default; with -Pause and no -Engine it asks which).

.PARAMETER Cpu
    Install the processor-only PyTorch for Chatterbox even if there is an NVIDIA graphics card. (Qwen3-TTS always
    needs an NVIDIA card; Pocket TTS always runs on the processor.)

.PARAMETER Installed
    For a copy installed by the RPTTS installer: uses the uv in tools\ and Pythons of its own, logs to
    setup-engines-<engine>.log, and marks each finished environment with rptts-setup.txt (the SHA-256 of this
    script and its requirements file), which RPTTS.iss compares to decide whether an update has to run it again.

.PARAMETER Pause
    Wait for Enter before closing (for a Start menu shortcut).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\setup_engines.ps1 -Engine pocket
#>
[CmdletBinding()]
param(
    [ValidateSet("all", "chatterbox", "pocket", "qwen3", "translate")][string]$Engine = "all",
    [switch]$Cpu,
    [switch]$Installed,
    [switch]$Pause
)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location $root

# What each environment gets. torch / torchaudio come from the PyTorch index that fits the graphics card; "nodeps"
# packages are installed without their dependencies (they would pull in gradio, a web UI RTTS doesn't use), then
# the pinned requirements file. Tested together on 2026-11-29 (RTX 4060 Ti, Windows 11).
$Engines = [ordered]@{
    "pocket" = @{ Venv = ".venv-pocket"; Python = "3.13"; Torch = "2.14.1"; Audio = ""; Gpu = $false
                  NoDeps = @(); Req = "requirements-pocket.txt"; Size = "about 300 MB"; Check = "pocket_tts" }
    "chatterbox" = @{ Venv = ".venv-chatterbox"; Python = "3.13"; Torch = "2.14.1"; Audio = "2.11.0"; Gpu = $true
                      # the commit's source archive, not git+https: uv needs the Git program for git URLs, which a
                      # player's PC usually doesn't have (same files as the git checkout of that commit)
                      NoDeps = @("chatterbox-tts @ https://github.com/resemble-ai/chatterbox/archive/ab55923c27757c90cfcc407baa57dc25a7d25217.zip")
                      Req = "requirements-chatterbox.txt"; Size = "about 3 GB"; Check = "chatterbox.tts_turbo" }
    "qwen3" = @{ Venv = ".venv-qwen3tts"; Python = "3.12"; Torch = "2.14.1"; Audio = "2.11.0"; Gpu = $true
                 NoDeps = @("faster-qwen3-tts==0.5.4", "qwen-tts-hf==0.1.1.post1")
                 Req = "requirements-qwen3tts.txt"; Size = "about 3 GB"; Check = "faster_qwen3_tts" }
    # RTTS Custom session 6: the translation worker (translate_worker\). No PyTorch: CTranslate2 runs the models
    # on the processor (tested together on 2026-12-02).
    "translate" = @{ Venv = ".venv-translate"; Python = "3.13"; Torch = ""; Audio = ""; Gpu = $false
                     NoDeps = @(); Req = "requirements-translate.txt"; Size = "about 40 MB"
                     Check = "ctranslate2, sentencepiece" }
}

function Step($text) { Write-Host ""; Write-Host "== $text" -ForegroundColor Cyan }
function Wait-Close { if ($Pause) { Read-Host "Press Enter to close" | Out-Null } }
function Fail($text) {
    Write-Host "[ERROR] $text" -ForegroundColor Red
    Wait-Close
    exit 1
}
if ($Pause -and -not $PSBoundParameters.ContainsKey("Engine")) {
    # the Start menu shortcut: one engine at a time, rather than all of them (several GB)
    Write-Host "Which voice engine should be set up?"
    Write-Host "  1  Chatterbox Turbo, Standard and Nano   (about 3 GB the first time)"
    Write-Host "  2  Pocket TTS                            (about 300 MB)"
    Write-Host "  3  Qwen3-TTS, NVIDIA graphics cards only (about 3 GB)"
    Write-Host "  4  Translate my speech                   (about 40 MB)"
    Write-Host "  5  All of them"
    $picked = switch ("$(Read-Host 'Type a number and press Enter')".Trim()) {
        "1" { "chatterbox" } "2" { "pocket" } "3" { "qwen3" } "4" { "translate" } "5" { "all" } default { "" }
    }
    if (-not $picked) { Write-Host "Nothing was set up."; Wait-Close; exit 0 }
    $Engine = $picked
}
if ($Installed) {
    try { Start-Transcript -Path "$root\setup-engines-$Engine.log" -Force | Out-Null } catch { }
    trap { Fail "$_ (line $($_.InvocationInfo.ScriptLineNumber))" }
}
. "$root\setup_common.ps1"

# uv: the installer's copy, else one on PATH (it can also download the exact Python each engine was tested with)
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
# what to do after a failed download
$again = if ($Installed) { "click Retry Download in RPTTS, or run the installer again" } else { "run setup_engines.ps1 again" }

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

# Which PyTorch fits this PC (same rules as setup_rvc.ps1)
Step "Graphics card"
$gpuIndex = "cpu"
$smi = $null
$smiCmd = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($smiCmd) { $smi = $smiCmd.Source }
foreach ($p in "$env:SystemRoot\System32\nvidia-smi.exe", "$env:ProgramW6432\NVIDIA Corporation\NVSMI\nvidia-smi.exe") {
    if (-not $smi -and (Test-Path $p)) { $smi = $p }
}
$cap = 0.0
if ($smi) {
    $out = & $smi --query-gpu=name,compute_cap,driver_version --format=csv,noheader 2>$null
    $line = @($out)[0]
    if ($LASTEXITCODE -eq 0 -and $line) {
        $parts = "$line".Split(",") | ForEach-Object { $_.Trim() }
        $cap = [double]::Parse($parts[1], [Globalization.CultureInfo]::InvariantCulture)
        if ($cap -ge 12.0) { $gpuIndex = "cu130" } else { $gpuIndex = "cu126" }
        Write-Host "$($parts[0]) (compute $($parts[1]), driver $($parts[2]))"
    }
}
if ($gpuIndex -eq "cpu") { Write-Host "No NVIDIA graphics card found." -ForegroundColor Yellow }

$names = if ($Engine -eq "all") { @($Engines.Keys) } else { @($Engine) }
foreach ($name in $names) {
    $e = $Engines[$name]
    $index = "cpu"
    if ($e.Gpu -and -not $Cpu) { $index = $gpuIndex }
    if ($name -eq "qwen3" -and $index -eq "cpu") {
        Write-Host "Skipping Qwen3-TTS: it needs an NVIDIA graphics card." -ForegroundColor Yellow
        continue
    }
    $torch = $e.Torch
    if ($torch) { $what = "PyTorch $torch+$index" } else { $what = "no PyTorch" }
    Step "$name environment ($($e.Venv)), $what ($($e.Size) the first time)"
    $venv = "$root\$($e.Venv)"
    Start-EnvironmentSetup $venv
    $vpy = "$venv\Scripts\python.exe"
    if (-not (Test-Path $vpy)) {
        $py = Find-Python $e.Python
        if (-not $py -and $Installed) { Fail "Couldn't download Python $($e.Python). Check your internet connection, then $again." }
        if (-not $py) { Fail "Python $($e.Python) was not found, and uv isn't there to download it. Install uv (https://docs.astral.sh/uv/) or Python $($e.Python)." }
        Write-Host "Using $py"
        Send-SetupProgress "install" -what "Creating the $name environment"
        if ($uv -and -not $Installed) { & $uv venv --python $py $venv } else { & $py -m venv $venv }
        if ($LASTEXITCODE -ne 0) { Fail "Couldn't create $venv" }
    }
    $have = ""
    if ($torch) { Send-SetupProgress "verify" -what "Checking PyTorch"; try { $have = & $vpy -I -c "import torch; print(torch.__version__)" 2>$null } catch { } }
    if (-not $torch) {
        # (no PyTorch in this environment)
    } elseif ("$have".Trim() -ne "$torch+$index") {
        $pk = @("torch==$torch+$index")
        if ($e.Audio) { $pk += "torchaudio==$($e.Audio)+$index" }
        Install-Packages $vpy ($pk + @("--index-url", "https://download.pytorch.org/whl/$index")) "PyTorch $torch+$index"
    } else {
        Write-Host "PyTorch $have is already installed."
    }
    if ($e.NoDeps.Count -gt 0) { Install-Packages $vpy (@("--no-deps") + $e.NoDeps) "$name packages" }
    Step "Downloading and installing $name packages"
    Install-Packages $vpy @("-r", "$root\$($e.Req)") "$name packages"
    Step "Checking the $name environment"
    Send-SetupProgress "verify" -what "Checking the $name environment"
    & $vpy -I -c "import $($e.Check); print('$name is ready')"
    if ($LASTEXITCODE -ne 0) { Fail "The $name environment doesn't work (see above)." }
    if ($Installed) {
        Set-Content -LiteralPath "$venv\rptts-setup.txt" -Value (Get-SetupStamp @($PSCommandPath, "$root\$($e.Req)", "$root\setup_common.ps1")) -Encoding Ascii -NoNewline
    }
    Complete-EnvironmentSetup $venv
}

if ($Installed -and $env:UV_CACHE_DIR -and (Test-Path $env:UV_CACHE_DIR)) {
    Remove-Item $env:UV_CACHE_DIR -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host ""
Write-Host "Done. Pick the voice in RPTTS; its files download the first time (several GB for some)." -ForegroundColor Green
Wait-Close
