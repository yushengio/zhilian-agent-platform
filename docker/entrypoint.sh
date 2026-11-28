#!/bin/sh
set -eu
python -m scripts.wait_for_mysql
python -m alembic upgrade head
WORKERS="${UVICORN_WORKERS:-2}"
exec python -m uvicorn src.main:app --host 0.0.0.0 --port 8080 --workers "$WORKERS"
