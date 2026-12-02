<#
.SYNOPSIS
    Set up and run the development environment.
.EXAMPLE
    .\scripts\dev.ps1 setup -Python C:\path\to\python.exe
    .\scripts\dev.ps1 run
    .\scripts\dev.ps1 check      # lint, formatting and unit tests
    .\scripts\dev.ps1 live       # live desktop tests: overlays will appear for a few minutes
#>
param(
    [ValidateSet("setup", "run", "check", "live")]
    [string]$Task = "run",
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$venv = Join-Path $root ".venv\Scripts\python.exe"
Push-Location $root
try {
    if ($Task -eq "setup") {
        if (-not (Test-Path $venv)) { & $Python -m venv .venv }
        & $venv -m pip install --upgrade pip
        & $venv -m pip install -e ".[dev]"
        exit $LASTEXITCODE
    }
    if (-not (Test-Path $venv)) { throw "Run '.\scripts\dev.ps1 setup' first." }
    switch ($Task) {
        "run" { & $venv -m deep_focus --verbose --settings }
        "check" {
            & $venv -m ruff check .
            if ($LASTEXITCODE) { exit $LASTEXITCODE }
            & $venv -m ruff format --check .
            if ($LASTEXITCODE) { exit $LASTEXITCODE }
            & $venv -m pytest
        }
        "live" { & $venv -m pytest tests/integration -v -rs }
    }
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
