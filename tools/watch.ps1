# Screenshot the primary screen once a second for N seconds (half size), for watching a play session.
param([int]$Seconds = 240)
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$dir = Join-Path (Split-Path -Parent $PSScriptRoot) "build\watch"
New-Item -ItemType Directory -Force $dir | Out-Null
for ($i = 0; $i -lt $Seconds; $i++) {
    $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
    $g = [System.Drawing.Graphics]::FromImage($bmp); $g.CopyFromScreen(0, 0, 0, 0, $bmp.Size)
    $small = New-Object System.Drawing.Bitmap $bmp, ([int]($b.Width / 2)), ([int]($b.Height / 2))
    $small.Save((Join-Path $dir ("w{0:D3}.png" -f $i)))
    $g.Dispose(); $bmp.Dispose(); $small.Dispose()
    Start-Sleep -Milliseconds 1000
}
