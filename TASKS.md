# Poneglyph Backup - Kanban de Implementação de Tarefas

> Documento histórico da versão 2.x. A versão 3 está descrita em [ARCHITECTURE.md](ARCHITECTURE.md).

Abaixo estão enumeradas as frentes de trabalho para a construção sistêmica seguindo a abordagem Spec-Driven Development (SDD). 

## Fase 1: Setup Ambiental, Infraestrutura e Assets
- [x] **1.1 Inicialização e Ambiente Virtual:** Inicializar o ambiente apontando para o interpretador local via comando `C:\Python38-32\python.exe -m venv venv`.
- [x] **1.2 Instalação de Dependências:** Adicionar as bibliotecas estritas em `requirements.txt`: `pyodbc`, `customtkinter`, `cryptography`, `pystray`, `pyinstaller`, `pytest`, instalando através do binário x86 (`venv\Scripts\pip.exe`).
- [x] **1.3 Estrutura de Pastas e Caminhos Dinâmicos:** Criar estrutura `/src`, `/tests`, o diretório de ativos `/src/assets`, e implementar em `src/config.py` a lógica Anti-Hardcoding utilizando `sys._MEIPASS` e `pathlib` para serialização de JSON.
- [x] **1.4 Ativos Visuais (Icons):** Inserir ícones estáticos no formato `.ico` nativo do Windows (`standby.ico`, `progress.ico`, `alert.ico`) alocados na pasta de assets. *(Finalizado via script de geração vetorial Pillow).*

## Fase 2: Construção do Core de Segurança, Logs e Drivers
- [x] **2.1 Segurança Fernet (Repouso):** Implementar `src/core/security.py`, gerenciando chaves no HKLM e unificando cifra e decifra.
- [x] **2.2 Banco de Dados de Logs (SQLite):** Criar gerenciador de persistência local SQLite blindando dados sensíveis antes do insert.
- [x] **2.3 Interfaces de Drivers e Storage:** Desenhar as interfaces e implementar as instâncias `SQLServerBackupEngine` (DBCC CHECKDB) e `LocalStorageEngine` (ZSTD).

## Fase 3: Regras de Negócio, GFS e Orquestrador
- [x] **3.1 Lógica de Expurgo GFS:** Construir o algoritmo Grandfather-Father-Son no motor Regex (`GFSRetentionEngine`).
- [x] **3.2 Daemon de Agendamento:** Criar background loop validando o *relógio do sistema* contra as predefinições de usuário. Implementado via classe residente `ScheduleDaemon` rodando a cada 30 segundos.
- [x] **3.3 O Orquestrador (Facade):** Montar o `Orchestrator` ligando inicio do backup -> Driver -> Validação DBCC -> Exportação -> Storage -> Auditoria com Mutex.

## Fase 4: Integração de Interface (CustomTkinter)
- [x] **4.1 Root App:** Desenvolver o `src/ui/app.py` configurando a janela base `CTk` respeitando temas Dark/Light.
- [x] **4.2 Aba "Dashboard":** Construir layout central consumindo requisições do SQLite decifradas on-the-fly, atrelando os botões manuais à API do Orchestrator e enviando alertas modais agressivos Win32.
- [x] **4.3 Aba "Conexões/Drivers":** Formulários 100% desenhados injetando o Host, Usuario e Senha na cifra LGPD ao gravar no config.json.
- [x] **4.4 Aba "Frequência e GFS":** Interface preenchida com Switch de DBCC, campos das janelas Cronológicas (GFS limits) e controle de hora.

## Fase 5: Integrações Nativas SO (Windows API)
- [x] **5.1 System Tray Icon:** Codificar módulo `pystray` ativando e alternando em runtime, enviando balões de pop-up nativos.
- [x] **5.2 Start-up Nativo (Windows Lite/Normal):** Configurar injeção OLE de atalhos em `shell:startup` acoplando a flag stealth `--minimized`.
- [x] **5.3 Win32 ACL Protection (Anti-Ransomware):** Chamadas blindando DACLs NTFS com bloqueio estrito à permissão administrativa e SYSTEM.

