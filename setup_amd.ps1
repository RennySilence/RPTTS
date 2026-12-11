<#
.SYNOPSIS
    RPTTS session 39 (experimental): the AMD builds of RPTTS's voice engines, each in its own Python environment so
    nothing can clash with the NVIDIA builds or with RPTTS itself:

        .venv-directml         Kokoro Faster / Best on the graphics card: onnxruntime's DirectML build
                               (any DirectX 12 card; made for AMD Radeon cards)
        .venv-rvc-rocm         character voices (RVC) with PyTorch for ROCm
        .venv-chatterbox-rocm  Chatterbox Turbo, Standard and Nano with PyTorch for ROCm
        .venv-qwen3tts-rocm    Qwen3-TTS with PyTorch for ROCm (int8: PyTorch's slower path, no AMD kernel yet)

    PyTorch for ROCm comes from AMD's package index (ROCm Core SDK 10.2.0: torch 2.15.0+rocm10.2.0 with the device
    package for the card's architecture, about 1.7 GB the first time); everything else comes from PyPI with the same
    pins as the NVIDIA builds (requirements-<engine>.txt). AMD lists these cards for PyTorch on Windows: Radeon
    RX 9070 / 9060 / 9050 (gfx1201 / gfx1200), RX 7900 / 7800 / 7700 / 7600 (gfx1100 / gfx1101 / gfx1102) and the
    Radeon PRO cards of those families, plus Ryzen AI integrated graphics (gfx1103, gfx1150-gfx1153). It needs a
    recent AMD Software: Adrenalin Edition driver (26.11.2 is the one AMD tested ROCm 10.2.0 with).

    Several engines given together (-Engine rvc,chatterbox) are installed in one run that stores the ROCm runtime's
    files once: they are hard links between the environments (plain files: no folder links).

.PARAMETER Engine
    kokoro, rvc, chatterbox, qwen3, or several of them separated by commas. With -Pause and no -Engine it asks.

.PARAMETER Arch
    The card's architecture (gfx target, e.g. gfx1200). Default: found from the graphics card's name or PCI id, with
    the same table as rptts_gpu.py and RPTTS.iss. Give it to set up for a card that isn't recognised.

.PARAMETER Installed
    For a copy installed by the RPTTS installer: the uv in tools\, Pythons of its own in python\, a log in
    setup-amd-<engine>.log, and each finished environment marked with rptts-setup.txt (the SHA-256s of this script,
    the engine's requirements file, requirements-amd.txt for the ROCm ones, rvc_worker\setup_models.py for the
    character voices, then setup_common.ps1), which RPTTS.iss compares to decide whether an update runs it again.

.PARAMETER DryRun
    Show what would be installed, change nothing (tests).

.PARAMETER Pause
    Wait for Enter before closing (for a Start menu shortcut).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\setup_amd.ps1 -Engine chatterbox,rvc
#>
[CmdletBinding()]
param(
    [string]$Engine = "",
    [string]$Arch = "",
    [switch]$Installed,
    [switch]$DryRun,
    [switch]$Pause
)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location $root

$RocmVersion = "10.2.0"
$TorchVersion = "2.15.0"
$AudioVersion = "2.11.0.3"
$AmdIndex = "https://stable.repo.amd.com/rocm/whl-next/"
$Engines = [ordered]@{
    "kokoro" = @{ Venv = ".venv-directml"; Python = "3.13"; Rocm = $false; Audio = $false; NoDeps = @()
                  Req = "requirements-directml.txt"; Name = "Kokoro on the graphics card (DirectML)"
                  Size = "about 60 MB" }
    "rvc" = @{ Venv = ".venv-rvc-rocm"; Python = "3.13"; Rocm = $true; Audio = $false; NoDeps = @()
               Req = "requirements-rvc.txt"; Name = "Character voices for AMD"; Size = "about 1.8 GB" }
    "chatterbox" = @{ Venv = ".venv-chatterbox-rocm"; Python = "3.13"; Rocm = $true; Audio = $true
                      # the same commit's source archive as setup_engines.ps1 (no Git program needed)
                      NoDeps = @("chatterbox-tts @ https://github.com/resemble-ai/chatterbox/archive/ab55923c27757c90cfcc407baa57dc25a7d25217.zip")
                      Req = "requirements-chatterbox.txt"; Name = "Chatterbox for AMD"; Size = "about 2 GB" }
    "qwen3" = @{ Venv = ".venv-qwen3tts-rocm"; Python = "3.12"; Rocm = $true; Audio = $true
                 NoDeps = @("faster-qwen3-tts==0.5.4", "qwen-tts-hf==0.1.1.post1")
                 Req = "requirements-qwen3tts.txt"; Name = "Qwen3-TTS for AMD"; Size = "about 1.9 GB" }
}
# AMD's Windows PyTorch architectures; names as AMD's driver reports them, first match wins (keep in step with
# rptts_gpu.py AMD_NAMES / AMD_DEVICE_IDS and RPTTS.iss AmdRocmName)
$ArchNames = @(
    @("\bRX\s*9070|\bR9700\b", "gfx1201"),
    @("\bRX\s*9060|\bRX\s*9050|\bR9600", "gfx1200"),
    @("\bRX\s*7[67]00S\b|\bRX\s*7600M|\bRX\s*7600\b|\bRX\s*7600\s*XT|\bRX\s*7650|\bPRO\s*W7[56]00\b", "gfx1102"),
    @("\bRX\s*7900|\bPRO\s*W7900|\bPRO\s*W7800", "gfx1100"),
    @("\bRX\s*7800|\bRX\s*7700|\bPRO\s*W7700|\bPRO\s*V710", "gfx1101"),
    @("\b(780M|760M|740M)\b", "gfx1103"),
    @("\b(890M|880M)\b", "gfx1150"),
    @("\b80[56]0S\b", "gfx1151"),
    @("\b(860M|840M|820M)\b", "gfx1152")
)
$ArchIds = @{ "7550" = "gfx1201"; "7551" = "gfx1201"; "7590" = "gfx1200"; "744C" = "gfx1100"; "747E" = "gfx1101"
              "7480" = "gfx1102" }
$Supported = @("gfx1200", "gfx1201", "gfx1100", "gfx1101", "gfx1102", "gfx1103", "gfx1150", "gfx1151", "gfx1152",
               "gfx1153")

function Step($text) { Write-Host ""; Write-Host "== $text" -ForegroundColor Cyan }
function Wait-Close { if ($Pause) { Read-Host "Press Enter to close" | Out-Null } }
function Fail($text) {
    Write-Host "[ERROR] $text" -ForegroundColor Red
    Wait-Close
    exit 1
}

function Get-CardArch([string]$name, [string]$pnp) {
    foreach ($row in $ArchNames) { if ($name -match $row[0]) { return $row[1] } }
    if ($pnp -match "VEN_1002&DEV_([0-9A-Fa-f]{4})") {
        $id = $Matches[1].ToUpper()
        if ($ArchIds.ContainsKey($id)) { return $ArchIds[$id] }
    }
    return ""
}
function Find-AmdCard {
    # the AMD card AMD's PyTorch supports (a Radeon card before a Ryzen's integrated graphics), else any AMD card
    $cards = @()
    try { $cards = @(Get-CimInstance Win32_VideoController -ErrorAction Stop) } catch { }
    $found = @()
    foreach ($c in $cards) {
        $pnp = "$($c.PNPDeviceID)"
        if ($pnp -notmatch "VEN_1002" -and "$($c.Name)" -notmatch "Radeon|AMD") { continue }
        $a = Get-CardArch "$($c.Name)" $pnp
        $rank = if ($a -and $a -notin @("gfx1103", "gfx1150", "gfx1151", "gfx1152", "gfx1153")) { 2 } elseif ($a) { 1 } else { 0 }
        $found += [pscustomobject]@{ Name = "$($c.Name)"; Arch = $a; Rank = $rank; Driver = "$($c.DriverVersion)" }
    }
    return $found | Sort-Object Rank -Descending | Select-Object -First 1
}
function Get-AdrenalinVersion([string]$name) {
    # AMD Software's version ("26.11.2") from the card's display class key (read only), "" if not there
    $class = "HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    foreach ($k in @(Get-ChildItem $class -ErrorAction SilentlyContinue | Where-Object { $_.PSChildName -match '^\d+$' })) {
        $p = Get-ItemProperty $k.PSPath -ErrorAction SilentlyContinue
        if ($p -and "$($p.DriverDesc)" -eq $name -and $p.RadeonSoftwareVersion) { return "$($p.RadeonSoftwareVersion)" }
    }
    return ""
}

