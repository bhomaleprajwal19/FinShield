#!/usr/bin/env bash
# Starts FinShield and opens it in the browser. Stop it with Ctrl+C.
cd "$(dirname "$0")" || exit 1
if [ ! -x venv/bin/python ]; then
  echo "First run: installing the Python packages. This can take a few minutes."
  python3.11 -m venv venv && venv/bin/pip install -r requirements.txt || exit 1
fi
if [ ! -d frontend/dist ]; then
  (cd frontend && npm install && npm run build) || exit 1
fi
PORT="${PORT:-8000}"
(sleep 4; open "http://localhost:$PORT" 2>/dev/null || true) &
echo "FinShield is starting at http://localhost:$PORT"
exec venv/bin/python -m uvicorn app:app --app-dir backend --port "$PORT"
