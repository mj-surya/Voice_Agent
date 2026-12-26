#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
echo "Auralink - local development"
command -v python3 >/dev/null || { echo "Python 3.11+ is required"; exit 1; }
command -v npm >/dev/null || { echo "Node.js 20+ is required"; exit 1; }

PYTHON_PACKAGES="${XDG_CACHE_HOME:-$HOME/.cache}/auralink/python-packages"
mkdir -p "$PYTHON_PACKAGES"
cd backend
python3 -m pip install -q --target "$PYTHON_PACKAGES" -r requirements-dev.txt
export PYTHONPATH="$PYTHON_PACKAGES:$PWD${PYTHONPATH:+:$PYTHONPATH}"
[ -f .env ] || { cp .env.example .env; echo "Created backend/.env - add platform service keys privately."; }
python3 -m app.cli migrate
python3 -m app.cli seed-demo || true
python3 -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 &
API_PID=$!
cd ../frontend
[ -d node_modules ] || npm ci --no-audit --no-fund
trap 'kill "$API_PID" 2>/dev/null || true' EXIT
echo "App: http://localhost:5173   API docs: http://localhost:8000/docs"
echo "Create a platform admin: (cd backend && python3 -m app.cli create-admin)"
npm run dev