if ($Pause -and -not $Engine) {
    Write-Host "Which AMD build should be set up? (experimental)"
    Write-Host "  1  Kokoro on the graphics card (DirectML, about 60 MB)"
    Write-Host "  2  Character voices for AMD    (about 1.8 GB the first time)"
    Write-Host "  3  Chatterbox for AMD          (about 2 GB)"
    Write-Host "  4  Qwen3-TTS for AMD           (about 1.9 GB)"
    Write-Host "  5  All of them                 (about 2.5 GB together: the ROCm runtime is shared)"
    $Engine = switch ("$(Read-Host 'Type a number and press Enter')".Trim()) {
        "1" { "kokoro" } "2" { "rvc" } "3" { "chatterbox" } "4" { "qwen3" } "5" { "kokoro,rvc,chatterbox,qwen3" } default { "" }
    }
    if (-not $Engine) { Write-Host "Nothing was set up."; Wait-Close; exit 0 }
}
$names = @("$Engine".Split(",") | ForEach-Object { $_.Trim().ToLower() } | Where-Object { $_ })
if ($names.Count -eq 0) { Fail "Say which engine to set up: -Engine kokoro, rvc, chatterbox or qwen3." }
foreach ($n in $names) { if (-not $Engines.Contains($n)) { Fail "Unknown engine '$n': use kokoro, rvc, chatterbox or qwen3." } }
$logName = ($names -join "-")
if ($Installed -and -not $DryRun) {
    try { Start-Transcript -Path "$root\setup-amd-$logName.log" -Force | Out-Null } catch { }
    trap { Fail "$_ (line $($_.InvocationInfo.ScriptLineNumber))" }
}
. "$root\setup_common.ps1"

