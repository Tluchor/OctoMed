@echo off
rem Zalozni spusteni bez .exe, potrebuje nainstalovany Python 3.10 nebo novejsi.
cd /d "%~dp0.."
where py >nul 2>nul
if errorlevel 1 (python src\main.py) else (py -3 src\main.py)
pause
