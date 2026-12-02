# One-time setup on Windows (PowerShell). Requires Python 3.11+, Node 20+, and uv (or pip).
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location "$root\backend"
if (Get-Command uv -ErrorAction SilentlyContinue) {
  uv venv .venv -p 3.11
  uv pip install -p .venv -r requirements.txt
} else {
  python -m venv .venv
  .\.venv\Scripts\pip install -r requirements.txt
}
.\.venv\Scripts\python -m app.seed --reset
Set-Location "$root\frontend"
npm install
Write-Host "`nSetup complete. Run scripts\start.ps1, then open http://localhost:5173"
