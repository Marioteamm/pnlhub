@echo off
cd /d "%~dp0"
if exist "venv\Scripts\python.exe" (
  "venv\Scripts\python.exe" -m unittest discover -s tests -p "test_*.py" -v %*
  exit /b %ERRORLEVEL%
)
echo [ERROR] venv not found. Create and install deps:
echo   python -m venv venv
echo   venv\Scripts\pip install -r requirements.txt
echo Then run this script again, or:
echo   venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v
exit /b 1
