# Poneglyph Backup - Documento de Arquitetura

## 1. Visão Geral da Arquitetura
O Poneglyph Backup adota uma arquitetura modular baseada nos princípios **SOLID**, visando extrema desacoplagem. A Interface Gráfica (UI), as Regras de Negócio (Core), as Conexões com Bancos de Dados (Drivers) e os Destinos de Backup (Storage) operam de forma isolada, comunicando-se exclusivamente via injeção de dependências e eventos assíncronos.

## 2. Restrições Físicas de Infraestrutura
Conforme as diretrizes do ambiente operacional corporativo, as seguintes políticas são obrigatórias:

- **Interpretador Alvo:** Todas as execuções, testes e processos de compilação devem utilizar explicitamente o binário localizado em `C:\Python38-32\python.exe`. Isto garante a ponte correta em escopo x86 (32 bits) para drivers ODBC legados do SQL Server e drivers compatíveis de 32 bits no ambiente SysWOW64.
- **Estratégia de Build (PyInstaller & Nuitka):** O sistema agora provê duas opções oficiais de compilação a partir da raiz: (1) **PyInstaller OneFile Mode** (`build.bat` / `simple_build.bat`), que encapsula o executável e seus binários embutidos de forma totalmente autônoma em um único arquivo `.exe` protegido com UAC manifest; (2) **Compilador Nuitka C++** (`build_nuitka.bat`), que traduz o código Python diretamente para instruções nativas em C++, otimizando performance e ofuscando reversão de código de forma militar.
- **Dinamismo de Caminhos (Anti-Hardcoding):** Fica proibido fixar caminhos estáticos em qualquer camada. O sistema de arquivos interno (`config.py`) usará `pathlib.Path(__file__).resolve().parent` e consultará o gancho de extração do PyInstaller (`sys._MEIPASS`) dinamicamente. Esta regra blinda o aplicativo contra falhas de acesso aos ícones e banco de dados local quando o usuário renomear ou mover a pasta distribuível.

## 3. Diagrama de Módulos e Componentes

### 3.1. Módulo Core (`/core`)
É a engrenagem principal da aplicação, orquestrando fluxos e blindando a segurança.
- **`orchestrator.py`:** Classe singleton que gerencia o ciclo de vida global. Ela instancia o Driver, dispara a validação de integridade (DBCC), agrupa múltiplos dumps em lote, envia os arquivos em lote ao Storage Engine em um pacote único, valida a compatibilidade entre motor do pacote e motor da conexão antes do Restore, e executa uma rotina rígida de **Safety Backup** automático em `C:\Users\Public\PoneglyphTemp\SafetyBackups` antes de autorizar qualquer operação destrutiva. Registra o **tempo de execução** (cronômetro) de cada ciclo de backup nos logs de auditoria SQLite.
- **`scheduler.py`:** Thread paralela (`daemon`) que avalia as janelas de manutenção cadastradas na interface e dispara jobs proativamente.
- **`security.py`:** Módulo de segurança atuando em dois níveis: (1) Chamadas Win32 API para aplicar *Access Control Lists* (ACLs) anti-ransomware nos backups; (2) Provedor de chaves Fernet para criptografar strings de conexão e os dados sensíveis inseridos no banco SQLite de auditoria.
- **`config.py`:** Gerencia as configurações globais (JSON) e delega a aplicação de auto-start para o `StartupManager`, mantendo `config.json` como fonte de verdade para `start_with_windows` e `start_minimized`.
- **`startup.py`:** Gerencia a inicialização automática robusta no Windows. Como o executável final é empacotado com UAC/admin, o mecanismo primário é uma tarefa do Agendador de Tarefas (`ONLOGON`, `RunLevel=HIGHEST`, delay de 30s). `HKCU\Run` e `shell:startup` ficam como fallbacks que acionam a tarefa via `schtasks /Run`, evitando que o Windows bloqueie a inicialização por tentativa direta de elevar no logon.
- **`update_checker.py`:** Verifica atualizacoes em background usando um manifest JSON publico no GitHub, compara versoes semanticamente, grava cache local e nunca executa binarios remotos. A atualizacao da etapa atual se limita a abrir a release oficial no navegador.
- **`version.py`:** Centraliza `APP_VERSION`, canal e URLs oficiais do repositorio para evitar versoes divergentes entre UI, manifest e build.
- **`driver_installer.py`:** Gerencia o provisionamento e instalação silenciosa de drivers ODBC 18 (x86 e x64) a partir dos recursos embutidos em `/assets/drivers` utilizando consulta e verificação de registro local.


### 3.2. Módulo de Drivers (`/drivers`)
- **Abstração (`base.py`):** Define a classe base abstrata `BaseBackupEngine` exigindo métodos como `validate_integrity()` e `export()`.
- **Implementação SQL Server (`sql_server.py`):** Instância concreta que utiliza `pyodbc` 32-bits para lançar queries `BACKUP DATABASE` nativas e rodar validações estruturais no servidor alvo.
- **Implementação MongoDB (`mongo.py`):** Instância concreta baseada em `pymongo` (v3.13.0) que detecta a wire-version do servidor e se conecta de forma isolada, gerindo de forma transparente backups lógicos compatíveis de MongoDB v3.0 até v8.0.

