#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  echo "Starting KisanVaani microservices via Docker Compose..."
  docker compose up --build
else
  echo "Docker daemon not running; starting KisanVaani Gateway locally on http://127.0.0.1:8000 ..."
  PYTHONPATH="$(pwd)" uvicorn gateway.app:app --host 0.0.0.0 --port 8000
fi
