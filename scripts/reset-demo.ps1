# Wipes the local SQLite demo database and uploaded files, then re-seeds fictional data.
# Stop the API server first (SQLite file is locked while it runs on Windows).
$root = Split-Path -Parent $PSScriptRoot
Set-Location "$root\backend"
.\.venv\Scripts\python -m app.seed --reset
