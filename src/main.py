import sys
import ctypes
import argparse
import logging
from src.ui.app import App
from src.core.startup import StartupManager

def is_admin():
    """Valida se o processo atual possui token administrativo (UAC) atrelado no Windows."""
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except:
        return False

def main():
    # Setup Log Formatters
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
    
    # 1. Validação de Privilégio UAC Obrigatória (Security First)
    if not is_admin():
        # Mesmo com --uac-admin embutido pelo PyInstaller, validamos em ambiente de código raw (dev)
        logging.critical("Permissões de Administrador Ausentes. Abortando inicialização.")
        ctypes.windll.user32.MessageBoxW(0, "O Poneglyph Backup exige elevação UAC (Administrador) para operar travas de Ransomware NTFS e chaves Fernet.\nClique com Botão Direito e vá em 'Executar como Administrador'.", "Acesso Negado (UAC)", 0x10)
        sys.exit(1)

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
