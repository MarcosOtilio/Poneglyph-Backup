@echo off
echo ========================================================
echo PONEGLYPH BACKUP - BUILD ALTERNATIVO (NUITKA x86/x64)
echo ========================================================
echo Verificando e Ativando Ambiente Virtual...
if not exist "venv\Scripts\activate.bat" (
    echo ERRO FATAL: Ambiente Virtual nao encontrado.
    pause
    exit /b
)
call venv\Scripts\activate.bat

echo Instalando Nuitka caso nao exista...
python -m pip install nuitka==2.1.6 zstandard-1.0.0.dev0

echo Invocando Compilador Nuitka C++...
python -m nuitka --onefile --windows-console-mode=disable --windows-icon-from-ico="poneglyph-logo.ico" --include-data-dir="src/assets=assets" --include-package=customtkinter --output-filename="PoneglyphBackup_Nuitka" "src/main.py"

echo ========================================================
echo COMPILACAO NUITKA FINALIZADA!
echo Executavel gerado em: PoneglyphBackup_Nuitka.exe
echo ========================================================
pause
