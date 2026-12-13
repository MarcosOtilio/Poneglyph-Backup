# Poneglyph Backup - Especificação do Sistema (SDD)

> Documento histórico da versão 2.x. A versão 3 está descrita em [ARCHITECTURE.md](ARCHITECTURE.md).

## 1. Visão Geral
O **Poneglyph Backup** é uma solução de backup open-source (Licença MIT) desenvolvida em Python para ambientes corporativos Windows. Focado em resiliência e integridade, o sistema automatiza rotinas de backup de bancos de dados (SQL Server e MongoDB) executando validações severas antes das cópias, provendo criptografia para credenciais, e gestão de expurgo inteligente via retenção GFS (Grandfather-Father-Son).

## 2. Histórias de Usuário (User Stories)
- **US01:** Como administrador de banco de dados, quero que a ferramenta valide a integridade do banco (DBCC CHECKDB / MongoDB Validate) antes da compressão. Caso aprovado, o dump deve ser comprimido (ZSTD) e salvo exclusivamente com a extensão proprietária e mascarada **`.pgb`** (Poneglyph Backup Package).
- **US02:** Como usuário do sistema, quero que a aplicação execute assincronamente em segundo plano no *System Tray*, alternando seu ícone (em formato nativo `.ico` armazenado dinamicamente em `/src/assets/`) para refletir estados (Standby, Progresso, Erro Crítico), para acompanhamento não obstrutivo.
- **US03:** Como gestor de TI, quero aplicar políticas de retenção GFS em destino de armazenamento (local ou rede mapeada), para otimização de disco sem perder o histórico essencial (Diário, Semanal e Mensal).
- **US04:** Como especialista em segurança, exijo que as credenciais sensíveis (senhas do banco) persistidas no arquivo de configuração local estejam fortemente criptografadas em repouso.
- **US05:** Como sysadmin, preciso que o aplicativo seja iniciado automaticamente no logon do Windows de forma elevada e confiável, mesmo sendo empacotado com `requireAdministrator`, mantendo execução oculta/minimizada no System Tray e protegendo pastas com ACLs anti-ransomware.
- **US06:** Como operador de banco de dados, quero um botão de Restauração Física capaz de descompactar pacotes `.pgb` multicontêiner e injetar todos os bancos automaticamente sem me obrigar a escolher cada banco em inputs manuais individuais. E exijo que o sistema tire uma **cópia preventiva automática de segurança** (Safety Backup) em diretório público acessível ao serviço do banco antes de sobrescrever dados ativos.
- **US07:** Como arquiteto, desejo poder configurar a injeção de Arquivos e Pastas Adicionais (`extras`) dentro do contêiner de backup `.pgb` (formato TAR+ZSTD) que pode ser aberto nativamente com 7-Zip ou WinRAR.
- **US08:** Como DevOps, desejo uma arquitetura multi-engine nativa com retrocompatibilidade completa para **MongoDB** (v3.0 até v8.0), permitindo dumps estruturados via mesmo pipeline de segurança.
- **US09:** Como operador, quero que o Restore valide o motor do pacote antes de qualquer operação destrutiva, impedindo acidentalmente restaurar um backup MongoDB em uma conexão SQL Server ou um backup SQL Server em uma conexão MongoDB.
- **US10:** Como sysadmin, desejo configurar e personalizar as configurações globais e específicas de conexões diretamente via linha de comando (CLI), com suporte a alteração de chaves aninhadas (dot-notation) e criptografia de senhas em tempo de gravação, para possibilitar implantação e manutenção automatizada via RMM.
- **US11:** Como usuario final, quero visualizar a versao instalada, consultar o changelog mais recente e verificar se existe nova versao no GitHub, para decidir conscientemente quando atualizar o aplicativo.


## 3. Critérios de Aceite da Interface Gráfica (UI)
A interface deve ser construída em `CustomTkinter`, responsiva, com visual limpo e suporte aos temas (Light/Dark/System). Deve possuir as seguintes abas essenciais:

