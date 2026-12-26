# Builds Nous-Setup.exe on Windows.  Usage:  powershell -File installer\build.ps1 -Version 0.2
param([string]$Version = "0.0")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)
python -m pip install -r requirements.txt pyinstaller --quiet
$extra = @()
if (Test-Path server_url.txt) { $extra = @("--add-data", "server_url.txt;.") }
pyinstaller --noconfirm --clean --windowed --name Nous --icon ui\nous.ico --add-data "ui;ui" @extra `
  --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 `
  --hidden-import PIL.ImageTk --hidden-import tkinter `
  --collect-all pyautogui --collect-submodules anthropic nous_app.py
$iscc = "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) { choco install innosetup -y --no-progress; }
& $iscc "/DAppVersion=$Version" installer\nous.iss
Write-Host "Built release\Nous-Setup.exe"
