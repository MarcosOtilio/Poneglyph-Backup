import argparse
import ctypes
import logging
import os
import sys
from pathlib import Path

from src.core.startup import StartupManager


_app_mutex = None


def _resolve_log_dir():
    candidates = [
        os.environ.get("PROGRAMDATA"),
        os.environ.get("LOCALAPPDATA"),
        str(Path(sys.executable).resolve().parent),
    ]
    for candidate in candidates:
        if candidate:
            return Path(candidate) / "PoneglyphBackup" / "logs"
    return Path.home() / "PoneglyphBackup" / "logs"


def configure_logging():
    handlers = []
    try:
        log_dir = _resolve_log_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_dir / "poneglyph.log", encoding="utf-8"))
    except Exception:
        pass

    handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
        handlers=handlers,
        force=True,
    )


def check_single_instance(silent=False):
    global _app_mutex
    mutex_name = "Local\\PoneglyphBackupUniqueInstanceMutex"
    try:
        _app_mutex = ctypes.windll.kernel32.CreateMutexW(None, True, mutex_name)
        last_error = ctypes.windll.kernel32.GetLastError()
        if last_error == 183:  # ERROR_ALREADY_EXISTS
            if not silent:
                ctypes.windll.user32.MessageBoxW(
                    0,
                    "O Poneglyph Backup ja esta em execucao no sistema.\n\nVerifique a barra de tarefas ou a bandeja do sistema.",
                    "Poneglyph Backup",
                    0x40 | 0x0,
                )
            logging.info("Instancia duplicada detectada. Encerrando processo secundario.")
            sys.exit(0)
    except Exception as exc:
        logging.warning("Nao foi possivel validar instancia unica: %s", exc)


def is_admin():
    """Valida se o processo atual possui token administrativo (UAC)."""
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except Exception:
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

    if keys[-1] == "password" and security_mgr:
        value = security_mgr.encrypt_data(value)

    d[keys[-1]] = value


def process_cli_config_changes(args, cfg_mgr):
    import json

    modified = False
    current_cfg = cfg_mgr.current_config

    if hasattr(args, "import_file") and args.import_file:
        if os.path.exists(args.import_file):
            with open(args.import_file, "r", encoding="utf-8") as fp:
                new_conn = json.load(fp)
            if isinstance(new_conn, dict):
                conns_to_import = new_conn["connections"] if "connections" in new_conn else [new_conn]
            elif isinstance(new_conn, list):
                conns_to_import = new_conn
            else:
                raise ValueError("Formato JSON invalido.")

            for conn in conns_to_import:
                if conn.get("_plaintext_password"):
                    conn["password"] = cfg_mgr.security.encrypt_data(conn["_plaintext_password"])
                    del conn["_plaintext_password"]

            current_cfg["connections"].extend(conns_to_import)
            modified = True
            logging.info("Perfil importado com sucesso de %s.", args.import_file)
        else:
            logging.error("Arquivo de importacao nao encontrado: %s", args.import_file)
            sys.exit(1)

    if hasattr(args, "set_global") and args.set_global:
        for item in args.set_global:
            if "=" not in item:
                logging.error("Formato invalido para --set-global: '%s'. Deve ser chave=valor.", item)
                sys.exit(1)
            key_path, val_str = item.split("=", 1)
            parsed_val = parse_value(val_str)
            set_nested_value(current_cfg, key_path, parsed_val)
            modified = True
            logging.info("Configuracao global alterada: %s = %s", key_path, parsed_val)

    if hasattr(args, "set_conn") and args.set_conn:
        for conn_name, kv_str in args.set_conn:
            if "=" not in kv_str:
                logging.error("Formato de chave=valor invalido para --set-conn: '%s'.", kv_str)
                sys.exit(1)
            key_path, val_str = kv_str.split("=", 1)

            conn = None
            for candidate in current_cfg.get("connections", []):
                if candidate.get("name") == conn_name:
                    conn = candidate
                    break

            if not conn:
                logging.error("Conexao '%s' nao encontrada para alteracao.", conn_name)
                sys.exit(1)

            parsed_val = parse_value(val_str)
            set_nested_value(conn, key_path, parsed_val, cfg_mgr.security)
            modified = True
            log_val = "******" if key_path.split(".")[-1] == "password" else parsed_val
            logging.info("Conexao '%s' alterada: %s = %s", conn_name, key_path, log_val)

    if modified:
        cfg_mgr.save_config(current_cfg)
        logging.info("Configuracoes salvas e aplicadas via CLI.")
        sys.exit(0)


def main():
    configure_logging()

    parser = argparse.ArgumentParser(description="Poneglyph Backup Engine")
    parser.add_argument("--minimized", action="store_true", help="Inicia a aplicacao no System Tray.")
    parser.add_argument("--startup-source", choices=["task", "run", "shortcut"], help=argparse.SUPPRESS)
    parser.add_argument("--import", dest="import_file", help="Importa um perfil JSON via linha de comando.")
    parser.add_argument("--set-global", action="append", help="Define configuracao global no formato chave=valor.")
    parser.add_argument("--set-conn", nargs=2, action="append", metavar=("CONN_NAME", "KEY=VALUE"), help="Define configuracao de conexao.")
    args = parser.parse_args()

    if args.startup_source:
        logging.info("Inicializacao automatica recebida via: %s", args.startup_source)

    is_cli_config_action = bool(args.import_file or args.set_global or args.set_conn)
    if not is_cli_config_action:
        check_single_instance(silent=bool(args.minimized or args.startup_source))

    if not is_admin():
        logging.warning("Permissoes de Administrador ausentes. Tentando elevacao UAC nativa...")
        try:
            if sys.argv[0].endswith(".py"):
                params = " ".join([f'"{sys.argv[0]}"'] + sys.argv[1:])
                ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
            else:
                ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.argv[0], " ".join(sys.argv[1:]), None, 1)
        except Exception as exc:
            ctypes.windll.user32.MessageBoxW(0, f"Falha ao solicitar privilegios de Administrador.\n{str(exc)}", "Acesso Negado (UAC)", 0x10)
        sys.exit(0)

    from src.config import ConfigManager

    cfg_mgr = ConfigManager()
    process_cli_config_changes(args, cfg_mgr)

    StartupManager().sync_startup(
        enabled=cfg_mgr.get("start_with_windows", True),
        start_minimized=cfg_mgr.get("start_minimized", True),
    )

    try:
        from src.core.driver_installer import ODBCDriverInstaller

        ODBCDriverInstaller.check_and_install()
    except Exception as exc:
        logging.error("Falha critica no DriverManager: %s", exc)

    from src.core.scheduler import ScheduleDaemon
    from src.ui.app import App

    app = App()

    time_daemon = ScheduleDaemon(app.orchestrator, app.config_mgr)
    time_daemon.start_loop()

    if args.minimized:
        logging.info("Argumento --minimized detectado. Entrando em modo System Tray.")
        app.withdraw()

    app.mainloop()


if __name__ == "__main__":
    main()
