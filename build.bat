@echo off
rem Gera installer\Output\PoneglyphBackup_Setup.exe com as versoes 32 e 64 bits.
rem Requer Python 3.8 32-bit em venv, Python 3.8 64-bit em venv64 e Inno Setup 6.3+ no PATH.
setlocal
cd /d "%~dp0"

for /f %%v in ('venv\Scripts\python.exe -c "from src.version import APP_VERSION; print(APP_VERSION)"') do set VERSION=%%v
if "%VERSION%"=="" (echo Ambiente virtual 32-bit nao encontrado. Veja o README. & exit /b 1)
if not exist venv64\Scripts\python.exe (echo Ambiente virtual 64-bit nao encontrado. Veja o README. & exit /b 1)

call :build venv x86 || exit /b 1
call :build venv64 x64 || exit /b 1

ISCC /Q /DAppVersion=%VERSION% installer\poneglyph.iss || exit /b 1
echo Pronto: installer\Output\PoneglyphBackup_Setup.exe, versao %VERSION%
certutil -hashfile installer\Output\PoneglyphBackup_Setup.exe SHA256
exit /b 0

:build
%1\Scripts\python.exe -m pytest -q || exit /b 1
rem Pasta em vez de arquivo unico: abre mais rapido e nao executa codigo extraido em TEMP como administrador.
%1\Scripts\python.exe -m PyInstaller --noconfirm --clean --onedir --windowed --uac-admin ^
  --distpath dist\%2 --workpath build\%2 ^
  --icon "src\assets\poneglyph-logo.ico" --add-data "src\assets;assets" --collect-data customtkinter ^
  --name PoneglyphBackup src\main.py || exit /b 1
exit /b 0
