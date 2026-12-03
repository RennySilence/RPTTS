<#
.SYNOPSIS
    Draws rptts.ico (the RPTTS mark: five teal waveform bars on a rounded Midnight square) into the project folder,
    at 16-256 px. The exe (build_exe.ps1), its windows and the installer (RPTTS.iss) use it. Run it again after
    changing the design; installer\make_art.ps1 draws the installer pictures in the same colours.
#>
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$out = Join-Path (Split-Path $PSScriptRoot -Parent) "rptts.ico"
$images = @()
$sizes = 16, 20, 24, 32, 40, 48, 64, 128, 256
foreach ($n in $sizes) {
    $b = [Drawing.Bitmap]::new($n, $n)
    $g = [Drawing.Graphics]::FromImage($b)
    $g.SmoothingMode = 'AntiAlias'
    $g.ScaleTransform($n / 100, $n / 100)
    $path = [Drawing.Drawing2D.GraphicsPath]::new()
    $path.AddArc(0, 0, 44, 44, 180, 90)
    $path.AddArc(56, 0, 44, 44, 270, 90)
    $path.AddArc(56, 56, 44, 44, 0, 90)
    $path.AddArc(0, 56, 44, 44, 90, 90)
    $path.CloseFigure()
    $g.FillPath([Drawing.SolidBrush]::new([Drawing.ColorTranslator]::FromHtml('#151C29')), $path)
    $pen = [Drawing.Pen]::new([Drawing.ColorTranslator]::FromHtml('#61E4C4'), 8)
    $pen.StartCap = $pen.EndCap = 'Round'
    $i = 0
    foreach ($h in 7, 17, 27, 15, 6) { $x = 24 + 13 * $i; $g.DrawLine($pen, $x, (50 - $h), $x, (50 + $h)); $i++ }
    $stream = [IO.MemoryStream]::new()
    $b.Save($stream, [Drawing.Imaging.ImageFormat]::Png)
    $images += , ($stream.ToArray())
    $stream.Dispose(); $g.Dispose(); $b.Dispose()
}
# .ico: a header, one 16-byte entry per size (256 is written as 0), then the PNG images
$writer = [IO.BinaryWriter]::new([IO.File]::Create($out))
$writer.Write([uint16]0); $writer.Write([uint16]1); $writer.Write([uint16]$sizes.Count)
$offset = 6 + 16 * $sizes.Count
for ($i = 0; $i -lt $sizes.Count; $i++) {
    $size = [byte]($sizes[$i] % 256)
    $writer.Write($size); $writer.Write($size); $writer.Write([uint16]0)
    $writer.Write([uint16]1); $writer.Write([uint16]32)
    $writer.Write([int]$images[$i].Length); $writer.Write([int]$offset)
    $offset += $images[$i].Length
}
foreach ($data in $images) { $writer.Write([byte[]]$data) }
$writer.Dispose()
Write-Host "Done: $out"
