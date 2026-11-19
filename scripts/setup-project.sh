#!/usr/bin/env bash

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

require_command() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Error: '$1' is not installed or not available in PATH." >&2
    exit 1
  fi
}

require_command node
require_command npm
require_command dotnet
require_command python3

echo "==> Installing frontend packages"
npm --prefix "$ROOT/frontend" ci

echo "==> Restoring .NET packages"
dotnet restore "$ROOT/backend/TravelTime.sln"

echo "==> Creating the Python virtual environment"
python3 -m venv "$ROOT/ml/.venv"

echo "==> Installing Python packages"
"$ROOT/ml/.venv/bin/python" -m pip install --upgrade pip
"$ROOT/ml/.venv/bin/python" -m pip install -r "$ROOT/ml/requirements.txt"

echo ""
echo "Setup complete."
echo "Python environment: ml/.venv"
