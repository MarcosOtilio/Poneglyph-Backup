import json
import logging
import os
import subprocess
import sys
import unicodedata
from datetime import datetime
from pathlib import Path


class StartupManager:
    """
    Gerencia o auto-start do Poneglyph no Windows.

    O executavel final exige UAC/admin. Por isso, o mecanismo primario precisa
    ser o Task Scheduler com RunLevel=HIGHEST; entradas comuns de Run/Startup
    ficam apenas como gatilhos de contingencia para acionar a tarefa.
    """

    APP_NAME = "PoneglyphBackup"
    TASK_NAME = "PoneglyphBackupAutoStart"
    SHORTCUT_NAME = "PoneglyphBackup.lnk"

    def __init__(self):
        appdata = os.environ.get("APPDATA")
        if not appdata:
            appdata = str(Path.home() / "AppData" / "Roaming")

        self.startup_folder = os.path.join(
            appdata,
            r"Microsoft\Windows\Start Menu\Programs\Startup",
        )
        self.shortcut_path = os.path.join(self.startup_folder, self.SHORTCUT_NAME)

    def sync_startup(self, enabled=True, start_minimized=True):
        """
        Aplica o estado desejado do auto-start.

        Retorna um resumo para facilitar logs e testes. Em ambiente de
        desenvolvimento nao escreve no Windows.
        """
        if not self._is_packaged_runtime():
            logging.info("Ambiente de desenvolvimento detectado. Startup do Windows ignorado.")
            return {
                "enabled": bool(enabled),
                "packaged": False,
                "scheduled_task": False,
                "run_fallback": False,
                "shortcut_fallback": False,
            }

        if enabled:
            executable_path = self._get_executable_path()
            working_dir = str(Path(executable_path).parent)
            if not os.path.exists(executable_path):
                logging.error("Executavel de startup nao encontrado: %s", executable_path)

            task_ok = self._install_scheduled_task(executable_path, working_dir, start_minimized)
            run_ok = self._install_run_fallback(use_task=task_ok, executable_path=executable_path, start_minimized=start_minimized)
            shortcut_ok = self._install_startup_shortcut(use_task=task_ok, executable_path=executable_path, working_dir=working_dir, start_minimized=start_minimized)

            result = {
                "enabled": True,
                "packaged": True,
                "scheduled_task": task_ok,
                "run_fallback": run_ok,
                "shortcut_fallback": shortcut_ok,
                "executable_path": executable_path,
            }
            self._write_health_snapshot(result)
            return result

        result = {
            "enabled": False,
            "packaged": True,
            "scheduled_task": self._delete_scheduled_task(),
            "run_fallback": self._delete_run_fallback(),
            "shortcut_fallback": self._delete_startup_shortcut(),
        }
        self._write_health_snapshot(result)
        return result

    def install_startup_shortcut(self, enabled=None, start_minimized=None):
        """Compatibilidade com chamadas antigas, respeitando o config.json atual."""
        if enabled is None or start_minimized is None:
            prefs = self._read_startup_preferences()
            if enabled is None:
                enabled = prefs.get("start_with_windows", True)
            if start_minimized is None:
                start_minimized = prefs.get("start_minimized", True)
        return self.sync_startup(enabled=enabled, start_minimized=start_minimized)

    def _is_packaged_runtime(self):
        return bool(getattr(sys, "frozen", False) or globals().get("__compiled__"))

    def _get_executable_path(self):
        return str(Path(sys.executable).resolve())

    def _read_startup_preferences(self):
        config_path = Path(self._get_executable_path()).parent / "config.json"
        try:
            with open(config_path, "r", encoding="utf-8") as fp:
                data = json.load(fp)
            return {
                "start_with_windows": data.get("start_with_windows", True),
                "start_minimized": data.get("start_minimized", True),
            }
        except Exception:
            return {"start_with_windows": True, "start_minimized": True}

    def _get_schtasks_path_for_launcher(self):
        windir = os.environ.get("WINDIR", r"C:\Windows")
        return str(Path(windir) / "System32" / "schtasks.exe")

    def _startup_args(self, start_minimized, source):
        args = []
        if start_minimized:
            args.append("--minimized")
        args.append(f"--startup-source={source}")
        return " ".join(args)

    def _direct_launch_command(self, executable_path, start_minimized, source):
        args = self._startup_args(start_minimized, source)
        return f'"{executable_path}" {args}'.strip()

    def _task_run_command(self):
        schtasks_path = self._get_schtasks_path_for_launcher()
        return f'"{schtasks_path}" /Run /TN "{self.TASK_NAME}"'

    def _run_subprocess(self, args):
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        logging.debug("Executando comando de startup: %s", " ".join(args))
        return subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=30,
            creationflags=creationflags,
        )

    def _install_scheduled_task(self, executable_path, working_dir, start_minimized):
        task_command = self._direct_launch_command(executable_path, start_minimized, "task")
        args = [
            "schtasks.exe",
            "/Create",
            "/TN",
            self.TASK_NAME,
            "/SC",
            "ONLOGON",
            "/DELAY",
            "0000:30",
            "/TR",
            task_command,
            "/RL",
            "HIGHEST",
            "/F",
            "/HRESULT",
        ]

        try:
            result = self._run_subprocess(args)
            if result.returncode == 0:
                logging.info(
                    "Task Scheduler provisionado para auto-start elevado: %s -> %s",
                    self.TASK_NAME,
                    task_command,
                )
                return True

            logging.error(
                "Falha ao criar tarefa agendada de startup. rc=%s stdout=%s stderr=%s",
                result.returncode,
                result.stdout.strip(),
                result.stderr.strip(),
            )
            return False
        except Exception as exc:
            logging.error("Excecao ao criar tarefa agendada de startup: %s", exc)
            return False

    def _delete_scheduled_task(self):
        try:
            result = self._run_subprocess([
                "schtasks.exe",
                "/Delete",
                "/TN",
                self.TASK_NAME,
                "/F",
                "/HRESULT",
            ])
            if result.returncode == 0:
                logging.info("Task Scheduler removido do auto-start: %s", self.TASK_NAME)
                return True

            combined = self._ascii_lower(f"{result.stdout}\n{result.stderr}")
            if "cannot find" in combined or "nao pode encontrar" in combined or "nao foi possivel encontrar" in combined:
                logging.info("Task Scheduler de auto-start ja estava ausente: %s", self.TASK_NAME)
                return True

            logging.warning(
                "Nao foi possivel remover tarefa agendada de startup. rc=%s stdout=%s stderr=%s",
                result.returncode,
                result.stdout.strip(),
                result.stderr.strip(),
            )
            return False
        except Exception as exc:
            logging.error("Excecao ao remover tarefa agendada de startup: %s", exc)
            return False

    def _install_run_fallback(self, use_task, executable_path, start_minimized):
        try:
            import winreg

            key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
            command = self._task_run_command() if use_task else self._direct_launch_command(executable_path, start_minimized, "run")

            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, self.APP_NAME, 0, winreg.REG_SZ, command)

            logging.info("Fallback HKCU Run atualizado: %s", command)
            return True
        except Exception as exc:
            logging.error("Falha ao atualizar fallback HKCU Run: %s", exc)
            return False

    def _delete_run_fallback(self):
        try:
            import winreg

            key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
                try:
                    winreg.DeleteValue(key, self.APP_NAME)
                except FileNotFoundError:
                    pass

            logging.info("Fallback HKCU Run removido.")
            return True
        except FileNotFoundError:
            return True
        except Exception as exc:
            logging.error("Falha ao remover fallback HKCU Run: %s", exc)
            return False

    def _install_startup_shortcut(self, use_task, executable_path, working_dir, start_minimized):
        try:
            os.makedirs(self.startup_folder, exist_ok=True)

            import win32com.client

            shell = win32com.client.Dispatch("WScript.Shell")
            shortcut = shell.CreateShortCut(self.shortcut_path)

            if use_task:
                schtasks_path = self._get_schtasks_path_for_launcher()
                shortcut.TargetPath = schtasks_path
                shortcut.Arguments = f'/Run /TN "{self.TASK_NAME}"'
                shortcut.WorkingDirectory = str(Path(schtasks_path).parent)
                shortcut.IconLocation = executable_path
                shortcut.Description = "Poneglyph Backup AutoStart Task Launcher"
            else:
                shortcut.TargetPath = executable_path
                shortcut.Arguments = self._startup_args(start_minimized, "shortcut")
                shortcut.WorkingDirectory = working_dir
                shortcut.IconLocation = executable_path
                shortcut.Description = "Poneglyph Backup AutoStart Direct Fallback"

            shortcut.Save()
            logging.info("Atalho shell:startup atualizado: %s", self.shortcut_path)
            return True
        except Exception as exc:
            logging.error("Falha ao provisionar atalho shell:startup: %s", exc)
            return False

    def _delete_startup_shortcut(self):
        try:
            if os.path.exists(self.shortcut_path):
                os.remove(self.shortcut_path)
                logging.info("Atalho shell:startup removido: %s", self.shortcut_path)
            return True
        except Exception as exc:
            logging.error("Falha ao remover atalho shell:startup: %s", exc)
            return False

    def _write_health_snapshot(self, result):
        try:
            log_dir = self._get_log_dir()
            os.makedirs(log_dir, exist_ok=True)
            payload = {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "startup": result,
            }
            with open(os.path.join(log_dir, "startup-health.json"), "w", encoding="utf-8") as fp:
                json.dump(payload, fp, indent=2)
        except Exception as exc:
            logging.debug("Nao foi possivel escrever startup-health.json: %s", exc)

    def _get_log_dir(self):
        candidates = [
            os.environ.get("PROGRAMDATA"),
            os.environ.get("LOCALAPPDATA"),
            str(Path(self._get_executable_path()).parent),
        ]
        for candidate in candidates:
            if candidate:
                return str(Path(candidate) / "PoneglyphBackup" / "logs")
        return str(Path.home() / "PoneglyphBackup" / "logs")

    def _ascii_lower(self, value):
        return unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii").lower()
