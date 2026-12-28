@echo off
rem Vytvori bin\OctoMed.exe. Jednou predem: py -3.13 -m pip install pyinstaller
cd /d "%~dp0.."
py -3.13 -m PyInstaller --onefile --console --name OctoMed --distpath bin --workpath build --specpath build src\main.py
pause
