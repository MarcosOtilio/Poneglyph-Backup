import os
import sys
import logging
from pathlib import Path

class StartupManager:
    """
    Gerenciador de integração profunda com o Start-up nativo do Windows.
    Injeta o atalho .lnk da aplicação no shell:startup para boot automático,
    repassando a flag "--minimized" para impedir popup na tela do usuário.
    """
    def __init__(self):
        # A pasta especial shell:startup (Startup folder do usuário corrente)
        self.startup_folder = os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs\Startup")
        self.shortcut_path = os.path.join(self.startup_folder, "PoneglyphBackup.lnk")

    def install_startup_shortcut(self):
        """Cria ou sobrescreve dinamicamente o atalho VBS/OLE apontando para si mesmo."""
        if not getattr(sys, 'frozen', False):
            logging.info("Ambiente de Desenvolvimento detectado. Ignorando injeção no shell:startup.")
            return
            
        executable_path = sys.executable
        working_dir = str(Path(executable_path).parent)
        
        try:
            # win32com permite invocar as bibliotecas COM nativas do Windows Shell (OLE)
            import win32com.client
            shell = win32com.client.Dispatch("WScript.Shell")
            shortcut = shell.CreateShortCut(self.shortcut_path)
            
            # Parametriza o atalho
            shortcut.Targetpath = executable_path
            # Injeta a rotina oculta!
            shortcut.Arguments = "--minimized"
            shortcut.WorkingDirectory = working_dir
            shortcut.Description = "Poneglyph Backup Daemon"
            # Define ícone padrão baseado no executável
            shortcut.IconLocation = executable_path
            
            shortcut.save()
            logging.info(f"Atalho nativo OLE/Win32 persistido no Start-up do SO: {self.shortcut_path}")
            
        except Exception as e:
            logging.error(f"Falha de privilégio ao provisionar atalho (shell:startup): {e}")
