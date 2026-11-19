$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot

function Require-Command {
  param([string]$Name)
  if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
    throw "Error: '$Name' is not installed or not available in PATH."
  }
}

Require-Command node
Require-Command npm
Require-Command dotnet
Require-Command python

Write-Host "==> Installing frontend packages"
npm --prefix (Join-Path $Root "frontend") ci
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "==> Restoring .NET packages"
dotnet restore (Join-Path $Root "backend/TravelTime.sln")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "==> Creating the Python virtual environment"
$VenvPath = Join-Path $Root "ml/.venv"
python -m venv $VenvPath
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$Python = Join-Path $VenvPath "Scripts/python.exe"
Write-Host "==> Installing Python packages"
& $Python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $Python -m pip install -r (Join-Path $Root "ml/requirements.txt")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
Write-Host "Setup complete."
Write-Host "Python environment: ml/.venv"
