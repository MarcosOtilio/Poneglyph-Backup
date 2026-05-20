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

def parse_value(val_str):
    import json
    try:
        return json.loads(val_str)
    except json.JSONDecodeError:
        if val_str.lower() == "true":
            return True
        if val_str.lower() == "false":
            return False
        return val_str

def set_nested_value(d, key_path, value, security_mgr=None):
    keys = key_path.split(".")
    for key in keys[:-1]:
        if key not in d or not isinstance(d[key], dict):
            d[key] = {}
        d = d[key]
    
    # Criptografa senha se for a chave alvo
    if keys[-1] == "password" and security_mgr:
        value = security_mgr.encrypt_data(value)
        
    d[keys[-1]] = value

def process_cli_config_changes(args, cfg_mgr):
    import json
    import os
    import sys
    
    modified = False
    current_cfg = cfg_mgr.current_config
    
    # 1. Lógica de Importação de Perfil
    if hasattr(args, 'import_file') and args.import_file:
        if os.path.exists(args.import_file):
            with open(args.import_file, 'r', encoding='utf-8') as f:
                new_conn = json.load(f)
            if isinstance(new_conn, dict):
                if "connections" in new_conn: conns_to_import = new_conn["connections"]
                else: conns_to_import = [new_conn]
            elif isinstance(new_conn, list): conns_to_import = new_conn
            else: raise ValueError("Formato JSON inválido.")
            
            for c in conns_to_import:
                if c.get("_plaintext_password"):
                    c["password"] = cfg_mgr.security.encrypt_data(c["_plaintext_password"])
                    del c["_plaintext_password"]
            
            current_cfg["connections"].extend(conns_to_import)
            modified = True
            logging.info(f"Perfil importado com sucesso de {args.import_file}.")
        else:
            logging.error(f"Arquivo de importação não encontrado: {args.import_file}")
            sys.exit(1)
            
    # 2. Lógica de Alterações Globais
    if hasattr(args, 'set_global') and args.set_global:
        for item in args.set_global:
            if "=" not in item:
                logging.error(f"Formato inválido para --set-global: '{item}'. Deve ser chave=valor.")
                sys.exit(1)
            key_path, val_str = item.split("=", 1)
            parsed_val = parse_value(val_str)
            set_nested_value(current_cfg, key_path, parsed_val)
            modified = True
            logging.info(f"Configuração global alterada: {key_path} = {parsed_val}")
            
    # 3. Lógica de Alterações de Conexões Específicas
    if hasattr(args, 'set_conn') and args.set_conn:
        for conn_name, kv_str in args.set_conn:
            if "=" not in kv_str:
                logging.error(f"Formato de chave=valor inválido para --set-conn: '{kv_str}'.")
                sys.exit(1)
            key_path, val_str = kv_str.split("=", 1)
            
            conn = None
            for c in current_cfg.get("connections", []):
                if c.get("name") == conn_name:
                    conn = c
                    break
            
            if not conn:
                logging.error(f"Conexão '{conn_name}' não encontrada para alteração.")
                sys.exit(1)
                
            parsed_val = parse_value(val_str)
            set_nested_value(conn, key_path, parsed_val, cfg_mgr.security)
            modified = True
            log_val = "******" if key_path.split(".")[-1] == "password" else parsed_val
            logging.info(f"Conexão '{conn_name}' alterada: {key_path} = {log_val}")
            
    if modified:
        cfg_mgr.save_config(current_cfg)
        logging.info("Configurações salvas e aplicadas via CLI.")
        sys.exit(0)

def main():
    # Setup Log Formatters
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
    
    # 1. Parse de Argumentos Ocultos (Recebendo ordens do shell:startup)
    parser = argparse.ArgumentParser(description="Poneglyph Backup Engine")
    parser.add_argument("--minimized", action="store_true", help="Inicia a aplicação furtivamente no Tray Icon.")
    parser.add_argument("--import", dest="import_file", help="Importa um perfil JSON via linha de comando silenciosamente.")
    parser.add_argument("--set-global", action="append", help="Define uma configuração global no formato chave=valor. Ex: theme=Dark.")
    parser.add_argument("--set-conn", nargs=2, action="append", metavar=("CONN_NAME", "KEY=VALUE"), help="Define uma configuração de conexão no formato NOME chave=valor.")
    args = parser.parse_args()

    # Valida instância única apenas se não for uma chamada de configuração via CLI
    is_cli_config_action = bool(args.import_file or args.set_global or args.set_conn)
    if not is_cli_config_action:
        # 0. Validação de Instância Única (Previnir múltiplas janelas da GUI)
        check_single_instance()
        
    # 2. Validação de Privilégio UAC Obrigatória (Security First)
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

    # 3. Execução de Alterações de Configuração via CLI
    from src.config import ConfigManager
    cfg_mgr = ConfigManager()
    process_cli_config_changes(args, cfg_mgr)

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