# The card
Step "Graphics card"
$card = Find-AmdCard
$needRocm = @($names | Where-Object { $Engines[$_].Rocm }).Count -gt 0
if ($card) {
    Write-Host "$($card.Name) (driver $($card.Driver)$(if ($card.Arch) { ", $($card.Arch)" }))"
    # AMD tested ROCm 10.2.0 with Adrenalin 26.11.2: an older one is worth updating first (a warning, not a stop)
    $adrenalin = Get-AdrenalinVersion $card.Name
    if ($adrenalin -match '^(\d+)\.(\d+)(?:\.(\d+))?') {
        $have = [version]("{0}.{1}.{2}" -f $Matches[1], $Matches[2], $(if ($Matches[3]) { $Matches[3] } else { 0 }))
        if ($have -lt [version]"26.11.2") {
            Write-Host ("AMD Software: Adrenalin Edition $adrenalin is older than 26.11.2, the driver AMD tested this " +
                        "PyTorch with: update it from amd.com if the AMD builds fail.") -ForegroundColor Yellow
        } else {
            Write-Host "AMD Software: Adrenalin Edition $adrenalin"
        }
    }
} else {
    Write-Host "No AMD graphics card found." -ForegroundColor Yellow
}
if (-not $Arch -and $card) { $Arch = $card.Arch }
$Arch = "$Arch".Trim().ToLower()
if ($needRocm) {
    if (-not $Arch) {
        Fail ("No AMD Radeon card that AMD's PyTorch for Windows supports was found (Radeon RX 9000 or RX 7000 " +
              "series). If yours is one, give its architecture: -Arch gfx1200 (RX 9060), gfx1201 (RX 9070), gfx1100 " +
              "(RX 7900), gfx1101 (RX 7800 / 7700), gfx1102 (RX 7600).")
    }
    if ($Arch -notin $Supported) {
        Write-Host "$Arch isn't on AMD's list for PyTorch on Windows: trying anyway (-Arch was given)." -ForegroundColor Yellow
    }
    Write-Host "PyTorch $TorchVersion for ROCm $RocmVersion with the device package for $Arch"
}