## Fase 6: Automação de Build e Testes
- [x] **6.1 Cobertura de Privacidade (LGPD):** Elaborar testes unitários em Pytest provando a ofuscação de dados no disco (TestSecurity).
- [x] **6.2 Mocking de Expurgo e DB:** Validar algoritmo purificador com geração massiva de arquivos mockados retroativos (TestGFS).
- [x] **6.3 Script de Build Automático (`build.bat`):** Escrever script DOS automatizando flags de UAC e agregação `--onefile` de forma autônoma para distribuição 32-bits (retrocompatível).
- [x] **6.4 Compilação Alternativa via Nuitka (`build_nuitka.bat`):** Criar script automatizado utilizando o compilador Nuitka C++ para ofuscação avançada e performance nativa.
- [x] **6.5 Blindagem Assíncrona de I/O na UI:** Refatorar todos os canais de conexão bloqueantes na CustomTkinter para Threads dedicadas, mitigando congelamentos do software.

## Fase 7: Portabilidade, Batching e Deploy
- [x] **7.1 Importação/Exportação de Perfis (GUI):** Adicionar botões na interface para exportar configurações de conexões para um arquivo JSON externo, e para importar configurações de um JSON, facilitando o deploy em novos clientes.
- [x] **7.2 CLI Import Automático:** Implementar suporte via linha de comando (`poneglyph.exe --import config_cliente.json`) para automatizar a injeção do perfil durante instalações silenciosas.
- [x] **7.3 Engine Multi-Banco Batch (PGB Único):** Refatorar o orquestrador e a `LocalStorageEngine` para consolidar múltiplos dumps em um único arquivo `.pgb` (ZSTD), tirando proveito máximo do dicionário de compressão global do TAR.
- [x] **7.4 CTkTextbox Vertical Grid:** Reconstruir UI de seleção de bases para suportar listagens e visualizações verticais estéticas de múltiplos bancos em lote via checkboxes modais.
- [x] **7.5 Safety Backup Preventivo Automático:** Criar rotina atômica no `execute_restore_batch` que extrai uma cópia do banco ativo antes de injetar as tabelas do restore.
- [x] **7.6 Motor MongoDB Estável:** Desenvolver e embarcar o driver para MongoDB atendendo redundância ampla de servidores corporativos de 3.0 até 8.0 estável.

## Fase 8: Polimento de UX e Telemetria
- [x] **8.1 Cronômetro de Execução (Elapsed Timer):** Injetar `time.time()` no pipeline de backup para registrar o tempo total de cada ciclo nos logs de auditoria (ex: `Tempo: 2m 35s`).
- [x] **8.2 Presets de Agendamento Rápido:** Adicionar barra de botões (1h, 2h, 3h, 4h, 6h, 8h, 12h) na aba Automação que preenchem automaticamente a lista de horários, eliminando cadastro manual repetitivo.
- [x] **8.3 Status Global com Wrapping:** Remover altura fixa do card de Status Global na aba Backup e habilitar `wraplength` para quebra automática de textos longos sem ocultação.
- [x] **8.4 Listagem Vertical no Card Fonte:** O card de origem na aba Backup agora renderiza os bancos em múltiplas linhas quando há mais de um configurado, evitando truncamento de nomes.
- [x] **8.5 DynamicListFrame Compacto:** Reduzir a altura do scrollable frame dos DynamicListFrame (Destinos e Extras) de 100px para 70px para otimizar espaço vertical na aba Conexões.
- [x] **8.6 Provisionamento Silencioso de Drivers:** Implementar o `ODBCDriverInstaller` para detecção inteligente de driver ODBC 18 e execução silenciosa de MSI x86/x64 no boot.
- [x] **8.7 Validação Pre-flight de Socket TCP:** Introduzir checagem instantânea de socket de 2s para conexões MS SQL Server para evitar timeouts acumulativos e travamentos de UI.
- [x] **8.8 Script de Instalação InnoSetup:** Desenvolver script de geração do instalador unificado (.iss) com suporte a portabilidade, startup furtivo e limpeza robusta na desinstalação.
- [x] **8.9 Dashboard Repaginado de Alta Fidelidade (Rich Aesthetics):** Central de comando contendo 4 cards de KPIs dinâmicos em tempo real (Armazenamento consolidado, Taxa de sucesso real de logs, Perfis ativos, Status do Core) e Grafo Dinâmico de Topologia de Fluxo de Dados (Origem Ativa, Tubo Shield com status de processamento e Destinos).
- [x] **8.10 Auditoria Visual de Eventos de Segurança:** Painel de auditoria integrado que exibe os 3 logs mais recentes com badges coloridos e estilizados de status (`[SUCESSO]`, `[FALHA]`, etc.) na base do Dashboard.
- [x] **8.11 Proteção Anti-Cliques e Concorrência (Debouncing):** Bloqueio total e reativo dos botões de execução manual de backup, restore e expurgo de expurgos enquanto uma transação I/O ativa está em andamento (no estado `PROGRESS`).
- [x] **8.12 Auto-salvamento Globais Reativo:** Introdução do modelo de auto-salvamento para Switches de configurações globais reativos que persistem as modificações em `config.json` e ajustam atalhos de inicialização em tempo real de forma assíncrona, eliminando botões manuais obsoletos.

