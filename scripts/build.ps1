<#
.SYNOPSIS
    Build the standalone Windows application into dist\Dialed.
#>
param([switch]$SkipTests)

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$venv = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $venv)) { throw "Run '.\scripts\dev.ps1 setup' first." }
Push-Location $root
try {
    if (-not $SkipTests) {
        & $venv -m pytest
        if ($LASTEXITCODE) { throw "Unit tests failed." }
    }
    & $venv scripts\make_icon.py
    if ($LASTEXITCODE) { throw "Icon generation failed." }
    & $venv -m PyInstaller --noconfirm --clean --log-level WARN scripts\dialed.spec
    if ($LASTEXITCODE) { throw "PyInstaller failed." }
    $size = (Get-ChildItem dist\Dialed -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
    "Built dist\Dialed\Dialed.exe ({0:N0} MB unpacked)" -f $size
}
finally {
    Pop-Location
}