# uv: the installer's copy, else one on PATH
$uv = $null
if ($Installed) {
    $uv = "$root\tools\uv.exe"
    if (-not (Test-Path $uv) -and -not $DryRun) { Fail "$uv is missing. Run the RPTTS installer again." }
    $env:UV_PYTHON_INSTALL_DIR = "$root\python"
    $env:UV_CACHE_DIR = "$root\uv-cache"
} else {
    $uvCmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($uvCmd) { $uv = $uvCmd.Source; Write-Host "Using uv ($uv)" }
}
# hard links from uv's cache: the environments set up in this run share the ROCm runtime's files (about 3 GB each
# otherwise); deleting the cache afterwards keeps every environment's files
$env:UV_LINK_MODE = "hardlink"
$again = if ($Installed) { "click Install again in RPTTS (Settings > Models and Languages), or run the installer again" } else { "run setup_amd.ps1 again" }

function Find-OwnPython($version) {
    # an installer copy keeps its own Pythons; only real folders count (see setup_rvc.ps1 about uv's version links)
    Get-ChildItem "$root\python" -Directory -Filter "cpython-$version.*" -ErrorAction SilentlyContinue |
        Where-Object { -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) -and (Test-Path "$($_.FullName)\python.exe") } |
        Sort-Object Name | Select-Object -Last 1 | ForEach-Object { "$($_.FullName)\python.exe" }
}
function Remove-VersionLinks {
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
                # RedirectionGuard (inherited from the installer): uv can't follow the version link it makes beside
                # the Python it installed (os error 448); Python itself is complete and only its real folder is used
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
    if ($DryRun) { Write-Host "  would install ($what): $($packages -join ' ')"; return }
    if ($uv) {
        $code = Invoke-Watched $uv (@("pip", "install", "--python", $vpy) + $packages) $what
    } else {
        & $vpy -m pip install --disable-pip-version-check @packages
        $code = $LASTEXITCODE
    }
    if ($code -ne 0) { Fail "Installing $what failed. Check your internet connection, then $again." }
}
function Remove-Packages($vpy, [string[]]$packages) {
    if ($DryRun) { Write-Host "  would remove: $($packages -join ' ')"; return }
    if ($uv) { & $uv pip uninstall --python $vpy @packages 2>$null | Out-Null }
    else { & $vpy -m pip uninstall -y @packages 2>$null | Out-Null }
}

$rocmIndexArgs = @("--index-url", "https://pypi.org/simple", "--extra-index-url", $AmdIndex)
if ($uv) { $rocmIndexArgs += @("--index-strategy", "unsafe-best-match") }   # (uv tries the extra index first)

