#!/usr/bin/env bash
cd "$(dirname "$0")"
python3 -m venv .venv 2>/dev/null; source .venv/bin/activate
pip install -q -r requirements.txt
cd backend && echo "Open http://localhost:8000" && ABHIFLOW_OPEN=1 uvicorn main:app --host 0.0.0.0 --port 8000