## Fase 9: Blindagem de Restore e Metadados de Pacote
- [x] **9.1 Safety Backup em diretório público:** Alterar a rotina preventiva de Restore para gravar em `C:\Users\Public\PoneglyphTemp\SafetyBackups`, evitando falhas de permissão em `Program Files` quando o arquivo é criado pelo serviço do SQL Server.
- [x] **9.2 Logs T-SQL com erro original:** Preservar a mensagem original do SQL Server em falhas de `BACKUP DATABASE`, incluindo códigos, caminho e erro de sistema operacional.
- [x] **9.3 Manifesto interno do PGB:** Incluir `PONEGLYPH-MANIFEST.json` dentro de novos pacotes `.pgb`, registrando motor de origem, bancos e payloads.
- [x] **9.4 Proteção Anti-Restore Cruzado:** Bloquear Restore quando o motor do pacote não coincide com o motor da conexão selecionada, antes do Safety Backup e antes de qualquer operação destrutiva.
- [x] **9.5 Compatibilidade com pacotes legados MongoDB:** Detectar payloads `mongodump --archive` sem manifesto por assinatura binária e impedir uso acidental em conexão SQL Server.
- [x] **9.6 Testes de manifesto e detecção de motor:** Adicionar cobertura automatizada para manifesto PGB e identificação de archive MongoDB.

## Fase 10: Otimização de Compressão
- [ ] **10.1 Perfis ZSTD configuráveis:** Expor perfis de compressão (`Rápido`, `Balanceado`, `Otimizado`, `Ultra-Otimizado`) mantendo o nível balanceado como padrão seguro.
- [ ] **10.2 Benchmark de pacotes reais:** Medir tamanho final, tempo de compressão e tempo de restore em dumps SQL Server e MongoDB representativos antes de elevar o nível padrão.
- [ ] **10.3 Política por tipo de agenda:** Permitir compressão mais agressiva em rotinas mensais ou externas sem impactar backups horários.
- [ ] **10.4 Compressão nativa SQL Server opcional:** Avaliar `BACKUP DATABASE ... WITH COMPRESSION` como opção configurável para reduzir o `.bak` antes do envelope `.pgb`.

## Fase 11: Robustez de Inicializacao com Windows
- [x] **11.1 Task Scheduler Elevado:** Substituir o auto-start direto por tarefa agendada `ONLOGON` com `RunLevel=HIGHEST`, adequada para executavel `requireAdministrator`.
- [x] **11.2 Fallbacks nao destrutivos:** Regravar `HKCU\Run` e `shell:startup` para chamarem `schtasks /Run` da tarefa oficial, em vez de iniciar diretamente o `.exe` elevado.
- [x] **11.3 Respeito a configuracao global:** Centralizar `start_with_windows` e `start_minimized` no `StartupManager`, evitando recriacao de auto-start quando o usuario desativa a opcao.
- [x] **11.4 Diagnostico persistente:** Criar log de runtime em `poneglyph.log` e snapshot `startup-health.json` sob `C:\ProgramData\PoneglyphBackup\logs` com fallback para `%LOCALAPPDATA%`.
- [x] **11.5 Testes automatizados:** Cobrir criacao da tarefa elevada, fallbacks por `schtasks /Run`, remocao completa e compatibilidade com chamadas antigas.

## Fase 12: Sobre, Changelog e Atualizacoes
- [x] **12.1 Versao centralizada:** Criar `src/version.py` com versao atual, canal e URLs oficiais do GitHub.
- [x] **12.2 Changelog interno:** Empacotar `src/assets/changelog.json` como fallback offline.
- [x] **12.3 Manifest remoto:** Criar `update-manifest.json` para publicacao no GitHub e consumo pelo app.
- [x] **12.4 Update Checker:** Implementar verificacao de manifest com timeout, limite de tamanho, validacao de schema e cache local.
- [x] **12.5 Modal Sobre:** Adicionar botao em Configuracoes com versao instalada, changelog, status e botoes Verificar/Atualizar.
- [x] **12.6 Testes automatizados:** Cobrir comparacao de versoes, manifest remoto, cache e fallback local.
