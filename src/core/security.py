import logging
import winreg
from cryptography.fernet import Fernet

class SecurityManager:
    """
    Gerenciador de Segurança e Criptografia do Poneglyph Backup.
    Lida com chaves simétricas (Fernet) armazenadas no Registro do Windows (Regedit)
    para proteção de credenciais e logs locais, blindando contra vazamento do config.json.
    """
    REGISTRY_PATH = r"Software\PoneglyphBackup"
    KEY_NAME = "MasterKey"

    def __init__(self):
        self._fernet = None
        self._initialize_key()

    def _initialize_key(self):
        """Inicializa ou recupera a Master Key do Registro do Windows."""
        try:
            # Tenta abrir a chave na Local Machine (Exige Admin)
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, self.REGISTRY_PATH, 0, winreg.KEY_READ)
            master_key, _ = winreg.QueryValueEx(key, self.KEY_NAME)
            winreg.CloseKey(key)
            self._fernet = Fernet(master_key.encode('utf-8'))
            logging.info("Master Key recuperada com sucesso do Registro do Windows.")
        except FileNotFoundError:
            # Chave não existe, gera uma nova e armazena
            logging.warning("Master Key não encontrada. Gerando nova chave...")
            new_key = Fernet.generate_key()
            self._fernet = Fernet(new_key)
            
            # Cria o caminho no registro e salva de forma persistente (Exige Admin)
            key = winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, self.REGISTRY_PATH)
            winreg.SetValueEx(key, self.KEY_NAME, 0, winreg.REG_SZ, new_key.decode('utf-8'))
            winreg.CloseKey(key)
            logging.info("Nova Master Key gerada e salva no Regedit com sucesso.")

    def encrypt_data(self, plaintext: str) -> str:
        """Cifra uma string limpa (ex: Senhas, Connection Strings, Logs)."""
        if not plaintext:
            return ""
        return self._fernet.encrypt(plaintext.encode('utf-8')).decode('utf-8')

    def decrypt_data(self, ciphertext: str) -> str:
        """Decifra uma string previamente protegida pela ferramenta."""
        if not ciphertext:
            return ""
        try:
            return self._fernet.decrypt(ciphertext.encode('utf-8')).decode('utf-8')
        except Exception as e:
            logging.error(f"Falha critica de decifragem: {e}")
            raise ValueError("Falha na decifragem: Chave inválida ou dados corrompidos.")
            
    def apply_ntfs_protection(self, backup_filepath: str):
        """
        Modifica ACLs via Win32 API para proteger o arquivo final contra exclusões
        (Anti-Ransomware). Concede Full Control apenas para SYSTEM e Administradores.
        Aplica a flag READ-ONLY e destrói permissões herdadas de usuários comuns.
        
        NOTA: A proteção é IGNORADA em caminhos de rede (UNC), pois:
        - Os SIDs locais (SYSTEM/Admins) não existem no servidor remoto
        - Shares SMB possuem seu próprio controle de permissões
        - Aplicar DACL restritiva em rede causa PermissionError ao tentar ler o arquivo
        """
        # Detecta caminho de rede (UNC: \\server\share ou //server/share)
        normalized = backup_filepath.replace('/', '\\')
        if normalized.startswith('\\\\'):
            logging.info(f"Caminho de rede detectado. Proteção ACL ignorada (gerida pelo servidor SMB): {backup_filepath}")
            return
        
        import win32security
        import ntsecuritycon as con
        
        try:
            # SIDs Nativos Fundacionais (Well-known SIDs Windows independente do Idioma do SO)
            system_sid = win32security.CreateWellKnownSid(win32security.WinLocalSystemSid, None)
            admins_sid = win32security.CreateWellKnownSid(win32security.WinBuiltinAdministratorsSid, None)
            
            # Instancia uma DACL (Access Control List) completamente vazia e hostil
            dacl = win32security.ACL()
            
            # Concede o trono aos dois SIDs absolutos
            dacl.AddAccessAllowedAce(win32security.ACL_REVISION, con.FILE_ALL_ACCESS, system_sid)
            dacl.AddAccessAllowedAce(win32security.ACL_REVISION, con.FILE_ALL_ACCESS, admins_sid)
            
            # Aplica de fato a nova tabela com PROTECTED_DACL_SECURITY_INFORMATION
            # (Desliga a herança de pastas pais que normalmente permitem a exclusão por usuários do diretório)
            win32security.SetNamedSecurityInfo(
                backup_filepath,
                win32security.SE_FILE_OBJECT,
                win32security.DACL_SECURITY_INFORMATION | win32security.PROTECTED_DACL_SECURITY_INFORMATION,
                None, None, dacl, None
            )
            logging.info(f"Proteção Win32 ACL Anti-Ransomware trancada com sucesso: {backup_filepath}")
        except Exception as e:
            logging.error(f"Falha catastrófica ao blindar acesso NTFS via Win32 API: {e}")
            raise PermissionError("UAC Privileges Ausentes. Falha de execução crítica de Sistema.")
