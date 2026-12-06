#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

echo "==> Installing frontend dependencies"
if [ -f frontend/package-lock.json ]; then
  npm ci --prefix frontend
else
  npm install --prefix frontend
fi

echo "==> Compiling frontend (type-check + build)"
npm run build --prefix frontend

echo "==> Starting backend on :8000 and frontend dev server on :5173"
uvicorn dl_fantasy.app:app --reload &
BACKEND_PID=$!
trap 'kill "$BACKEND_PID" 2>/dev/null || true' EXIT

npm run dev --prefix frontend