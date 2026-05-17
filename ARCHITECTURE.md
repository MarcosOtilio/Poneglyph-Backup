# Poneglyph Backup - Documento de Arquitetura

## 1. Visão Geral da Arquitetura
O Poneglyph Backup adota uma arquitetura modular baseada nos princípios **SOLID**, visando extrema desacoplagem. A Interface Gráfica (UI), as Regras de Negócio (Core), as Conexões com Bancos de Dados (Drivers) e os Destinos de Backup (Storage) operam de forma isolada, comunicando-se exclusivamente via injeção de dependências e eventos assíncronos.

## 2. Restrições Físicas de Infraestrutura
Conforme as diretrizes do ambiente operacional corporativo, as seguintes políticas são obrigatórias:

- **Interpretador Alvo:** Todas as execuções, testes e processos de compilação devem utilizar explicitamente o binário localizado em `C:\Python38-32\python.exe`. Isto garante a ponte correta em escopo x86 (32 bits) para drivers ODBC legados do SQL Server que residem no ambiente SysWOW64.
- **Estratégia de Build (PyInstaller):** O empacotamento deve utilizar estritamente o formato de pasta distribuível (`--onedir`). O uso de arquivo único (`--onefile`) está bloqueado para viabilizar substituições pontuais em produção. A automação do build será padronizada em um script de lote (`build.bat`) que ativará a virtual env 32-bits, chamará o PyInstaller incluindo a injeção explícita de ativos visuais (`--add-data "src/assets;assets"`) e garantirá que o manifesto UAC (`requireAdministrator`) seja embutido no executável final (`.exe`).
- **Dinamismo de Caminhos (Anti-Hardcoding):** Fica proibido fixar caminhos estáticos em qualquer camada. O sistema de arquivos interno (`config.py`) usará `pathlib.Path(__file__).resolve().parent` e consultará o gancho de extração do PyInstaller (`sys._MEIPASS`) dinamicamente. Esta regra blinda o aplicativo contra falhas de acesso aos ícones e banco de dados local quando o usuário renomear ou mover a pasta distribuível.

## 3. Diagrama de Módulos e Componentes

### 3.1. Módulo Core (`/core`)
É a engrenagem principal da aplicação, orquestrando fluxos e blindando a segurança.
- **`orchestrator.py`:** Classe singleton que gerencia o ciclo de vida global. Ela instancia o Driver, dispara a validação de integridade (DBCC), envia os arquivos ao Storage Engine e registra transações no banco de logs SQLite.
- **`scheduler.py`:** Thread paralela (`daemon`) que avalia as janelas de manutenção cadastradas na interface e dispara jobs proativamente.
- **`security.py`:** Módulo de segurança atuando em dois níveis: (1) Chamadas Win32 API para aplicar *Access Control Lists* (ACLs) anti-ransomware nos backups; (2) Provedor de chaves Fernet para criptografar strings de conexão e os dados sensíveis inseridos no banco SQLite de auditoria.
- **`config.py`:** Gerencia as configurações globais (JSON) e a injeção via `winreg` para inicialização automática no Windows com suporte à execução invisível (Minimizado na Bandeja).

### 3.2. Módulo de Drivers (`/drivers`)
- **Abstração (`base.py`):** Define a classe base abstrata `BaseBackupEngine` exigindo métodos como `validate_integrity()` e `export()`.
- **Implementação (`sql_server.py`):** Instância concreta que utiliza `pyodbc` 32-bits para lançar queries `BACKUP DATABASE` nativas e rodar validações estruturais no servidor alvo. (Módulo preparado para extensão `mongo.py`).

### 3.3. Módulo de Storage (`/storage`)
- **Abstração (`base.py`):** Classe `BaseStorageEngine` contendo as regras de transporte `save_backup()` e de expurgo `apply_gfs_retention()`.
- **Implementação (`local.py`):** Responsável por encapsular arquivos SQL e pastas extras num contêiner TAR comprimido com ZSTD (`.pgb`), movendo para destinos finais (HD local ou SMB) aplicando ativamente o histórico rotativo GFS.

### 3.4. Módulo de UI (`/ui`), SQLite e Tray Icon
- **Banco de Dados (SQLite):** As métricas e histórico de execução são persistidos localmente. Nenhuma inserção ou seleção vaza conteúdo sensível; todo o fluxo de I/O de colunas críticas passa pela camada de criptografia do `security.py`. Os dados são recuperados em memória estritamente na hora de popular a interface.
- **CustomTkinter & Pystray:** A interface atua de forma puramente reativa sem trancar processos da mainloop. O System Tray (*pystray*) é a entidade persistente no desktop, alimentada em background e consumindo arquivos em formato nativo do Windows (`.ico`) situados em `/src/assets/`.
