# Each setup changes environments and can use the same Python and uv cache. Hold this handle until process exit.
try {
    $setupLock = [IO.File]::Open((Join-Path $root "rptts-setup.lock"), "OpenOrCreate", "Write", "None")
} catch [IO.IOException] {
    if (($_.Exception.HResult -band 0xffff) -eq 32) {
        Fail "Another RPTTS component installation is in progress. Wait for it to finish, then retry."
    }
    throw
}

# Use Windows' native certificate verifier for the pinned uv used by the installer.
if ($Installed) { $env:UV_SYSTEM_CERTS = "true" }
$env:UV_NO_PROGRESS = "1"
$env:PYTHONUNBUFFERED = "1"

function Start-EnvironmentSetup($path) {
    [IO.File]::WriteAllText("$path.rptts-setup.pending", "Setup in progress")
}
function Complete-EnvironmentSetup($path) {
    Remove-Item -LiteralPath "$path.rptts-setup.pending" -Force
}

function Get-SetupStamp([string[]]$files) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        ($files | ForEach-Object {
            $stream = [IO.File]::OpenRead($_)
            try { [BitConverter]::ToString($sha.ComputeHash($stream)).Replace("-", "").ToLowerInvariant() }
            finally { $stream.Dispose() }
        }) -join " "
    } finally {
        $sha.Dispose()
    }
}
