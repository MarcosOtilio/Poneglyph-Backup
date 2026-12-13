import argparse
import ctypes
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from src.core.startup import StartupManager


_mutexes = []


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
        handlers.append(RotatingFileHandler(
            log_dir / "poneglyph.log", maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
        ))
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
    """Uma instância por computador: duas sessões do Windows não podem rodar a mesma agenda."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    for scope in ("Local", "Global"):
        handle = kernel32.CreateMutexW(None, True, f"{scope}\\PoneglyphBackupUniqueInstanceMutex")
        # 183: já existe; 5: existe e pertence a outro usuário
        if ctypes.get_last_error() in (183, 5):
            logging.info("O Poneglyph já está aberto (%s). Encerrando esta instância.", scope)
            if not silent:
                if scope == "Local":
                    from src.ui.tray_manager import request_show_window

                    request_show_window()
                else:
                    ctypes.windll.user32.MessageBoxW(
                        0, "O Poneglyph Backup já está aberto em outra sessão do Windows neste computador.",
                        "Poneglyph Backup", 0x40,
                    )
            sys.exit(0)
        _mutexes.append(handle)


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
            names = cfg_mgr.import_profiles(new_conn)
            current_cfg = cfg_mgr.current_config
            modified = True
            logging.info("Perfis importados de %s: %s", args.import_file, ", ".join(names))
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

            # Uma senha como 00123 ou true é texto, não número nem booleano.
            parsed_val = val_str if key_path == "password" else parse_value(val_str)
            set_nested_value(conn, key_path, parsed_val, cfg_mgr.security)
            modified = True
            log_val = "******" if key_path.split(".")[-1] == "password" else parsed_val
            logging.info("Conexao '%s' alterada: %s = %s", conn_name, key_path, log_val)

    if modified:
        if not cfg_mgr.save_config(current_cfg):
            sys.exit(1)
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

    # Depois da elevação: o processo sem privilégios não pode segurar a trava e barrar o elevado.
    if not (args.import_file or args.set_global or args.set_conn):
        check_single_instance(silent=bool(args.minimized or args.startup_source))

    from src.config import ConfigManager

    cfg_mgr = ConfigManager()
    process_cli_config_changes(args, cfg_mgr)

    StartupManager().sync_startup(
        enabled=cfg_mgr.get("start_with_windows", True),
        start_minimized=cfg_mgr.get("start_minimized", True),
    )

    import threading

    from src.core.driver_installer import ODBCDriverInstaller
    from src.core.scheduler import ScheduleDaemon
    from src.ui.app import App

    # A instalação do driver pode levar minutos: não segura a abertura da janela.
    threading.Thread(target=ODBCDriverInstaller.check_and_install, daemon=True, name="DriverInstaller").start()

    app = App(cfg_mgr)
    app.orchestrator.clean_leftovers()
    ScheduleDaemon(app.orchestrator, cfg_mgr).start_loop()
    app.updater.start_loop()

    if args.minimized:
        app.withdraw()

    app.mainloop()


if __name__ == "__main__":
    main()
