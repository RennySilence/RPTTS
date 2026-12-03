<#
.SYNOPSIS
    Draws the RPTTS installer artwork into this folder: the tall picture on the Welcome / Finished pages
    (wizard-image-100.png 164x314, -200.png 328x628) and the small mark at the top right of the other pages
    (wizard-small-100.png 55x58, -200.png 110x116, see-through). Same colours and mark as the app (Midnight theme,
    rptts_ui.mark). Run it again after changing the design; RPTTS.iss uses the PNGs.
#>
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing
$here = $PSScriptRoot

function Color($hex) { [Drawing.ColorTranslator]::FromHtml($hex) }
$Bg = Color "#151C29"; $Bg2 = Color "#1D2738"; $Ink = Color "#F2F6FC"; $Hint = Color "#AABBD0"
$Accent = Color "#61E4C4"; $Dim = Color "#6F819A"

function Draw-Mark($g, [float]$x0, [float]$y0, [float]$size, $ink) {
    # five rounded waveform bars, as rptts_ui.mark draws them in the app
    $pen = [Drawing.Pen]::new($ink, [Math]::Max(2, $size * 0.115))
    $pen.StartCap = $pen.EndCap = [Drawing.Drawing2D.LineCap]::Round
    $i = 0
    foreach ($len in 0.22, 0.52, 0.82, 0.46, 0.20) {
        $x = $x0 + $size * (0.12 + 0.19 * $i)
        $g.DrawLine($pen, $x, $y0 + $size * (0.5 - $len / 2), $x, $y0 + $size * (0.5 + $len / 2))
        $i++
    }
    $pen.Dispose()
}

function Rounded([float]$x, [float]$y, [float]$w, [float]$h, [float]$r) {
    $p = [Drawing.Drawing2D.GraphicsPath]::new()
    $p.AddArc($x, $y, 2 * $r, 2 * $r, 180, 90)
    $p.AddArc($x + $w - 2 * $r, $y, 2 * $r, 2 * $r, 270, 90)
    $p.AddArc($x + $w - 2 * $r, $y + $h - 2 * $r, 2 * $r, 2 * $r, 0, 90)
    $p.AddArc($x, $y + $h - 2 * $r, 2 * $r, 2 * $r, 90, 90)
    $p.CloseFigure()
    return $p
}

function New-Canvas([int]$w, [int]$h) {
    $b = [Drawing.Bitmap]::new($w, $h, [Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [Drawing.Graphics]::FromImage($b)
    $g.SmoothingMode = "AntiAlias"
    $g.TextRenderingHint = "AntiAliasGridFit"
    $g.InterpolationMode = "HighQualityBicubic"
    return $b, $g
}

function Center-Text($g, [string]$text, $font, $color, [float]$width, [float]$y, [float]$spacing = 0) {
    $brush = [Drawing.SolidBrush]::new($color)
    if ($spacing -eq 0) {
        $size = $g.MeasureString($text, $font, [Drawing.PointF]::new(0, 0), [Drawing.StringFormat]::GenericTypographic)
        $g.DrawString($text, $font, $brush, ($width - $size.Width) / 2, $y, [Drawing.StringFormat]::GenericTypographic)
    } else {
        # letter-spaced (the BETA badge), like the app's "B E T A"
        $widths = foreach ($ch in $text.ToCharArray()) {
            $g.MeasureString([string]$ch, $font, [Drawing.PointF]::new(0, 0), [Drawing.StringFormat]::GenericTypographic).Width
        }
        $total = ($widths | Measure-Object -Sum).Sum + $spacing * ($text.Length - 1)
        $x = ($width - $total) / 2
        for ($i = 0; $i -lt $text.Length; $i++) {
            $g.DrawString([string]$text[$i], $font, $brush, $x, $y, [Drawing.StringFormat]::GenericTypographic)
            $x += $widths[$i] + $spacing
        }
    }
    $brush.Dispose()
}

function Draw-Wizard([float]$s, [string]$path) {
    $w = [int](164 * $s); $h = [int](314 * $s)
    $b, $g = New-Canvas $w $h
    $grad = [Drawing.Drawing2D.LinearGradientBrush]::new([Drawing.Point]::new(0, 0), [Drawing.Point]::new(0, $h), $Bg, $Bg2)
    $g.FillRectangle($grad, 0, 0, $w, $h)
    # a soft glow behind the mark
    $glow = [Drawing.Drawing2D.GraphicsPath]::new()
    $glow.AddEllipse([float](22 * $s), [float](40 * $s), [float](120 * $s), [float](110 * $s))
    $pg = [Drawing.Drawing2D.PathGradientBrush]::new($glow)
    $pg.CenterColor = [Drawing.Color]::FromArgb(46, $Accent)
    $pg.SurroundColors = @([Drawing.Color]::FromArgb(0, $Accent))
    $g.FillPath($pg, $glow)
    $mark = 74 * $s
    Draw-Mark $g (($w - $mark) / 2) (58 * $s) $mark $Accent
    $title = [Drawing.Font]::new("Segoe UI Semibold", [float](25 * $s), [Drawing.FontStyle]::Regular, [Drawing.GraphicsUnit]::Pixel)
    Center-Text $g "RPTTS" $title $Ink $w (150 * $s)
    $small = [Drawing.Font]::new("Segoe UI", [float](11.5 * $s), [Drawing.FontStyle]::Regular, [Drawing.GraphicsUnit]::Pixel)
    Center-Text $g "Roleplay" $small $Hint $w (186 * $s)
    Center-Text $g "Text-to-speech" $small $Hint $w (202 * $s)
    # BETA badge
    $badge = [Drawing.Font]::new("Segoe UI Semibold", [float](9 * $s), [Drawing.FontStyle]::Regular, [Drawing.GraphicsUnit]::Pixel)
    $bw = 62 * $s; $bh = 18 * $s; $bx = ($w - $bw) / 2; $by = 232 * $s
    $pen = [Drawing.Pen]::new($Accent, [float](1.2 * $s))
    $g.DrawPath($pen, (Rounded $bx $by $bw $bh (9 * $s)))
    Center-Text $g "BETA" $badge $Accent $w ($by + 3.5 * $s) (3 * $s)
    $tiny = [Drawing.Font]::new("Segoe UI", [float](9 * $s), [Drawing.FontStyle]::Regular, [Drawing.GraphicsUnit]::Pixel)
    Center-Text $g "A custom build of RTTS" $tiny $Dim $w (284 * $s)
    $b.Save($path, [Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose(); $b.Dispose()
}

function Draw-Small([float]$s, [string]$path) {
    $w = [int](55 * $s); $h = [int](58 * $s)
    $b, $g = New-Canvas $w $h
    $g.Clear([Drawing.Color]::Transparent)
    $box = 48 * $s; $x = ($w - $box) / 2; $y = ($h - $box) / 2
    $brush = [Drawing.SolidBrush]::new($Bg)
    $g.FillPath($brush, (Rounded $x $y $box $box (11 * $s)))
    Draw-Mark $g ($x + 6 * $s) ($y + 6 * $s) ($box - 12 * $s) $Accent
    $b.Save($path, [Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose(); $b.Dispose()
}

Draw-Wizard 1 "$here\wizard-image-100.png"
Draw-Wizard 2 "$here\wizard-image-200.png"
Draw-Small 1 "$here\wizard-small-100.png"
Draw-Small 2 "$here\wizard-small-200.png"
Write-Host "Done: $here\wizard-*.png"
