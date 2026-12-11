# Start the game, then play a script of key presses with screenshots, for testing.
#
#   powershell -File tools/drive.ps1 -Steps "wait:15,key:{ENTER},shot:a,key:z,wait:3,shot:b"
#
# Steps: wait:<seconds>, key:<SendKeys text>, mouse:<dx>:<dy>:<n> | mouse:click, shot:<name> (build\drive_<name>.png).
# Keyboard map: Enter=Start, z/x/c/v=A/B/X/Y, arrows=D-pad. -Keep leaves the game running.
param([string]$Steps, [switch]$Keep, [switch]$Attach, [string]$Page = "")
Set-Location (Split-Path -Parent $PSScriptRoot)
$env:RECOMP_EXT_VMA="1"; $env:RECOMP_AC97_READY="1"; $env:RECOMP_PB_EXEC="1"; $env:RECOMP_VBLANK="paced"
$env:RECOMP_PB_WALK="dma"; $env:RECOMP_GUEST_CPUS="2"; $env:RECOMP_HEAP_RECLAIM="1"; $env:RECOMP_DISPATCH_GATE="1"
$env:RECOMP_FB_WINDOW="1"; $env:RECOMP_USB="1"; $env:RECOMP_KEYBOARD="1"; $env:RECOMP_D3D_PRESENT="1"
$env:RECOMP_LOG="play_log.txt"; $env:RECOMP_APU_MIXDOWN_ALL="1"
if ($Page) { $env:RECOMP_RELAUNCH_PAGE = $Page } else { Remove-Item env:RECOMP_RELAUNCH_PAGE -ErrorAction SilentlyContinue }
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type @"
using System.Runtime.InteropServices;
public static class Win32Mouse { [DllImport("user32.dll")] public static extern void mouse_event(int f, int dx, int dy, int d, int e);
  [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, int flags, int extra); }
"@
$ws = New-Object -ComObject WScript.Shell
if ($Attach) { $p = Get-Process uc_recomp | Select-Object -First 1; $Keep = $true } else {
Get-Process uc_recomp -ErrorAction SilentlyContinue | Stop-Process -Force
Remove-Item play_log.txt -ErrorAction SilentlyContinue
$p = Start-Process build\game\uc_recomp.exe -PassThru }
foreach ($s in $Steps.Split(",")) {
    $kind, $arg = $s.Split(":", 2)
    switch ($kind) {
        "wait" { Start-Sleep -Milliseconds ([int]([double]$arg * 1000)) }
        "key"  {
            $g = Get-Process uc_recomp -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($g) { $ws.AppActivate($g.Id) | Out-Null; Start-Sleep -Milliseconds 250 }
            [System.Windows.Forms.SendKeys]::SendWait($arg); Start-Sleep -Milliseconds 400
        }
        "down" { $vk = if ($arg.Length -eq 1) { [byte][char]$arg.ToUpper() } else { [byte][Convert]::ToInt32($arg,16) }; [Win32Mouse]::keybd_event($vk,0,0,0) }
        "up"   { $vk = if ($arg.Length -eq 1) { [byte][char]$arg.ToUpper() } else { [byte][Convert]::ToInt32($arg,16) }; [Win32Mouse]::keybd_event($vk,0,2,0) }
        "hold" {
            # hold:<letter or hex vk>:<ms>  e.g. hold:W:1000
            $g = Get-Process uc_recomp -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($g) { $ws.AppActivate($g.Id) | Out-Null; Start-Sleep -Milliseconds 150 }
            $h = $arg.Split(":"); $vk = if ($h[0].Length -eq 1) { [byte][char]$h[0].ToUpper() } else { [byte][Convert]::ToInt32($h[0],16) }
            [Win32Mouse]::keybd_event($vk,0,0,0); Start-Sleep -Milliseconds ([int]$h[1]); [Win32Mouse]::keybd_event($vk,0,2,0)
        }
        "mouse" {
            # mouse:<dx>:<dy>:<times> relative moves (raw input), or mouse:click
            $g = Get-Process uc_recomp -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($g) { $ws.AppActivate($g.Id) | Out-Null; Start-Sleep -Milliseconds 150 }
            if ($arg -eq "rclick") { [Win32Mouse]::mouse_event(8,0,0,0,0); Start-Sleep -Milliseconds 300; [Win32Mouse]::mouse_event(16,0,0,0,0) }
            elseif ($arg -eq "click") { [Win32Mouse]::mouse_event(2,0,0,0,0); Start-Sleep -Milliseconds 120; [Win32Mouse]::mouse_event(4,0,0,0,0) }
            else { $m = $arg.Split(":"); for ($k=0; $k -lt [int]$m[2]; $k++) { [Win32Mouse]::mouse_event(1,[int]$m[0],[int]$m[1],0,0); Start-Sleep -Milliseconds 16 } }
        }
        "shot" {
            $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
            $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
            $gr = [System.Drawing.Graphics]::FromImage($bmp); $gr.CopyFromScreen(0, 0, 0, 0, $bmp.Size)
            $bmp.Save("$PWD\build\drive_$arg.png")
        }
    }
}
if (-not $Keep) { Get-Process uc_recomp -ErrorAction SilentlyContinue | Stop-Process -Force }
Select-String -Path play_log.txt -Pattern "CRASH|in sub_|EXIT|relaunching|fence 0x" | Select-Object -Last 6 | ForEach-Object { $_.Line }
