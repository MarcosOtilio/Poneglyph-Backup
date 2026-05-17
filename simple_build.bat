@echo off
echo ========================================================
echo PONEGLYPH BACKUP - SISTEMA DE BUILD E DISTRIBUICAO (x86)
echo ========================================================
echo Verificando e Ativando Ambiente Virtual...
if not exist "venv\Scripts\activate.bat" (
    echo ERRO FATAL: Ambiente Virtual nao encontrado.
    pause
    exit /b
)
call venv\Scripts\activate.bat

echo Invocando PyInstaller (OneFile Mode)...
".\venv\Scripts\pyinstaller.exe" --noconfirm --onefile --windowed --uac-admin --icon="poneglyph-logo.ico" --add-data "src/assets;assets" --collect-all customtkinter --name "PoneglyphBackup" "src/main.py"

exit    
