#!/usr/bin/env sh
# One-time setup on macOS/Linux. Requires Python 3.11+, Node 20+.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m app.seed --reset
cd "$ROOT/frontend"
npm install
echo "Setup complete. Start the API:  cd backend && .venv/bin/uvicorn app.main:app --port 8000"
echo "Start the web app:              cd frontend && npm run dev   → http://localhost:5173"
