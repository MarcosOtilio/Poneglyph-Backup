from abc import ABC, abstractmethod

class BaseBackupEngine(ABC):
    """
    Interface abstrata SOLID (Dependency Inversion) assegurando que qualquer Driver
    de extração de Banco de Dados respeitará um contrato estrito.
    """
    
    @abstractmethod
    def connect(self):
        """Abre canais de comunicação/handles com o motor do banco de dados."""
        pass

    @abstractmethod
    def check_integrity(self) -> bool:
        """
        Executa as flags lógicas do motor (ex: DBCC) contra as tabelas
        antes de iniciar o I/O de disco para o dump. Aborta se corrompido.
        """
        pass

    @abstractmethod
    def execute_backup(self, destination_path: str) -> str:
        """
        Comanda o motor de extração, salvando o `.bak` ou `.dump` original
        no path requisitado. Retorna a assinatura/path do arquivo gerado.
        """
        pass

    @abstractmethod
    def disconnect(self):
        """Mata instâncias em memória e encerra pools de comunicação ativas."""
        pass
