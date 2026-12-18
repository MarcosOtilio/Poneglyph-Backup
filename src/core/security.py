import ctypes
import logging
import os
import winreg

from cryptography.fernet import Fernet


class SecurityManager:
    """Criptografia das credenciais e permissões NTFS dos arquivos do app."""

    REGISTRY_PATH = r"Software\PoneglyphBackup"
    KEY_NAME = "MasterKey"
    # Sempre a área de 32 bits (WOW6432Node), onde as versões 32-bit gravaram: o build 64-bit precisa achar a mesma chave.
    VIEW = winreg.KEY_WOW64_32KEY

    def __init__(self):
        self._fernet = None
        self._initialize_key()

    def _initialize_key(self):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, self.REGISTRY_PATH, 0, winreg.KEY_READ | self.VIEW) as key:
                master_key, _ = winreg.QueryValueEx(key, self.KEY_NAME)
        except FileNotFoundError:
            logging.warning("Chave mestra não encontrada. Gerando uma nova.")
            master_key = Fernet.generate_key().decode("ascii")
            with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, self.REGISTRY_PATH, 0, winreg.KEY_WRITE | self.VIEW):
                pass
            # Restringe antes de gravar, para a chave nunca ficar legível por usuários comuns.
            self._restrict_registry_key()
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, self.REGISTRY_PATH, 0, winreg.KEY_SET_VALUE | self.VIEW) as key:
                winreg.SetValueEx(key, self.KEY_NAME, 0, winreg.REG_SZ, master_key)
        else:
            # Instalações 2.x deixaram a chave legível por qualquer usuário da máquina.
            self._restrict_registry_key()
        self._fernet = Fernet(master_key.encode("ascii"))

    def _restrict_registry_key(self):
        import win32api
        import win32con
        import win32security

        try:
            dacl = win32security.ACL()
            for sid_type in (win32security.WinLocalSystemSid, win32security.WinBuiltinAdministratorsSid):
                sid = win32security.CreateWellKnownSid(sid_type, None)
                dacl.AddAccessAllowedAceEx(
                    win32security.ACL_REVISION, win32con.CONTAINER_INHERIT_ACE, win32con.KEY_ALL_ACCESS, sid
                )
            handle = win32api.RegOpenKeyEx(
                win32con.HKEY_LOCAL_MACHINE, self.REGISTRY_PATH, 0,
                win32con.READ_CONTROL | win32con.WRITE_DAC | self.VIEW,
            )
            try:
                win32security.SetSecurityInfo(
                    handle,
                    win32security.SE_REGISTRY_KEY,
                    win32security.DACL_SECURITY_INFORMATION | win32security.PROTECTED_DACL_SECURITY_INFORMATION,
                    None, None, dacl, None,
                )
            finally:
                win32api.RegCloseKey(handle)
        except Exception as exc:
            logging.error("Não foi possível restringir o acesso à chave mestra: %s", exc)

    def encrypt_data(self, plaintext: str) -> str:
        if not plaintext:
            return ""
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")

    def decrypt_data(self, ciphertext: str) -> str:
        if not ciphertext:
            return ""
        try:
            return self._fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
        except Exception:
            raise ValueError(
                "Não foi possível ler a senha salva: ela foi gravada em outro computador. Digite a senha novamente."
            )

    def apply_ntfs_protection(self, path: str, allow_services: bool = False) -> bool:
        """
        Deixa o arquivo ou pasta acessível só ao SYSTEM e aos Administradores.

        allow_services inclui as contas de serviço do Windows: o próprio SQL Server grava e lê os dumps.
        Retorna False onde não há ACL local (rede, FAT32/exFAT); o backup continua válido nesses destinos.
        """
        drive = os.path.splitdrive(os.path.abspath(path))[0]
        if drive.startswith("\\\\") or ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") == 4:  # DRIVE_REMOTE
            logging.info("Destino em rede: permissões geridas pelo servidor: %s", path)
            return False

        import ntsecuritycon as con
        import win32security

        try:
            sids = [
                win32security.CreateWellKnownSid(win32security.WinLocalSystemSid, None),
                win32security.CreateWellKnownSid(win32security.WinBuiltinAdministratorsSid, None),
            ]
            if allow_services:
                # NT SERVICE\ALL SERVICES, LOCAL SERVICE e NETWORK SERVICE
                sids += [win32security.ConvertStringSidToSid(s) for s in ("S-1-5-80-0", "S-1-5-19", "S-1-5-20")]
            flags = con.OBJECT_INHERIT_ACE | con.CONTAINER_INHERIT_ACE if os.path.isdir(path) else 0
            dacl = win32security.ACL()
            for sid in sids:
                dacl.AddAccessAllowedAceEx(win32security.ACL_REVISION, flags, con.FILE_ALL_ACCESS, sid)
            win32security.SetNamedSecurityInfo(
                path,
                win32security.SE_FILE_OBJECT,
                win32security.DACL_SECURITY_INFORMATION | win32security.PROTECTED_DACL_SECURITY_INFORMATION,
                None, None, dacl, None,
            )
            return True
        except Exception as exc:
            logging.warning("Não foi possível restringir o acesso a %s: %s", path, exc)
            return False
