$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$python = ".venv\Scripts\python.exe"
if (!(Test-Path tools/openocd/bin/openocd.exe)) { & "$PSScriptRoot\fetch.ps1" }
& $python -m PyInstaller --clean --noconfirm --windowed --onefile --name KYStudio-Windows-x64 --add-data "tools/openocd:tools/openocd" --hidden-import serial.urlhandler.protocol_loop --hidden-import ftd2xx._ftd2xx main.py
if ($LASTEXITCODE) { throw "PyInstaller failed" }