### 3.3. Módulo de Storage (`/storage`)
- **Abstração (`base.py`):** Classe `BaseStorageEngine` contendo as regras de transporte `save_backup()` e de expurgo `apply_gfs_retention()`.
- **Implementação (`local.py`):** Responsável por agrupar os backups temporários de múltiplos bancos em um contêiner TAR comprimido com ZSTD em lote (`.pgb`) associado ao perfil de conexão, otimizando a taxa de compressão e reduzindo a fragmentação no disco destino (HD local ou SMB). O contêiner inclui um manifesto interno com motor de origem, bancos e payloads. No Restore, a camada de storage permite leitura segura desse manifesto antes da extração completa e também detecta arquivos MongoDB legados pela assinatura do `mongodump --archive`, reduzindo o risco de restore no motor incorreto.

### 3.4. Estratégia de Compressão e Portabilidade
- **ZSTD Nível 3 (Balanceado):** O compressor usa o nível 3 do Zstandard, que é o padrão da biblioteca e oferece boa relação entre velocidade e tamanho para rotinas recorrentes. A escolha favorece previsibilidade operacional em servidores de produção.
- **Evolução Recomendada:** Para reduzir ainda mais o tamanho dos backups, a arquitetura comporta a adição de perfis configuráveis de compressão no Storage Engine. Níveis ZSTD mais altos tendem a comprimir melhor, mas aumentam CPU e tempo de janela. Para SQL Server, também é possível avaliar compressão nativa no comando `BACKUP DATABASE`, reduzindo o `.bak` antes do envelope `.pgb`. A opção mais segura é expor perfis como `Rápido`, `Balanceado` e `Arquivo`, mantendo `Balanceado` como padrão.
- **Manifesto PGB:** O arquivo `PONEGLYPH-MANIFEST.json` dentro do pacote `.pgb` é tratado como metadado operacional do envelope. Ele não substitui validações do banco, mas permite decisões de segurança antes do Safety Backup e antes do Restore.
- **Portabilidade e Configuração via CLI:** O ponto de entrada principal (`src/main.py`) provê comandos para administração silenciosa e automação via RMM. Além do `--import` para novos perfis, o sistema aceita `--set-global` e `--set-conn` com suporte a caminhos aninhados por dot-notation (ex: `file_backup.enabled=true`) e criptografia automatizada de senhas na chave local.


### 3.5. Módulo de UI (`/ui`), SQLite e Tray Icon
- **Banco de Dados (SQLite):** As métricas e histórico de execução são persistidos localmente. Nenhuma inserção ou seleção vaza conteúdo sensível; todo o fluxo de I/O de colunas críticas passa pela camada de criptografia do `security.py`. Os dados são recuperados em memória estritamente na hora de popular a interface.
- **CustomTkinter & Pystray:** A interface atua de forma puramente reativa sem trancar processos da mainloop. O System Tray (*pystray*) é a entidade permanente. **Nota Importante:** Todas as requisições de rede e conexões (como testes de banco e Discovery) são processadas em Threads assíncronas isoladas, evitando que o CustomTkinter congele a interface sob cenários de DNS indisponível ou queda de servidores dos clientes.
- **Dashboard Repaginado de Alta Fidelidade**: O painel principal do aplicativo foi transformado em um Dashboard completo que exibe 4 Cards de KPI em tempo real (Total Armazenado, Taxa de Sucesso estatística, Perfis Ativos cadastrados e Status de integridade do Core). Possui também um Grafo Dinâmico de Topologia de Fluxo de Dados que reflete as Origens (motores ativos/pastas), o duto de processamento e os Destinos físicos blindados do perfil selecionado.
- **Auditoria de Eventos de Segurança**: Uma lista minimalista de alto contraste exibe os 3 logs de execução mais recentes com badges coloridos e estilizados de status (`[SUCESSO]`, `[FALHA]`, etc.) na parte inferior do Dashboard, permitindo monitoramento rápido.
- **Locks e Debouncing de UI**: Para garantir a consistência das transações e segurança de I/O em disco, todas as operações que alteram estados ou realizam backups e restores no orquestrador (Banco de Dados e Arquivos) travam reativamente todos os botões de execução e alteração de I/O na interface (incluindo expurgos e restores) para prevenir cliques múltiplos ou execuções simultâneas concorrentes.
- **Auto-salvamento Globais Reativo**: Na aba de Configurações Globais, a interface adota um modelo reativo ("Salvar alterações automaticamente ao alterar") que persiste as modificações no arquivo `config.json` e ajusta os atalhos de inicialização oculta do Windows em tempo real de forma assíncrona, eliminando a necessidade de cliques manuais em botões de salvar.
- **Sobre e Atualizacoes:** A aba Configuracoes possui um modal dedicado para versao instalada, changelog local/remoto e verificacao manual de atualizacao. O conteudo inicial vem de `src/assets/changelog.json`; o manifest remoto e cache local atualizam a visualizacao quando disponiveis.
- **CTkTextbox (Bancos):** Para suportar a visualização legível de múltiplos bancos em batch, o campo de seleção de bases adota uma exibição vertical utilizando quebra de linha física ao invés do input linear padrão.
- **Status Global (Wrapping):** O card de status global, posicionado na aba Backup, utiliza `wraplength` para quebra automática de textos longos sem ocultação de informações.
- **Presets de Agendamento:** O cronograma automático dispõe de botões de intervalo rápido (1h, 2h, 3h, 4h, 6h, 8h, 12h) que preenchem automaticamente a lista de horários, eliminando cadastro manual repetitivo.
