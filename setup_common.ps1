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

# Session 33: progress lines for the installer (RPTTS.iss) and RPTTS's own component setup. One line per update:
#     @@ <phase>|<done bytes>|<total bytes>|<bytes per second>|<what>
# phase = download, extract, install, verify or setup; -1 = not known (the reader shows a moving bar instead of a
# percentage, and no speed or time left). Only when the output is read by a program; written straight to the output,
# so the transcript logs keep just the real messages.
$script:ProgressLines = [Console]::IsOutputRedirected
if ($ProgressLines) { $env:RPTTS_PROGRESS = "1" }     # rvc_worker\basemodels.py writes the same lines
function Send-SetupProgress([string]$phase, [int64]$done = -1, [int64]$total = -1, [int64]$speed = -1, [string]$what = "") {
    if (-not $ProgressLines) { return }
    [Console]::Out.WriteLine("@@ $phase|$done|$total|$speed|$($what -replace '\|', '/')")
    [Console]::Out.Flush()
}

# Bytes this PC has received over its network adapters (a downloader's own count isn't available from uv, so the
# installer shows what arrived while uv downloads, like Task Manager's network graph).
function Get-ReceivedBytes {
    $sum = [int64]0
    try {
        foreach ($n in [Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()) {
            if ($n.OperationalStatus -ne "Up") { continue }
            if ("$($n.NetworkInterfaceType)" -in "Loopback", "Tunnel") { continue }
            try { $sum += $n.GetIPStatistics().BytesReceived } catch { }
        }
    } catch { }
    $sum
}

function ConvertTo-ProcessArgument([string]$a) {
    # Windows' command-line quoting rules (CommandLineToArgvW), which Start-Process leaves to the caller
    if ($a -ne "" -and $a -notmatch '[\s"]') { return $a }
    $a = [regex]::Replace($a, '(\\*)"', { param($m) $m.Groups[1].Value + $m.Groups[1].Value + '\"' })
    $a = [regex]::Replace($a, '(\\+)$', { param($m) $m.Groups[1].Value + $m.Groups[1].Value })
    '"' + $a + '"'
}

# Runs a downloading tool (uv) in the same hidden console, passes its output on line by line, and sends a progress
# line twice a second: received bytes and speed while it downloads, then the install phase. Its phases are read from
# uv's own summary lines ("Resolved", "Prepared", "Installed"). Returns the exit code.
function Invoke-Watched([string]$exe, [string[]]$arguments, [string]$what, [string]$installing = "") {
    if (-not $ProgressLines) {
        & $exe @arguments | Out-Host
        return $LASTEXITCODE
    }
    if (-not $installing) { $installing = "Installing $what" }
    $out = [IO.Path]::GetTempFileName()
    $err = [IO.Path]::GetTempFileName()
    $line = ($arguments | ForEach-Object { ConvertTo-ProcessArgument $_ }) -join " "
    $p = Start-Process -FilePath $exe -ArgumentList $line -NoNewWindow -PassThru `
        -RedirectStandardOutput $out -RedirectStandardError $err
    $null = $p.Handle          # (PowerShell 5.1 loses the exit code unless the handle is read while it runs)
    $readers = @(foreach ($f in $out, $err) {
        $s = [IO.FileStream]::new($f, "Open", "Read", "ReadWrite, Delete")
        [pscustomobject]@{ Reader = [IO.StreamReader]::new($s, [Text.Encoding]::UTF8); Rest = "" }
    })
    $phase = "download"
    $start = Get-ReceivedBytes
    $samples = [Collections.Generic.List[object]]::new()
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $flush = {
        param($last)
        foreach ($r in $readers) {
            $text = $r.Rest + $r.Reader.ReadToEnd()
            $parts = $text -split "`r?`n"
            $r.Rest = if ($last) { "" } else { $parts[-1] }
            $count = if ($last) { $parts.Count } else { $parts.Count - 1 }
            for ($i = 0; $i -lt $count; $i++) {
                $l = $parts[$i].TrimEnd()
                if (-not $l) { continue }
                Write-Host $l
                if ($l -match '^(Prepared|Installed|Uninstalled|Audited|Checked) \d+') { $script:watchedPhase = "install" }
            }
        }
    }
    $script:watchedPhase = "download"
    try {
        while (-not $p.WaitForExit(500)) {
            & $flush $false
            $phase = $script:watchedPhase
            if ($phase -eq "download") {
                $now = Get-ReceivedBytes
                $t = $clock.Elapsed.TotalSeconds
                $samples.Add(@($t, $now))
                while ($samples.Count -gt 2 -and $samples[0][0] -lt $t - 5) { $samples.RemoveAt(0) }
                $speed = -1
                $span = $t - $samples[0][0]
                if ($span -ge 2) { $speed = [int64](($now - $samples[0][1]) / $span) }
                Send-SetupProgress "download" ([Math]::Max([int64]0, $now - $start)) -1 $speed "Downloading and unpacking $what"
            } else {
                Send-SetupProgress "install" -1 -1 -1 $installing
            }
        }
        $p.WaitForExit()
        & $flush $true
    } finally {
        foreach ($r in $readers) { $r.Reader.Dispose() }
        Remove-Item -LiteralPath $out, $err -Force -ErrorAction SilentlyContinue
    }
    return $p.ExitCode
}
