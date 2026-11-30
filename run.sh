#!/bin/sh
cd "$(dirname "$0")"
. venv/bin/activate 2>/dev/null
exec python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000
