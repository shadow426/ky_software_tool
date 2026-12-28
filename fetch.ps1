$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$hash = "6bfd3c97135aafef8affc9af1acf34fd0e2b9ca26044506f6abd7f95b7630052"
if (!(Test-Path xpack.zip)) {
    Invoke-WebRequest https://api.github.com/repos/xpack-dev-tools/openocd-xpack/releases/assets/300674338 -Headers @{Accept="application/octet-stream"} -OutFile xpack.zip
}
if ((Get-FileHash xpack.zip).Hash -ne $hash) { throw "OpenOCD archive checksum failed" }
New-Item -Type Directory -Force tools/openocd | Out-Null
tar.exe -xf xpack.zip -C tools/openocd --strip-components 1
if ($LASTEXITCODE) { throw "OpenOCD extraction failed" }
