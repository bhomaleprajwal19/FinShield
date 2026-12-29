#!/usr/bin/env bash
# FinShield with the three banks as separate programs. Stop everything with Ctrl+C.
cd "$(dirname "$0")" || exit 1
if [ ! -x venv/bin/python ]; then
  echo "Run ./start.sh once first. It installs the packages."
  exit 1
fi
if [ ! -d frontend/dist ]; then
  (cd frontend && npm install && npm run build) || exit 1
fi
venv/bin/python ml/split_banks.py || exit 1

PORT="${PORT:-8000}"
FIRST="${BANK_PORT:-8011}"
pids=()
trap 'kill "${pids[@]}" 2>/dev/null' EXIT

urls=""
i=0
for bank in aurora borealis cobalt; do
  port=$((FIRST + i))
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port $port is already in use. Start with another one, for example: BANK_PORT=8021 ./start_federated.sh"
    exit 1
  fi
  venv/bin/python backend/banknode.py "$bank" --port "$port" &
  pids+=($!)
  echo "$bank runs on port $port. To switch it off: kill $!   To bring it back: venv/bin/python backend/banknode.py $bank --port $port"
  urls="$urls${urls:+,}http://127.0.0.1:$port"
  i=$((i + 1))
done

(sleep 5; [ -n "$NO_BROWSER" ] || open "http://localhost:$PORT/train/aurora" 2>/dev/null) &
echo "FinShield is starting at http://localhost:$PORT"
BANK_URLS="$urls" venv/bin/python -m uvicorn app:app --app-dir backend --port "$PORT"
