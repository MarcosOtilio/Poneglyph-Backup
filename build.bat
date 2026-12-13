@echo off
rem Gera installer\Output\PoneglyphBackup_Setup.exe. Requer Python 3.8 32-bit em venv e Inno Setup 6 no PATH.
setlocal
cd /d "%~dp0"

for /f %%v in ('venv\Scripts\python.exe -c "from src.version import APP_VERSION; print(APP_VERSION)"') do set VERSION=%%v
if "%VERSION%"=="" (echo Ambiente virtual nao encontrado. Veja o README. & exit /b 1)

venv\Scripts\python.exe -m pytest -q || exit /b 1

rem Pasta em vez de arquivo unico: abre mais rapido e nao executa codigo extraido em TEMP como administrador.
venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onedir --windowed --uac-admin ^
  --icon "src\assets\poneglyph-logo.ico" --add-data "src\assets;assets" --collect-data customtkinter ^
  --name PoneglyphBackup src\main.py || exit /b 1

ISCC /Q /DAppVersion=%VERSION% installer\poneglyph.iss || exit /b 1
echo Pronto: installer\Output\PoneglyphBackup_Setup.exe, versao %VERSION%
certutil -hashfile installer\Output\PoneglyphBackup_Setup.exe SHA256
