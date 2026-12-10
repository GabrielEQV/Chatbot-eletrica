@echo off
REM Gera o executavel CentralAjuda.exe (rodar numa maquina Windows com Python 3.11+ instalado)
cd /d "%~dp0"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --onefile --console --name CentralAjuda --add-data "static;static" servidor.py
if errorlevel 1 ( echo ERRO no build & pause & exit /b 1 )
rmdir /s /q pacote 2>nul
mkdir pacote\CentralAjuda
copy dist\CentralAjuda.exe pacote\CentralAjuda\
copy config.json pacote\CentralAjuda\
xcopy /e /i areas pacote\CentralAjuda\areas
xcopy /e /i conhecimento_comum pacote\CentralAjuda\conhecimento_comum
copy LEIA-ME.md pacote\CentralAjuda\
echo.
echo Pronto! Pasta gerada em: pacote\CentralAjuda
pause
