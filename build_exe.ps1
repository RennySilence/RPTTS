<#
.SYNOPSIS
    Builds RPTTS.exe and _internal into this folder, then runs the self-test.

.DESCRIPTION
    The exe holds RTTS itself. Character voices still use this folder's .venv-rvc, rvc_worker and models, so the
    exe has to stay in this folder (make a shortcut to it to start it from elsewhere). Run setup_rvc.ps1 first.
    Run this again after changing the code. Your voices, profiles and settings are not touched.

.PARAMETER OutDir
    Put the exe and _internal in this folder instead, without the self-test (make_installer.ps1 uses this, so
    the exe you run here isn't replaced).

    The exe's version (Properties > Details) is RPTTS_VERSION in RTTS.py, written into build\rptts-version.txt.

.PARAMETER Edition
    A test build's edition, baked into the exe as _internal\rptts-edition.json (RTTS.py read_edition): its name
    follows the version everywhere, and "amd-experimental" is kept off the public update channel. Only
    make_installer.ps1 -Edition uses it; without it the exe is the public build.
#>
param([string]$OutDir = "", [string]$Edition = "")
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location $root
function Step($text) { Write-Host ""; Write-Host "== $text" -ForegroundColor Cyan }
function Fail($text) { Write-Host "[ERROR] $text" -ForegroundColor Red; exit 1 }

$py = "$root\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) { Fail "Run setup_rvc.ps1 first." }
if (-not $OutDir -and (Get-Process -Name "RPTTS" -ErrorAction SilentlyContinue)) { Fail "Close RPTTS first." }
& $py -I -c "import truststore"
if ($LASTEXITCODE -ne 0) { Fail "Install requirements-app.txt into .venv before building RPTTS." }

# The version shown in the exe's Properties: RPTTS_VERSION from RTTS.py (flags 0x2 = pre-release, while it's a beta)
$src = Get-Content "$root\RTTS.py" -Raw
$version = [regex]::Match($src, '(?m)^RPTTS_VERSION\s*=\s*"([^"]+)"').Groups[1].Value
$fileVersion = [regex]::Match($src, '(?m)^RPTTS_FILE_VERSION\s*=\s*"([^"]+)"').Groups[1].Value
if ($version -notmatch '^\d+\.\d+\.\d+(?:[A-Z]| Hotfix [1-9]\d*)?$') { Fail "RPTTS_VERSION in RTTS.py is invalid (found '$version')." }
if ($fileVersion -notmatch '^\d+\.\d+\.\d+(\.\d+)?$') { Fail "RPTTS_FILE_VERSION in RTTS.py should look like 1.2.3 or 1.2.3.4 (found '$fileVersion')." }
$nums = (@($fileVersion.Split(".")) + "0", "0")[0..3] -join ", "
# test-build editions: id -> the name shown after the version, whether the build may update itself, and its own data
# folder in %APPDATA% (session 41: it installs beside the public RPTTS; keep in step with RPTTS.iss EditionData)
$Editions = @{ "amd-experimental" = @{ Name = "AMD Experimental"; Updates = $false; Data = "RPTTS-AMD" } }
$editionData = @()
$shown = $version
if ($Edition) {
    if (-not $Editions.ContainsKey($Edition)) { Fail "Unknown -Edition '$Edition' (known: $($Editions.Keys -join ', '))." }
    if (-not $OutDir) { Fail "-Edition is for make_installer.ps1 (it needs -OutDir, so this folder's RPTTS.exe stays the public build)." }
    $ed = $Editions[$Edition]
    $shown = "$version $($ed.Name)"
    $editionDir = "$root\build\edition"
    New-Item -ItemType Directory -Force $editionDir | Out-Null
    $json = '{"id": "' + $Edition + '", "name": "' + $ed.Name + '", "updates": ' + $(if ($ed.Updates) { "true" } else { "false" }) + ', "data": "' + $ed.Data + '"}'
    [IO.File]::WriteAllText("$editionDir\rptts-edition.json", $json, [Text.UTF8Encoding]::new($false))
    $editionData = @("--add-data", "$editionDir\rptts-edition.json;.")
}
$versionFile = "$root\build\rptts-version.txt"
New-Item -ItemType Directory -Force "$root\build" | Out-Null
$versionInfo = @"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($nums), prodvers=($nums), mask=0x3f, flags=0x2,
                    OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'RennySilence'),
      StringStruct('FileDescription', 'RPTTS - Roleplay Text-to-speech'),
      StringStruct('FileVersion', '$shown Beta'),
      StringStruct('InternalName', 'RPTTS'),
      StringStruct('LegalCopyright', 'Copyright (c) 2026 RTTS contributors and RennySilence (MIT licence)'),
      StringStruct('OriginalFilename', 'RPTTS.exe'),
      StringStruct('ProductName', 'RPTTS'),
      StringStruct('ProductVersion', '$shown Beta'),
      StringStruct('Comments', 'A custom build of RTTS: https://github.com/RennySilence/RPTTS')
    ])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ])
