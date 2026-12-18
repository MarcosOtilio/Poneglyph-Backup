import contextlib
import logging
import os
import shutil
import threading
import time
from typing import Dict, List

from src.core.database import DatabaseManager
from src.core.paths import base_dir, db_package_name, file_package_name
from src.core.scheduler import RetentionEngine
from src.core.security import SecurityManager
from src.drivers.file_backup import FileBackupEngine
from src.drivers.mongo import MongoBackupEngine
from src.drivers.sql_server import SQLServerBackupEngine
from src.storage.local import LocalStorageEngine
from src.storage.package import compression_settings

SAFETY_COPIES = 3


def make_driver(conn: dict, database: str):
    if conn.get("engine") == "MongoDB":
        return MongoBackupEngine(
            host=conn["host"], port=conn["port"], username=conn.get("username", ""),
            encrypted_password=conn.get("password", ""), database=database,
        )
    return SQLServerBackupEngine(
        host=conn["host"], port=conn["port"], instance=conn.get("instance", ""),
        username=conn.get("username", ""), encrypted_password=conn.get("password", ""), database=database,
    )


def database_list(conn: dict) -> List[str]:
    return [d.strip() for d in conn.get("database", "").split(",") if d.strip()]


def format_elapsed(seconds) -> str:
    s = int(seconds)
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60}s"
    return f"{s // 3600}h {s % 3600 // 60}m {s % 60}s"


