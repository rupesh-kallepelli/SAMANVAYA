# Starts the API (port 8000) in a new window and the web app (port 5173) in this one.
$root = Split-Path -Parent $PSScriptRoot
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root\backend'; .\.venv\Scripts\python -m uvicorn app.main:app --port 8000"
Set-Location "$root\frontend"
npm run dev
