<#
.SYNOPSIS
    Sets up RPTTS (formerly RTTS Custom): RTTS's own Python environment (.venv), the separate RVC environment with PyTorch
    (.venv-rvc), and the two RVC base models (HuBERT and RMVPE). Run it again any time: finished steps are skipped.

.PARAMETER Cpu
    Install the processor-only PyTorch even if there is an NVIDIA graphics card.

.PARAMETER CopyModelsFrom
    A folder to copy already-downloaded RTTS voice files from (it is only read, never changed), for example the
    regular RTTS's models folder. Files that are already here are skipped.

.PARAMETER Installed
    For a copy installed by the RPTTS installer: only the character voice parts are set up (the exe holds
    RTTS itself), with the uv that setup downloaded and a Python of its own, so the PC doesn't need Python. When it
    succeeds it writes .venv-rvc\rptts-setup.txt (the SHA-256 of this script, requirements-rvc.txt and
    rvc_worker\setup_models.py), which RPTTS.iss compares to decide whether an update has to run it again.

.PARAMETER Pause
    Wait for Enter before closing (for the Start menu shortcut).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\setup_rvc.ps1 -CopyModelsFrom "C:\Users\me\Documents\RTTS\App\models"
#>
[CmdletBinding()]
param(
    [switch]$Cpu,
    [switch]$Installed,
    [switch]$Pause,
    [switch]$ComponentOnly,
    [string]$CopyModelsFrom = ""
)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location $root
$TorchVersion = "2.14.1"

function Step($text) { Write-Host ""; Write-Host "== $text" -ForegroundColor Cyan }
function Wait-Close { if ($Pause) { Read-Host "Press Enter to close" | Out-Null } }
function Fail($text) {
    Write-Host "[ERROR] $text" -ForegroundColor Red
    Wait-Close
    exit 1
}
# what to do after a failed download
$again = if ($Installed) { "click Retry Download in RPTTS, or run the installer again" } else { "run setup_rvc.ps1 again" }
if ($Installed) {
    # the installer's window closes by itself: keep a log of what happened, unexpected errors included
    try { Start-Transcript -Path "$root\setup-characters.log" -Force | Out-Null } catch { }
    trap { Fail "$_ (line $($_.InvocationInfo.ScriptLineNumber))" }
}
. "$root\setup_common.ps1"

if ($Installed) {
    # everything stays in the install folder, so uninstalling removes it
    $uv = "$root\tools\uv.exe"
    if (-not (Test-Path $uv)) { Fail "$uv is missing. Run the RPTTS installer again." }
    $env:UV_PYTHON_INSTALL_DIR = "$root\python"
    $env:UV_CACHE_DIR = "$root\uv-cache"
    $env:UV_LINK_MODE = "copy"
    Step "Python (about 30 MB the first time)"
    # uv also makes a "3.13" folder link to the Python it downloads. Programs started by the installer aren't
    # allowed to follow such links (Windows error 448), so uv reports a failure there although Python is in place.
    # Only the real folder is used, and the link is removed.
    function Find-OwnPython {
        Get-ChildItem "$root\python" -Directory -Filter "cpython-3.13.*" -ErrorAction SilentlyContinue |
            Where-Object { -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) -and (Test-Path "$($_.FullName)\python.exe") } |
            Sort-Object Name | Select-Object -Last 1 | ForEach-Object { "$($_.FullName)\python.exe" }
    }
    $py = Find-OwnPython
    if (-not $py) {
        $null = Invoke-Watched $uv @("python", "install", "3.13", "--no-bin", "--no-registry") "Python 3.13"
        $py = Find-OwnPython
    }
    if (-not $py) { Fail "Couldn't download Python. Check your internet connection, then $again." }
    Get-ChildItem "$root\python" -Directory | Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint } |
        ForEach-Object { [IO.Directory]::Delete($_.FullName) }       # removes the link, not what it points to
    Write-Host "Using $py   (a 'version link' error from uv just above is expected and harmless)"
} else {
    # 1. Python 3.10 - 3.13 with tkinter (3.13 preferred)
    Step "Finding Python"
    $py = $null
    foreach ($v in "3.13", "3.12", "3.11", "3.10") {
        try {
            $exe = & py "-$v" -c "import sys, tkinter; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe) { $py = "$exe".Trim(); break }
        } catch { }
    }
    if (-not $py) { Fail "Python 3.10-3.13 with tkinter was not found. Install Python 3.13 from python.org (keep 'tcl/tk' ticked)." }
    Write-Host "Using $py"
    $uv = $null
    $uvCmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($uvCmd) { $uv = $uvCmd.Source; Write-Host "Using uv for faster installs ($uv)" }
}

function New-Venv($path) {
    if (Test-Path "$path\Scripts\python.exe") { return }
    # installed copy: Python's own venv, which records the real folder (uv would record its link)
    Send-SetupProgress "install" -what "Creating the environment $(Split-Path -Leaf $path)"
    if ($uv -and -not $Installed) { & $uv venv --python $py $path } else { & $py -m venv $path }
    if ($LASTEXITCODE -ne 0) { Fail "Couldn't create $path" }
}
function Install-Packages($venv, [string[]]$packages, $what = "packages") {
    $vpy = "$venv\Scripts\python.exe"
    if ($uv) {
        $code = Invoke-Watched $uv (@("pip", "install", "--python", $vpy) + $packages) $what
    } else {
        & $vpy -m pip install --disable-pip-version-check @packages
        $code = $LASTEXITCODE
    }
    if ($code -ne 0) { Fail "Installing $packages failed. Check your internet connection, then $again." }
}