class Orchestrator:
    """Executa backups, restaurações e limpezas, um de cada vez, em segundo plano."""

    def __init__(self, config_mgr, work_root: str = None):
        self.config_mgr = config_mgr
        self.work_root = work_root or os.path.join(base_dir(), "work")
        self.run_mutex = threading.Lock()
        self.db_manager = DatabaseManager()
        self.state_callback = None
        self.current_state = "STANDBY"

    @property
    def busy(self) -> bool:
        return self.run_mutex.locked()

    def set_callback(self, callback_func):
        self.state_callback = callback_func

    def _change_state(self, new_state: str, message: str = ""):
        """Estados: PROGRESS (em andamento), STANDBY (terminou bem), WARNING (terminou com ressalvas), ERROR."""
        self.current_state = new_state
        logging.info("[%s] %s", new_state, message)
        if self.state_callback:
            self.state_callback(new_state, message)

    def _start(self, name: str, task, wait: bool):
        """Roda a tarefa em segundo plano. Com wait=True (agenda), espera a operação atual terminar."""
        def runner():
            if not self.run_mutex.acquire(blocking=wait):
                logging.warning("%s ignorado: já existe uma operação em andamento.", name)
                return
            try:
                state, message = task()
            except Exception as exc:
                logging.exception("Falha em %s", name)
                state, message = "ERROR", f"{name}: {exc}"
            finally:
                self.run_mutex.release()
            self._change_state(state, message)

        thread = threading.Thread(target=runner, daemon=True, name=name)
        thread.start()
        return thread

    # ---------------------------------------------------------------- pastas de trabalho

    def _work_dir(self, *parts) -> str:
        """Pasta dos dumps temporários: só administradores e serviços (o SQL Server grava nela)."""
        if not os.path.isdir(self.work_root):
            os.makedirs(self.work_root)
            SecurityManager().apply_ntfs_protection(self.work_root, allow_services=True)
        path = os.path.join(self.work_root, *parts)
        os.makedirs(path, exist_ok=True)
        return path

    def clean_leftovers(self):
        """Ao iniciar: apaga dumps de execuções interrompidas e fecha o acesso à pasta pública das versões 2.x."""
        shutil.rmtree(os.path.join(self.work_root, "tmp"), ignore_errors=True)
        legacy = os.path.join(os.environ.get("PUBLIC", "C:\\Users\\Public"), "PoneglyphTemp")
        if os.path.isdir(legacy):
            security = SecurityManager()
            for root, _dirs, files in os.walk(legacy):
                for path in [root] + [os.path.join(root, n) for n in files]:
                    security.apply_ntfs_protection(path, allow_services=True)

    # ---------------------------------------------------------------- limpeza

    def _retention_names(self, conn: dict, package_name) -> List[str]:
        """Nome atual e anteriores do perfil, menos os que hoje pertencem a outro perfil."""
        others = {
            package_name(c.get("name", ""))
            for c in self.config_mgr.current_config.get("connections", []) if c.get("name") != conn.get("name")
        }
        return [conn["name"]] + [n for n in conn.get("previous_names", []) if package_name(n) not in others]

    def find_expired(self, conn: dict, folders: List[str] = None) -> List[str]:
        names = self._retention_names(conn, db_package_name)
        folders = conn.get("destinations", []) if folders is None else folders
        return [p for f in dict.fromkeys(folders) for p in RetentionEngine.find_expired(f, names, conn)]

    def find_expired_files(self, conn: dict, folders: List[str] = None) -> List[str]:
        names = self._retention_names(conn, file_package_name)
        config = conn.get("file_backup", {})
        folders = config.get("destinations", []) if folders is None else folders
        return [p for f in dict.fromkeys(folders) for p in RetentionEngine.find_expired_files(f, names, config)]

    def all_expired(self) -> List[str]:
        """Tudo que a limpeza apagaria hoje, para mostrar ao usuário antes da primeira execução."""
        paths = []
        for conn in self.config_mgr.current_config.get("connections", []):
            paths += self.find_expired(conn) + self.find_expired_files(conn)
        return list(dict.fromkeys(paths))

    def first_purge_needs_review(self) -> bool:
        """True se há o que conferir, ou se algum destino está fora do ar e não dá para saber."""
        folders = [
            folder for conn in self.config_mgr.current_config.get("connections", [])
            for folder in conn.get("destinations", []) + conn.get("file_backup", {}).get("destinations", [])
        ]
        return not all(map(os.path.isdir, folders)) or bool(self.all_expired())

    def _purge(self, conn_name: str, paths: List[str]) -> List[str]:
        if not paths:
            return []
        size = sum(os.path.getsize(p) for p in paths if os.path.exists(p))
        errors = RetentionEngine.delete(paths)
        self.db_manager.log_event(
            conn_name, "PARCIAL" if errors else "SUCESSO", size, "Limpeza",
            f"{len(paths) - len(errors)} backup(s) antigo(s) apagado(s).\n" + "\n".join(errors or paths),
        )
        return [f"Limpeza: {e}" for e in errors]

    def _purge_after_backup(self, conn: dict, find) -> List[str]:
        """Roda só depois de um backup gravado e conferido. Um erro aqui não invalida o backup."""
        try:
            expired = find()
            if self.config_mgr.get("purge_confirmed", False):
                return self._purge(conn["name"], expired)
            if expired:
                logging.info("%d backup(s) vencido(s) aguardando a confirmação da primeira limpeza.", len(expired))
            return []
        except Exception as exc:
            logging.exception("Falha na limpeza de %s", conn.get("name"))
            return [f"Limpeza: {exc}"]

    def execute_purge(self, paths: List[str]):
        """Primeira limpeza: apaga exatamente a lista que o usuário confirmou."""
        def task():
            self._change_state("PROGRESS", "Apagando backups antigos")
            errors = self._purge("Todos os perfis", paths)
            if errors:
                return "WARNING", f"{len(errors)} arquivo(s) não puderam ser apagados. Veja o Histórico."
            return "STANDBY", "Backups antigos apagados."
        return self._start("Limpeza", task, wait=True)

    # ---------------------------------------------------------------- backup de bancos

    def execute_backup_batch(self, connections: list, is_manual: bool = False):
        def task():
            return self._summary([self._backup_databases(conn) for conn in connections], "Backup concluído")
        return self._start("Backup de banco", task, wait=not is_manual)

    @staticmethod
    def _summary(results: List[str], success_message: str):
        if "FALHA" in results:
            return "ERROR", "O backup falhou. Veja o Histórico."
        if "PARCIAL" in results:
            return "WARNING", "O backup terminou com ressalvas. Veja o Histórico."
        return "STANDBY", success_message

    def _backup_databases(self, conn: dict) -> str:
        name, engine = conn.get("name", "Sem nome"), conn.get("engine", "SQL Server")
        started = time.time()
        dumps, dumped, failures = [], [], []
        databases = database_list(conn)
        if not databases:
            self.db_manager.log_event(name, "FALHA", 0, "Backup", "Nenhum banco foi escolhido neste perfil.")
            return "FALHA"

        folder = self._work_dir("tmp")
        for index, database in enumerate(databases):
            path = os.path.join(folder, f"{index}_{db_package_name(database)}.bak")
            driver = None
            try:
                # Sobra de uma execução anterior não pode ser confundida com o dump novo.
                with contextlib.suppress(FileNotFoundError):
                    os.remove(path)
                self._change_state("PROGRESS", f"{name}: copiando {database}")
                driver = make_driver(conn, database)
                driver.connect()
                if conn.get("require_dbcc", True):
                    self._change_state("PROGRESS", f"{name}: verificando {database}")
                    driver.check_integrity()
                    self._change_state("PROGRESS", f"{name}: copiando {database}")
                driver.execute_backup(path)
                dumps.append(path)
                dumped.append(database)
            except Exception as exc:
                logging.exception("Falha no backup de %s / %s", name, database)
                failures.append(database)
                self.db_manager.log_event(f"{name} / {database}", "FALHA", 0, "Backup", str(exc))
                with contextlib.suppress(OSError):
                    os.remove(path)
            finally:
                if driver:
                    with contextlib.suppress(Exception):
                        driver.disconnect()
        if not dumps:
            return "FALHA"

        try:
            self._change_state("PROGRESS", f"{name}: compactando e conferindo")
            storage = LocalStorageEngine()
            level, threads = compression_settings(conn.get("compression"))
            paths = storage.save_backup(
                dumps, db_package_name(name), conn.get("destinations", []), conn.get("extras", []), engine, dumped,
                level, threads,
            )
        except Exception as exc:
            logging.exception("Falha ao gravar o pacote de %s", name)
            self.db_manager.log_event(name, "FALHA", 0, "Backup", str(exc))
            return "FALHA"

        problems = list(storage.problems)
        # Se algum banco falhou, os pacotes antigos podem ter a única cópia dele: não limpar.
        if not failures:
            folders = [os.path.dirname(p) for p in paths]
            problems += self._purge_after_backup(conn, lambda: self.find_expired(conn, folders))
        elapsed = int(time.time() - started)
        details = [f"Tempo: {format_elapsed(elapsed)}", "Gravado em:"] + paths
        if problems:
            details += ["", "Ressalvas:"] + problems
        size = os.path.getsize(paths[0])
        for database in dumped:
            self.db_manager.log_event(
                f"{name} / {database}", "PARCIAL" if problems else "SUCESSO", size, "Backup", "\n".join(details),
                elapsed,
            )
        return "FALHA" if failures else "PARCIAL" if problems else "SUCESSO"

    # ---------------------------------------------------------------- backup de arquivos

    def execute_file_backup(self, conn: dict, backup_type: str = "incremental", is_manual: bool = False):
        return self._start(
            "Backup de arquivos",
            lambda: self._summary([self._backup_files(conn, backup_type)], "Backup concluído"),
            wait=not is_manual,
        )

    def _backup_files(self, conn: dict, backup_type: str) -> str:
        name, config = conn.get("name", "Sem nome"), conn.get("file_backup", {})
        started = time.time()
        self._change_state("PROGRESS", f"{name}: copiando arquivos")
        engine = FileBackupEngine()
        level, threads = compression_settings(conn.get("compression"))
        try:
            paths = engine.execute_backup(
                sources=config.get("sources", []),
                destinations=config.get("destinations", []),
                backup_type=backup_type,
                profile_name=name,
                compression_level=level,
                threads=threads,
            )
        except Exception as exc:
            logging.exception("Falha no backup de arquivos de %s", name)
            self.db_manager.log_event(f"{name} / Arquivos", "FALHA", 0, "Backup", str(exc))
            return "FALHA"

        problems = list(engine.problems)
        folders = [os.path.dirname(p) for p in paths]
        problems += self._purge_after_backup(conn, lambda: self.find_expired_files(conn, folders))
        kind = "Completo" if engine.backup_type == "full" else "Incremental"
        elapsed = int(time.time() - started)
        details = [f"{kind} | Tempo: {format_elapsed(elapsed)}", "Gravado em:"] + paths
        if problems:
            details += ["", f"Ressalvas ({len(problems)}):"] + problems[:200]
        status = "PARCIAL" if problems else "SUCESSO"
        self.db_manager.log_event(f"{name} / Arquivos", status, os.path.getsize(paths[0]), "Backup", "\n".join(details), elapsed)
        return status

    def execute_profile_backup(self, conn: dict):
        """Botão "Fazer backup agora": bancos e arquivos do perfil, em sequência."""
        def task():
            results = []
            if conn.get("db_backup_enabled", True):
                results.append(self._backup_databases(conn))
            files = conn.get("file_backup", {})
            if files.get("enabled", True) and files.get("sources"):
                results.append(self._backup_files(conn, "incremental"))
            if not results:
                return "ERROR", "Este perfil não tem nada para copiar."
            return self._summary(results, f"{conn['name']}: backup concluído")
        return self._start("Backup", task, wait=False)

    # ---------------------------------------------------------------- restauração

    def execute_restore_batch(self, conn: dict, package: str, targets: Dict[str, str]):
        """Restaura os dumps escolhidos. targets: {nome do dump no pacote: banco de destino}."""
        name, engine = conn.get("name", "Sem nome"), conn.get("engine", "SQL Server")

        def restore_one(dump: str, database: str):
            detected = LocalStorageEngine.detect_payload_engine(dump)
            if (detected == "MongoDB") != (engine == "MongoDB"):
                raise ValueError(f"Este backup não é de {engine}. Nada foi alterado.")
            driver = make_driver(conn, database)
            try:
                driver.connect_for_restore()
                if driver.database_exists():
                    self._change_state("PROGRESS", f"{name}: guardando uma cópia do {database} atual")
                    safety = self._safety_copy(driver, database)
                    self.db_manager.log_event(
                        f"{name} / {database}", "SUCESSO", os.path.getsize(safety), "Cópia de segurança", safety
                    )
                self._change_state("PROGRESS", f"{name}: restaurando {database}")
                driver.execute_restore(dump)
            finally:
                with contextlib.suppress(Exception):
                    driver.disconnect()

        def task():
            self._change_state("PROGRESS", f"{name}: abrindo o backup")
            folder = self._work_dir("tmp")
            extracted = {}
            failures = 0
            try:
                if package.lower().endswith(".pgb"):
                    storage = LocalStorageEngine()
                    source_engine = storage.read_manifest(package).get("engine")
                    if source_engine and source_engine != engine:
                        raise ValueError(f"Este backup é de {source_engine}, mas o perfil é de {engine}. Nada foi alterado.")
                    extracted = storage.extract_payloads(package, folder, list(targets))
                else:
                    # O serviço do SQL Server lê o arquivo: a cópia garante que ele tem acesso.
                    copy = os.path.join(folder, "restore_0.bak")
                    extracted = {next(iter(targets)): copy}
                    shutil.copyfile(package, copy)

                for filename, database in targets.items():
                    try:
                        restore_one(extracted[filename], database)
                        self.db_manager.log_event(
                            f"{name} / {database}", "SUCESSO", 0, "Restauração", f"Origem: {package}"
                        )
                    except Exception as exc:
                        logging.exception("Falha ao restaurar %s", database)
                        failures += 1
                        self.db_manager.log_event(f"{name} / {database}", "FALHA", 0, "Restauração", str(exc))
            except Exception as exc:
                self.db_manager.log_event(name, "FALHA", 0, "Restauração", str(exc))
                raise
            finally:
                for path in extracted.values():
                    with contextlib.suppress(OSError):
                        os.remove(path)
            if failures:
                return "ERROR", f"{failures} banco(s) não foram restaurados. Veja o Histórico."
            return "STANDBY", "Restauração concluída."

        return self._start("Restauração", task, wait=False)

    def _safety_copy(self, driver, database: str) -> str:
        folder = self._work_dir("SafetyBackups")
        prefix = f"safety_{db_package_name(database)}_"
        path = os.path.join(folder, f"{prefix}{time.strftime('%Y%m%d_%H%M%S')}.bak")
        try:
            driver.execute_backup(path)
        except Exception as exc:
            raise RuntimeError(f"Não foi possível guardar uma cópia do banco atual. Nada foi alterado. {exc}")
        # O tamanho do nome evita apagar cópias de "ERP_Fiscal" ao limpar as de "ERP".
        copies = sorted(
            n for n in os.listdir(folder) if n.startswith(prefix) and len(n) == len(os.path.basename(path))
        )
        RetentionEngine.delete([os.path.join(folder, n) for n in copies[:-SAFETY_COPIES]])
        return path

    def execute_file_restore(self, target_package_path: str, packages_dir: str, destination_dir: str):
        def task():
            self._change_state("PROGRESS", "Restaurando arquivos")
            try:
                FileBackupEngine().execute_restore(
                    target_package_path, packages_dir, destination_dir, status_callback=self._change_state
                )
            except Exception as exc:
                logging.exception("Falha ao restaurar arquivos")
                self.db_manager.log_event("Arquivos", "FALHA", 0, "Restauração", str(exc))
                return "ERROR", "A restauração teve problemas. Veja o Histórico."
            self.db_manager.log_event(
                "Arquivos", "SUCESSO", 0, "Restauração", f"Origem: {target_package_path}\nDestino: {destination_dir}"
            )
            return "STANDBY", "Arquivos restaurados e conferidos."
        return self._start("Restauração de arquivos", task, wait=False)