### 3.1. Aba: "Backup (Dashboard)"
- **Critério 1:** Card de **Status Global** posicionado no topo com `wraplength` para quebra automática de textos longos, sem ocultar informações.
- **Critério 2:** Dashboard repaginado com **4 Cards de KPI** em tempo real: Espaço Consolidado Armazenado, Taxa de Sucesso (baseada no histórico local SQLite de auditoria), Perfis Cadastrados ativos e Status de integridade do Core.
- **Critério 3:** Grafo Dinâmico de **Topologia de Fluxo de Dados** que representa a conexão ativa conectando graficamente a Origem Ativa (motores ou diretórios), o Tubo do Core Poneglyph e os Destinos Blindados do perfil em tempo real.
- **Critério 4:** Auditoria Visual de **Eventos de Segurança** integrada na base do Dashboard exibindo os 3 logs mais recentes com badges coloridos e estilizados de status (ex: `[SUCESSO]`, `[FALHA CRÍTICA]`).
- **Critério 5:** Proteção contra Cliques Múltiplos e Concorrência de I/O: Bloqueia reativamente todos os botões de execução manual, restore e expurgo na interface sempre que o Orquestrador assume o estado de `PROGRESS`.
- **Critério 6 (Cronômetro):** O sistema registra o tempo de execução (ex: `2m 35s`) de cada ciclo de backup nos logs de auditoria, permitindo análise de performance.
- **Critério 7 (Auto-salvamento Globais):** A aba de Configurações Globais adota um modelo reativo ("Salvar alterações automaticamente ao alterar") que persiste as modificações no arquivo `config.json` e ajusta os atalhos de inicialização oculta do Windows em tempo real de forma assíncrona, eliminando a necessidade de botões manuais de salvar.

### 3.2. Aba: "Conexões/Drivers"
- **Critério 1:** Formulário de credenciais com campos organizados linearmente (Perfil, Host, Porta, Usuário, Senha, Instância e Bancos).
- **Critério 2:** O campo "Senha" não pode persistir em texto limpo; o botão "Salvar" deve encriptá-lo (Fernet) antes de gravar em disco.
- **Critério 3:** Auto-Discovery via botão de busca inteligente: Conecta no banco e exibe um modal dinâmico de checkboxes permitindo selecionar múltiplos bancos, organizando-os em uma lista com disposição vertical no campo de texto de bancos (`CTkTextbox`).
- **Critério 4:** Seletor de `StorageEngine` onde o usuário aponta o diretório destino (HD local ou pasta de rede) para o armazenamento dos pacotes.
- **Critério 5 (Thread Shield):** Todos os testes de conexões e rotinas manuais de backup rodam em background para evitar loops de freeze na interface gráfica se o servidor do cliente estiver inacessível.

### 3.3. Aba: "Automação e GFS"
- **Critério 1:** Configuração intuitiva da rotina de agendamento com **presets de intervalo rápido** (1h, 2h, 3h, 4h, 6h, 8h, 12h) que preenchem automaticamente a lista de horários, eliminando cadastro manual repetitivo.
- **Critério 2:** Controles numéricos para a contagem do algoritmo de expurgo (GFS): Quantos Diários (Filhos), Semanais (Pais) e Mensais (Avôs) manter de forma rotativa.
- **Critério 3:** Um toggle obrigatório "Exigir DBCC CHECKDB" e a exibição configurável do "Timeout da Conexão" (default 3600s), garantindo que grandes volumes não quebrem o canal durante validações demoradas.

### 3.4. Critérios de Restore Seguro
- **Critério 1:** Todo pacote `.pgb` novo deve carregar um manifesto interno com o motor de origem, bancos incluídos e payloads gerados.
- **Critério 2:** Antes da extração completa, Safety Backup ou Restore, o sistema deve comparar o motor do pacote com o motor da conexão selecionada.
- **Critério 3:** Quando um pacote legado não possuir manifesto, payloads MongoDB em formato `mongodump --archive` devem ser detectados por assinatura binária e bloqueados em conexões SQL Server.
- **Critério 4:** O Safety Backup preventivo de SQL Server deve ser gravado em uma pasta pública acessível ao serviço do SQL Server, evitando destinos protegidos como `Program Files`.
- **Critério 5:** Falhas T-SQL de dump devem preservar o erro original do SQL Server no log para diagnóstico de permissão, caminho e I/O.