# 2. RTTS's own environment (an installed copy has the exe instead)
if (-not $Installed -and -not $ComponentOnly) {
    Step "RTTS environment (.venv)"
    New-Venv "$root\.venv"
    Install-Packages "$root\.venv" @("-r", "$root\requirements-app.txt")
}

# 3. Which PyTorch fits this PC
Step "Graphics card"
$index = "cpu"
if ($Cpu) {
    Write-Host "-Cpu given: character voices will run on the processor."
} else {
    $smi = $null
    $smiCmd = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if ($smiCmd) { $smi = $smiCmd.Source }
    foreach ($p in "$env:SystemRoot\System32\nvidia-smi.exe", "$env:ProgramW6432\NVIDIA Corporation\NVSMI\nvidia-smi.exe") {
        if (-not $smi -and (Test-Path $p)) { $smi = $p }
    }
    if ($smi) {
        # read all of its output first: cutting the pipeline short (Select-Object -First) can kill nvidia-smi and
        # make it look like it failed
        $out = & $smi --query-gpu=name,compute_cap,driver_version --format=csv,noheader 2>$null
        $ok = ($LASTEXITCODE -eq 0)
        $line = @($out)[0]
        if ($ok -and $line) {
            $parts = "$line".Split(",") | ForEach-Object { $_.Trim() }
            $cap = [double]::Parse($parts[1], [Globalization.CultureInfo]::InvariantCulture)
            if ($cap -ge 12.0) { $index = "cu130" } else { $index = "cu126" }      # RTX 50-series needs CUDA 13
            Write-Host "$($parts[0]) (compute $($parts[1]), driver $($parts[2])): PyTorch with $index"
        }
    }
    if ($index -eq "cpu") {
        Write-Host "No NVIDIA graphics card found: character voices will run on the processor (slower)." -ForegroundColor Yellow
    }
}

# 4. The RVC worker's environment
$size = "about 200 MB"
if ($index -ne "cpu") { $size = "about 2.5 GB" }
Step "RVC environment (.venv-rvc) with PyTorch $TorchVersion+$index ($size the first time)"
Start-EnvironmentSetup "$root\.venv-rvc"
New-Venv "$root\.venv-rvc"
$have = ""
Send-SetupProgress "verify" -what "Checking PyTorch"
try { $have = & "$root\.venv-rvc\Scripts\python.exe" -I -c "import torch; print(torch.__version__)" 2>$null } catch { }
if ("$have".Trim() -ne "$TorchVersion+$index") {
    # the exact build (e.g. 2.14.1+cu126): a plain ==2.14.1 would accept an installed +cpu build and keep it
    Install-Packages "$root\.venv-rvc" @("torch==$TorchVersion+$index", "--index-url", "https://download.pytorch.org/whl/$index") "PyTorch $TorchVersion+$index"
} else {
    Write-Host "PyTorch $have is already installed."
}
Install-Packages "$root\.venv-rvc" @("-r", "$root\requirements-rvc.txt") "character voice packages"

# 5. Base models: downloaded from the RVC project (pinned, SHA-256 checked), then saved as .safetensors
Step "RVC base models (HuBERT + RMVPE, about 370 MB the first time)"
& "$root\.venv-rvc\Scripts\python.exe" -I "$root\rvc_worker\setup_models.py" "$root\models\rvc_base"
if ($LASTEXITCODE -ne 0) { Fail "The base models couldn't be set up (see above)." }

# 6. Optional: reuse voice files from another RTTS (read only)
if ($CopyModelsFrom) {
    Step "Copying voice files from $CopyModelsFrom"
    if (-not (Test-Path $CopyModelsFrom -PathType Container)) { Fail "$CopyModelsFrom is not a folder." }
    New-Item -ItemType Directory -Force "$root\models" | Out-Null
    Get-ChildItem $CopyModelsFrom -File | Where-Object { $_.Extension -in ".onnx", ".json", ".bin", ".gguf" } | ForEach-Object {
        $dest = Join-Path "$root\models" $_.Name
        if (-not (Test-Path $dest)) { Copy-Item $_.FullName $dest; Write-Host "  copied $($_.Name)" }
    }
}

# 7. Check what the worker will run on
Step "Checking the RVC worker"
$check = "import sys; sys.path.insert(0, sys.argv[1]); from worker import pick_device; print('Character voices will run on: ' + pick_device('auto')[2])"
Send-SetupProgress "verify" -what "Checking the RVC worker"
& "$root\.venv-rvc\Scripts\python.exe" -I -c $check "$root\rvc_worker"
if ($LASTEXITCODE -ne 0) { Fail "The RVC worker couldn't start (see above)." }

Write-Host ""
if ($Installed) {
    # what RPTTS.iss SetupStamp computes: the files that decide what this environment gets
    $stamp = Get-SetupStamp @($PSCommandPath, "$root\requirements-rvc.txt", "$root\rvc_worker\setup_models.py",
                              "$root\setup_common.ps1")
    Set-Content -LiteralPath "$root\.venv-rvc\rptts-setup.txt" -Value $stamp -Encoding Ascii -NoNewline
    if (Test-Path $env:UV_CACHE_DIR) { Remove-Item $env:UV_CACHE_DIR -Recurse -Force -ErrorAction SilentlyContinue }
    Write-Host "Done. Character voices are set up." -ForegroundColor Green
} else {
    Write-Host "Done. Start RPTTS from source with:" -ForegroundColor Green
    Write-Host "  & `"$root\.venv\Scripts\pythonw.exe`" `"$root\RTTS.py`""
}
Complete-EnvironmentSetup "$root\.venv-rvc"
Wait-Close
