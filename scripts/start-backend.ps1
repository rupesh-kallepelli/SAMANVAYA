# Starts the SAMANVAYA API on http://localhost:8000.
# Picks up GEMINI_API_KEY from your Windows user environment if this shell doesn't have it yet.
$root = Split-Path -Parent $PSScriptRoot
if (-not $env:GEMINI_API_KEY) {
  $k = [Environment]::GetEnvironmentVariable('GEMINI_API_KEY', 'User')
  if ($k) { $env:GEMINI_API_KEY = $k }
}
Set-Location "$root\backend"
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
