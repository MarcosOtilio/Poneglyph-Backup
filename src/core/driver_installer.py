import os
import sys
import logging
import pathlib
import subprocess
import winreg

class ODBCDriverInstaller:
    """
    Gerenciador de Provisionamento Silencioso de Drivers ODBC.
    Detecta e instala automaticamente o Microsoft ODBC Driver 18 para SQL Server
    conforme a arquitetura do Sistema Operacional (x86/x64).
    """

    @staticmethod
    def get_drivers_path():
        """Resolve o caminho absoluto da pasta contendo os drivers MSI."""
        if getattr(sys, 'frozen', False):
            base_path = pathlib.Path(sys._MEIPASS) / "assets" / "drivers"
        else:
            base_path = pathlib.Path(__file__).resolve().parent.parent / "assets" / "drivers"
        return base_path

    @staticmethod
    def is_64bit_os():
        """Detecta se o Windows de destino é de 64-bits."""
        return (os.environ.get('PROCESSOR_ARCHITECTURE') == 'AMD64' or 
                os.environ.get('PROCESSOR_ARCHITEW6432') == 'AMD64')

    @staticmethod
    def is_driver_registered(driver_name: str, use_64bit_registry: bool) -> bool:
        """Verifica se o driver ODBC está registrado no Registro do Windows."""
        try:
            access = winreg.KEY_READ
            if use_64bit_registry:
                access |= winreg.KEY_WOW64_64KEY
            else:
                access |= winreg.KEY_WOW64_32KEY

            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\ODBC\ODBCINST.INI\ODBC Drivers",
                0,
                access
            )
            try:
                winreg.QueryValueEx(key, driver_name)
                logging.info(f"Driver '{driver_name}' (Registry: {'64-bit' if use_64bit_registry else '32-bit'}) já está instalado.")
                return True
            except FileNotFoundError:
                return False
            finally:
                winreg.CloseKey(key)
        except Exception as e:
            logging.warning(f"Erro ao ler registro ODBC: {e}")
            return False

    @classmethod
    def check_and_install(cls):
        """Pipeline de validação e instalação silenciosa de drivers."""
        logging.info("DriverManager: Iniciando verificação de drivers ODBC requeridos...")
        
        drivers_dir = cls.get_drivers_path()
        if not drivers_dir.exists():
            logging.error(f"DriverManager: Diretorios de drivers nao encontrado em '{drivers_dir}'")
            return

        is_64 = cls.is_64bit_os()
        driver_18_name = "ODBC Driver 18 for SQL Server"

        # 1. Todo ambiente (seja OS 32 ou 64) precisa do driver 32-bit (x86)
        # porque o Poneglyph é um aplicativo de 32-bits compilado em Python x86.
        install_x86 = not cls.is_driver_registered(driver_18_name, use_64bit_registry=False)

        # 2. Se o OS for 64-bit, também instalamos o x64 para o sistema por conformidade
        install_x64 = is_64 and not cls.is_driver_registered(driver_18_name, use_64bit_registry=True)

        if not install_x86 and not install_x64:
            logging.info("DriverManager: Todos os drivers necessários já estão presentes.")
            return

        # Executa as instalações pendentes de forma silenciosa
        if install_x86:
            msi_path = drivers_dir / "microsoftODBC-driver-18-x86.msi"
            if msi_path.exists():
                logging.info(f"DriverManager: Instalando silenciosamente o driver x86: {msi_path.name}")
                cls._run_msi_installer(msi_path)
            else:
                logging.error(f"DriverManager: Instalador x86 ausente: {msi_path}")

        if install_x64:
            msi_path = drivers_dir / "microsoftODBC-driver-18-x64.msi"
            if msi_path.exists():
                logging.info(f"DriverManager: Instalando silenciosamente o driver x64: {msi_path.name}")
                cls._run_msi_installer(msi_path)
            else:
                logging.error(f"DriverManager: Instalador x64 ausente: {msi_path}")

    @staticmethod
    def _run_msi_installer(msi_path: pathlib.Path):
        """Invoca o instalador do Windows (msiexec) de forma invisível e silenciosa."""
        try:
            # /i: Instalar
            # /qn: Quiet (Sem interface gráfica)
            # /norestart: Impede reboot forçado do servidor do cliente
            # IACCEPTMSODBCSQLLICENSETERMS=YES: Aceite mandatório dos termos de uso da Microsoft
            cmd = [
                "msiexec", "/i", str(msi_path),
                "/qn", "/norestart",
                "IACCEPTMSODBCSQLLICENSETERMS=YES"
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if result.returncode == 0:
                logging.info(f"DriverManager: '{msi_path.name}' instalado com sucesso!")
            else:
                logging.error(f"DriverManager: Falha ao instalar '{msi_path.name}'. Código de saída: {result.returncode}. Erro: {result.stderr}")
        except Exception as e:
            logging.error(f"DriverManager: Exceção crítica ao tentar executar instalador: {e}")
