from abc import ABC, abstractmethod


class BaseBackupEngine(ABC):
    """Contrato dos motores de banco de dados."""

    @abstractmethod
    def connect(self):
        """Conecta ao banco do perfil."""

    @abstractmethod
    def connect_for_restore(self):
        """Conecta ao servidor sem exigir que o banco exista."""

    @abstractmethod
    def database_exists(self) -> bool:
        """Diz se o banco do perfil existe no servidor."""

    @abstractmethod
    def check_integrity(self) -> bool:
        """Verifica o banco antes do backup. Lança exceção se houver corrupção."""

    @abstractmethod
    def execute_backup(self, destination_path: str) -> str:
        """Grava o dump em destination_path."""

    @abstractmethod
    def execute_restore(self, source_path: str):
        """Substitui o banco pelo conteúdo do dump."""

    @abstractmethod
    def get_databases(self) -> list:
        """Lista os bancos de usuário do servidor."""

    @abstractmethod
    def disconnect(self):
        """Encerra a conexão."""
