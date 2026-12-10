<#
.SYNOPSIS
    Build ScreenRecorder Pro standalone Windows executable (PyInstaller) and Setup installer (Inno Setup).
#>
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }

$ffmpegCmd = Get-Command ffmpeg -ErrorAction Stop
$ffmpegPath = $ffmpegCmd.Source
Write-Host "[1/4] Using FFmpeg: $ffmpegPath"

Write-Host "[2/4] Cleaning previous build artifacts..."
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue "build", "dist", "installer\output"

Write-Host "[3/4] Running PyInstaller..."
& $py -m PyInstaller `
    --noconfirm `
    --clean `
    --onedir `
    --windowed `
    --name "ScreenRecorderPro" `
    --icon "assets\app.ico" `
    --collect-all "soundcard" `
    --collect-all "sounddevice" `
    --hidden-import "PyQt6.QtMultimedia" `
    --hidden-import "PyQt6.QtMultimediaWidgets" `
    "main.py"

$binDir = Join-Path $PSScriptRoot "dist\ScreenRecorderPro\bin"
New-Item -ItemType Directory -Force -Path $binDir | Out-Null
Copy-Item -Path $ffmpegPath -Destination (Join-Path $binDir "ffmpeg.exe") -Force

Write-Host "[4/4] Compiling Inno Setup installer..."
$iscc = Get-ChildItem `
    "$env:LOCALAPPDATA\Programs\Inno Setup*", `
    "C:\Program Files (x86)\Inno Setup*", `
    "C:\Program Files\Inno Setup*" `
    -Filter "ISCC.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1

if (-not $iscc) {
    throw "ISCC.exe (Inno Setup) not found! Please install Inno Setup first."
}

& $iscc.FullName (Join-Path $PSScriptRoot "installer\ScreenRecorderPro.iss")
Write-Host "[DONE] Installer created in installer\output\"
