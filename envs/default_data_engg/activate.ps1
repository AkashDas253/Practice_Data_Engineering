
# Activate the existing Data Engineering virtual environment.

$ErrorActionPreference = "Stop"

$ProjectDir = $PSScriptRoot
$VenvDir = Join-Path $ProjectDir "venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$ActivateScript = Join-Path $VenvDir "Scripts\Activate.ps1"

# Validate the project-local mise configuration.
$MiseConfig = @(
    (Join-Path $ProjectDir "mise.toml"),
    (Join-Path $ProjectDir ".mise.toml")
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $MiseConfig) {
    throw "ERROR: Project mise.toml not found in $ProjectDir"
}

# Validate the existing virtual environment.
if (-not (Test-Path $VenvPython) -or
    -not (Test-Path $ActivateScript)) {
    throw "ERROR: Existing virtual environment not found or incomplete: $VenvDir"
}

# Resolve the configured Python through mise.
Push-Location $ProjectDir
try {
    mise exec -- python --version
    if ($LASTEXITCODE -ne 0) {
        throw "ERROR: Could not resolve Python through the project mise configuration."
    }
}
finally {
    Pop-Location
}

# Activate in the current PowerShell session.
. $ActivateScript

# Verify the active interpreter.
python -c "import sys; print('Python:', sys.version); print('Executable:', sys.executable)"
if ($LASTEXITCODE -ne 0) {
    throw "ERROR: Python verification failed."
}

Write-Host ""
Write-Host "Data Engineering environment activated."
Write-Host "VIRTUAL_ENV: $env:VIRTUAL_ENV"
Write-Host "Working directory: $PWD"