"@
# UTF-8 without a byte order mark: PyInstaller evaluates the file as Python
[IO.File]::WriteAllText($versionFile, $versionInfo, [Text.UTF8Encoding]::new($false))

Step "PyInstaller"
& $py -I -c "import PyInstaller, sys; sys.exit(not PyInstaller.__version__.startswith('6.'))"
if ($LASTEXITCODE -ne 0) {
    $uv = Get-Command uv -ErrorAction SilentlyContinue
    if ($uv) { & $uv.Source pip install --python $py "pyinstaller==6.*" }
    else { & $py -m pip install --disable-pip-version-check "pyinstaller==6.*" }
    if ($LASTEXITCODE -ne 0) { Fail "Couldn't install PyInstaller." }
}

# the data files of the voice engine libraries (only those that are installed)
$collect = @()
foreach ($m in "kokoro_onnx", "espeakng_loader", "phonemizer", "onnxruntime", "language_tags", "colorlog") {
    & $py -I -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('$m') else 1)"
    if ($LASTEXITCODE -eq 0) { $collect += "--collect-all", $m }
}

Step "Building (a few minutes)"
$work = "$root\build\exe"
# PyInstaller logs to stderr, which Windows PowerShell would otherwise treat as a failure
$ErrorActionPreference = "Continue"
& $py -m PyInstaller --noconfirm --clean --onedir --windowed --name RPTTS --log-level WARN `
    --version-file $versionFile `
    --icon "$root\rptts.ico" --add-data "$root\rptts.ico;." --add-data "$root\assets\fonts;assets\fonts" `
    --add-data "$root\LICENSE;." @editionData `
    --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 @collect `
    --distpath "$work\dist" --workpath "$work\work" --specpath "$work" "$root\RTTS.py"
$code = $LASTEXITCODE
$ErrorActionPreference = "Stop"
$built = "$work\dist\RPTTS"
if ($code -ne 0 -or -not (Test-Path "$built\RPTTS.exe")) { Fail "The build failed (see above)." }

$dest = $root
if ($OutDir) { $dest = $OutDir; New-Item -ItemType Directory -Force $dest | Out-Null }
Step "Copying the exe into $dest"
if (Test-Path "$dest\_internal") { Remove-Item "$dest\_internal" -Recurse -Force }
Copy-Item "$built\_internal" "$dest\_internal" -Recurse
Copy-Item "$built\RPTTS.exe" "$dest\RPTTS.exe" -Force
Remove-Item $work -Recurse -Force
if ($OutDir) { exit 0 }

Step "Self-test (no sound is played)"
$scratch = Join-Path $env:TEMP ("rptts-test-" + [guid]::NewGuid())
New-Item -ItemType Directory $scratch | Out-Null
$report = Join-Path $scratch "self-test.json"
$previous = $env:APPDATA
try {
    $env:APPDATA = $scratch
    $p = Start-Process "$root\RPTTS.exe" -ArgumentList "--self-test", "`"$report`"" -WindowStyle Hidden -PassThru -Wait
} finally { $env:APPDATA = $previous }
if (-not (Test-Path $report)) { Fail "No self-test report was written." }
if (Test-Path $report) { Get-Content $report }
if ($p.ExitCode -ne 0) { Fail "The exe was built, but its self-test failed (see above)." }

Write-Host ""
Write-Host "Done: $root\RPTTS.exe" -ForegroundColor Green
