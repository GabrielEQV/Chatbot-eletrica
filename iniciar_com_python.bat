@echo off
REM Alternativa sem .exe: roda direto com Python instalado no servidor
cd /d "%~dp0"
python -m pip install -q -r requirements.txt
python servidor.py
pause
