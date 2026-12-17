@echo off
cd /d "%~dp0backend"
if not exist .venv python -m venv .venv
call .venv\Scripts\activate.bat
pip install -r requirements.txt || goto :err
echo.
echo  QistPro: http://127.0.0.1:8000
echo.
uvicorn app.main:app --host 127.0.0.1 --port 8000
:err
pause
