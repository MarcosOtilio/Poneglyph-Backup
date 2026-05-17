from abc import ABC, abstractmethod
from typing import List

class BaseStorageEngine(ABC):
    """
    Interface abstrata do Storage Engine. 
    Garante o contrato de recebimento dos dumps do DB e alocação física em disco.
    """

    @abstractmethod
    def save_backup(
        self,
        source_file_path: str,
        database_name: str,
        destinations: List[str],
        extras: List[str] = None,
        engine_type: str = "SQL Server",
        database_names: List[str] = None
    ) -> List[str]:
        """
        Comprime e transporta o pacote gerado pelo Driver e o persiste nos destinos configurados.
        Retorna a lista de caminhos absolutos dos artefatos salvos (.pgb).
        """
        pass