### 3.5. Critérios de Compressão
- **Critério 1:** O pacote `.pgb` deve usar compressão Zstandard em modo balanceado por padrão.
- **Critério 2:** A compressão padrão deve priorizar previsibilidade de tempo de execução em rotinas frequentes.
- **Critério 3:** Perfis futuros de compressão podem expor níveis mais altos para backups de arquivamento, desde que a interface deixe claro o custo de CPU e tempo.
- **Critério 4:** Em SQL Server, a compressão nativa do `BACKUP DATABASE` deve ser avaliada como opção configurável, não como mudança silenciosa do padrão.

### 3.6. Critérios de Inicializacao Robusta
- **Critério 1:** O auto-start deve usar o Agendador de Tarefas como mecanismo primário quando o aplicativo estiver empacotado, criando tarefa `ONLOGON` com `RunLevel=HIGHEST`.
- **Critério 2:** Entradas em `HKCU\Run` e `shell:startup` não devem apontar diretamente para o executável com UAC quando a tarefa agendada existir; devem apenas acionar `schtasks /Run` para a tarefa oficial.
- **Critério 3:** Desativar `start_with_windows` deve remover tarefa agendada, registro `HKCU\Run` e atalho de `shell:startup`, sem recriação indireta por chamadas antigas.
- **Critério 4:** Inicializações redundantes por fallback devem encerrar silenciosamente quando outra instância já estiver ativa, sem exibir pop-up no boot.
- **Critério 5:** Falhas e estado do provisionamento de boot devem ser rastreáveis em logs persistentes sob `C:\ProgramData\PoneglyphBackup\logs` quando disponível.

### 3.7. Critérios de Sobre, Changelog e Atualizacoes
- **Critério 1:** A aba Configuracoes deve possuir um botao **Sobre** que abre modal com versao instalada, status de atualizacao e changelog.
- **Critério 2:** O changelog local deve ser empacotado com o aplicativo para funcionar offline.
- **Critério 3:** Ao iniciar, o app deve tentar baixar `update-manifest.json` do GitHub em background, sem travar a interface.
- **Critério 4:** Em caso de falha de rede, o app deve usar cache local do manifest quando existir; caso contrario, deve exibir o changelog interno.
- **Critério 5:** O botao **Atualizar** deve abrir a release oficial no GitHub quando houver versao nova, sem executar update automatico nesta etapa.
- **Critério 6:** O manifest remoto deve ser validado por `schema_version`, tamanho maximo e campos obrigatorios antes de ser usado.

## 4. Conformidade LGPD e Auditoria
- **Criptografia em Repouso:** As senhas da string de conexão serão cifradas pela biblioteca `cryptography` (algoritmo Fernet) de maneira determinística, protegendo o arquivo `config.json` contra acessos de usuários de baixo privilégio.
- **Banco de Dados Local (Auditoria):** O histórico transacional e métricas (sucessos, falhas, volumetria, tempo de execução) serão armazenados em um banco **SQLite** local. Em respeito à LGPD e melhores práticas de segurança, as colunas contendo dados sensíveis serão cifradas em repouso usando `security.py` (Fernet) antes de cada comando `INSERT`, sendo decifradas sob demanda apenas na renderização da interface gráfica (Dashboard) e indexando a tag do motor utilizado (ex. `PASS (MongoDB) | Tempo: 2m 35s`).
- **Ransomware Protection (ACL):** Utilizando o manifesto `requireAdministrator`, a Thread de backup mudará as permissões NTFS do diretório destino do backup, bloqueando alterações/exclusões provindas de usuários sem privilégio total após a inserção do arquivo no destino.

## 5. Isenção de Responsabilidade (Disclaimer MIT)
O software "Poneglyph Backup" é distribuído na condição "como está" (*as is*), sem garantias de qualquer natureza, sejam expressas ou implícitas, incluindo mas não se limitando a garantias de comercialização, adequação a um propósito específico ou não violação. Em hipótese alguma os autores ou detentores de direitos autorais assumirão responsabilidades sobre perda de dados, corrupção, indisponibilidade ou demais danos resultantes de má configuração ou falhas inerentes ao uso deste sistema. O uso em ambiente de produção exige testes prévios, homologação estrita e configuração consciente pelo administrador responsável.