foreach ($name in $names) {
    $e = $Engines[$name]
    Step "$($e.Name) ($($e.Venv), $($e.Size) the first time)"
    $venv = "$root\$($e.Venv)"
    $vpy = "$venv\Scripts\python.exe"
    if (-not $DryRun) { Start-EnvironmentSetup $venv }
    if (-not (Test-Path $vpy)) {
        if ($DryRun) {
            Write-Host "  would create $venv with Python $($e.Python)"
        } else {
            $py = Find-Python $e.Python
            if (-not $py -and $Installed) { Fail "Couldn't download Python $($e.Python). Check your internet connection, then $again." }
            if (-not $py) { Fail "Python $($e.Python) was not found, and uv isn't there to download it. Install uv (https://docs.astral.sh/uv/) or Python $($e.Python)." }
            Write-Host "Using $py"
            Send-SetupProgress "install" -what "Creating the $($e.Venv) environment"
            # Python's own venv records the real Python folder (see setup_engines.ps1)
            if ($uv -and -not $Installed) { & $uv venv --python $py $venv } else { & $py -m venv $venv }
            if ($LASTEXITCODE -ne 0) { Fail "Couldn't create $venv" }
        }
    }
    if ($e.Rocm) {
        $want = "$TorchVersion+rocm$RocmVersion"
        $have = ""
        $haveArch = ""
        if (Test-Path $vpy) {
            Send-SetupProgress "verify" -what "Checking PyTorch"
            try { $have = & $vpy -I -c "import torch; print(torch.__version__)" 2>$null } catch { }
            if (Test-Path "$venv\rptts-amd-arch.txt") { $haveArch = "$(Get-Content -LiteralPath "$venv\rptts-amd-arch.txt" -Raw)".Trim() }
        }
        if ($haveArch -and $haveArch -ne $Arch) {
            # set up for another card before: its device packages go, this card's come
            Write-Host "This environment was set up for $haveArch; now $Arch."
            Remove-Packages $vpy @("amd-torch-device-$haveArch", "rocm-sdk-device-$haveArch")
            $have = ""
        }
        if ("$have".Trim() -ne $want) {
            $pk = @("torch[device-$Arch]==$want")
            if ($e.Audio) { $pk += "torchaudio==$AudioVersion+rocm$RocmVersion" }
            Install-Packages $vpy ($pk + @("-c", "$root\requirements-amd.txt") + $rocmIndexArgs) "PyTorch $want for $Arch"
        } else {
            Write-Host "PyTorch $have for $Arch is already installed."
        }
        if (-not $DryRun) { Set-Content -LiteralPath "$venv\rptts-amd-arch.txt" -Value $Arch -Encoding Ascii -NoNewline }
    }
    if ($e.NoDeps.Count -gt 0) { Install-Packages $vpy (@("--no-deps") + $e.NoDeps) "$name packages" }
    Install-Packages $vpy @("-r", "$root\$($e.Req)") "$name packages"
    if ($name -eq "rvc") {
        Step "RVC base models (HuBERT + RMVPE, about 370 MB the first time; shared with the NVIDIA build)"
        if ($DryRun) { Write-Host "  would run rvc_worker\setup_models.py" }
        else {
            & $vpy -I "$root\rvc_worker\setup_models.py" "$root\models\rvc_base"
            if ($LASTEXITCODE -ne 0) { Fail "The base models couldn't be set up (see above)." }
        }
    }
    if ($DryRun) { continue }
    Step "Checking $($e.Name)"
    Send-SetupProgress "verify" -what "Checking $($e.Name)"
    $check = switch ($name) {
        "kokoro" { "import onnxruntime as o; p = o.get_available_providers(); assert 'DmlExecutionProvider' in p, p; print('DirectML is ready (onnxruntime ' + o.__version__ + ')')" }
        "chatterbox" { "import chatterbox.tts_turbo, torch; print('Chatterbox is ready; PyTorch ' + torch.__version__ + ', card: ' + (torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'none found'))" }
        "qwen3" { "import faster_qwen3_tts, torch; print('Qwen3-TTS is ready; PyTorch ' + torch.__version__ + ', card: ' + (torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'none found'))" }
        "rvc" { "import sys; sys.path.insert(0, sys.argv[1]); from worker import pick_device; print('Character voices will run on: ' + pick_device('auto')[2])" }
    }
    $env:RPTTS_BACKEND = if ($e.Rocm) { "rocm" } else { "" }
    if ($name -eq "rvc") { & $vpy -I -c $check "$root\rvc_worker" } else { & $vpy -I -c $check }
    $code = $LASTEXITCODE
    $env:RPTTS_BACKEND = ""
    if ($code -ne 0) { Fail "$($e.Name) doesn't work (see above)." }
    if ($Installed) {
        $files = @($PSCommandPath, "$root\$($e.Req)")
        if ($e.Rocm) { $files += "$root\requirements-amd.txt" }
        if ($name -eq "rvc") { $files += "$root\rvc_worker\setup_models.py" }
        $files += "$root\setup_common.ps1"
        Set-Content -LiteralPath "$venv\rptts-setup.txt" -Value (Get-SetupStamp $files) -Encoding Ascii -NoNewline
    }
    Complete-EnvironmentSetup $venv
}

if ($Installed -and -not $DryRun -and $env:UV_CACHE_DIR -and (Test-Path $env:UV_CACHE_DIR)) {
    Remove-Item $env:UV_CACHE_DIR -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host ""
if ($DryRun) { Write-Host "Dry run: nothing was changed." -ForegroundColor Green }
else { Write-Host "Done. Turn on Settings > General > Experimental > Use my AMD graphics card in RPTTS (on by default)." -ForegroundColor Green }
Wait-Close
