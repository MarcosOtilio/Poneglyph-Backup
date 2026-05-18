import sys
import ctypes
import argparse
import logging
from src.ui.app import App
from src.core.startup import StartupManager

# Controle de Instância Única via Mutex do SO
_app_mutex = None

def check_single_instance():
    global _app_mutex
    mutex_name = "Local\\PoneglyphBackupUniqueInstanceMutex"
    try:
        _app_mutex = ctypes.windll.kernel32.CreateMutexW(None, True, mutex_name)
        last_error = ctypes.windll.kernel32.GetLastError()
        if last_error == 183:  # ERROR_ALREADY_EXISTS
            ctypes.windll.user32.MessageBoxW(
                0,
                "O Poneglyph Backup já está em execução no sistema.\n\nVerifique a barra de tarefas ou a bandeja do sistema (perto do relógio).",
                "Poneglyph Backup",
                0x40 | 0x0  # MB_OK | MB_ICONINFORMATION
            )
            sys.exit(0)
    except Exception as e:
        logging.warning(f"Não foi possível validar instância única: {e}")

def is_admin():
    """Valida se o processo atual possui token administrativo (UAC) atrelado no Windows."""
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except:
        return False

def main():
    # Setup Log Formatters
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
    
    # 0. Validação de Instância Única (Previnir múltiplas janelas)
    check_single_instance()
    
    # 1. Validação de Privilégio UAC Obrigatória (Security First)
    if not is_admin():
        logging.warning("Permissões de Administrador Ausentes. Tentando elevação UAC nativa...")
        try:
            if sys.argv[0].endswith('.py'):
                ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, " ".join([f'"{sys.argv[0]}"'] + sys.argv[1:]), None, 1)
            else:
                ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.argv[0], " ".join(sys.argv[1:]), None, 1)
        except Exception as e:
            ctypes.windll.user32.MessageBoxW(0, f"Falha ao solicitar privilégios de Administrador.\n{str(e)}", "Acesso Negado (UAC)", 0x10)
        sys.exit(0)

    # 2. Parse de Argumentos Ocultos (Recebendo ordens do shell:startup)
    parser = argparse.ArgumentParser(description="Poneglyph Backup Engine")
    parser.add_argument("--minimized", action="store_true", help="Inicia a aplicação furtivamente no Tray Icon.")
    parser.add_argument("--import", dest="import_file", help="Importa um perfil JSON via linha de comando silenciosamente.")
    args = parser.parse_args()

    # 3. CLI Import Logic (Instalação via Script / Silenciosa)
    if args.import_file:
        from src.config import ConfigManager
        import json
        import os
        try:
            if os.path.exists(args.import_file):
                with open(args.import_file, 'r', encoding='utf-8') as f:
                    new_conn = json.load(f)
                if isinstance(new_conn, dict):
                    if "connections" in new_conn: conns_to_import = new_conn["connections"]
                    else: conns_to_import = [new_conn]
                elif isinstance(new_conn, list): conns_to_import = new_conn
                else: raise ValueError("Formato JSON inválido.")
                
                cfg_mgr = ConfigManager()
                
                # Re-criptografa senhas portáveis com a chave Fernet desta máquina
                for c in conns_to_import:
                    if c.get("_plaintext_password"):
                        c["password"] = cfg_mgr.security.encrypt_data(c["_plaintext_password"])
                        del c["_plaintext_password"]
                
                current_cfg = cfg_mgr.current_config
                current_cfg["connections"].extend(conns_to_import)
                cfg_mgr.save_config(current_cfg)
                logging.info(f"Perfil importado com sucesso de {args.import_file}.")
                sys.exit(0)
            else:
                logging.error(f"Arquivo de importação não encontrado: {args.import_file}")
                sys.exit(1)
        except Exception as e:
            logging.error(f"Falha ao importar configurações via CLI: {e}")
            sys.exit(1)

    # 4. Garante e renova as diretrizes no Startup do OS a cada boot
    startup_mgr = StartupManager()
    startup_mgr.install_startup_shortcut()

    # 5. Provisiona silenciosamente os drivers ODBC requeridos se estiverem ausentes
    try:
        from src.core.driver_installer import ODBCDriverInstaller
        ODBCDriverInstaller.check_and_install()
    except Exception as e:
        logging.error(f"Falha critica no DriverManager: {e}")


    # 4. Inicializa o Mainloop CustomTkinter e injeta dependências no TimeDaemon
    from src.core.scheduler import ScheduleDaemon
    app = App()
    
    time_daemon = ScheduleDaemon(app.orchestrator, app.config_mgr)
    time_daemon.start_loop()
    
    if args.minimized:
        logging.info("Argumento --minimized detectado. Entrando em modo Stealth (System Tray Background).")
        app.withdraw()  # Oculta UI do usuário, mantendo processos da UI vivos para Callbacks
    
    # Prende a execução síncrona
    app.mainloop()

if __name__ == "__main__":
    main()
