@echo off
cd /d "%~dp0"
if not exist .venv python -m venv .venv
call .venv\Scripts\activate
pip install -q -r requirements.txt
cd backend
echo Open http://localhost:8000
set ABHIFLOW_OPEN=1
set uvicorn main:app --host 0.0.0.0 --port 8000
