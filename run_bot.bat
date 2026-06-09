@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Запуск з папки: %CD%
echo Зупини старий бот (Ctrl+C у вікні, де він уже працює), потім цей файл.
call venv\Scripts\activate.bat
python main.py
pause
