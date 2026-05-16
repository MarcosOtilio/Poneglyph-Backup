# Poneglyph Backup - Especificação do Sistema (SDD)

## 1. Visão Geral
O **Poneglyph Backup** é uma solução de backup open-source (Licença MIT) desenvolvida em Python para ambientes corporativos Windows. Focado em resiliência e integridade, o sistema automatiza rotinas de backup de bancos de dados (inicialmente SQL Server via driver pyodbc 32-bits) executando validações severas antes das cópias, provendo criptografia para credenciais, e gestão de expurgo inteligente via retenção GFS (Grandfather-Father-Son).

## 2. Histórias de Usuário (User Stories)
- **US01:** Como administrador de banco de dados, quero que a ferramenta valide a integridade do banco (DBCC CHECKDB) antes da compressão. Caso aprovado, o dump deve ser comprimido (ZSTD) e salvo exclusivamente com a extensão proprietária e mascarada **`.pgb`** (Poneglyph Backup Package).
- **US02:** Como usuário do sistema, quero que a aplicação execute assincronamente em segundo plano no *System Tray*, alternando seu ícone (em formato nativo `.ico` armazenado dinamicamente em `/src/assets/`) para refletir estados (Standby, Progresso, Erro Crítico), para acompanhamento não obstrusivo.
- **US03:** Como gestor de TI, quero aplicar políticas de retenção GFS em destino de armazenamento (local ou rede mapeada), para otimização de disco sem perder o histórico essencial (Diário, Semanal e Mensal).
- **US04:** Como especialista em segurança, exijo que as credenciais sensíveis (senhas do banco) persistidas no arquivo de configuração local estejam fortemente criptografadas em repouso.
- **US05:** Como sysadmin, preciso que o aplicativo injete seu atalho nativo no diretório `shell:startup` exigindo elevação administrativa (UAC), de modo que funcione e possa criar regras de permissões restritas em pastas (ACLs para evitar Ransomware) mesmo em versões customizadas como o Windows Lite.

## 3. Critérios de Aceite da Interface Gráfica (UI)
A interface deve ser construída em `CustomTkinter`, responsiva, com visual limpo e suporte aos temas (Light/Dark/System). Deve possuir 3 abas essenciais:

### 3.1. Aba: "Dashboard"
- **Critério 1:** Deve apresentar o status global em tempo real (Sincronizado com o *Tray Icon*).
- **Critério 2:** Dashboard visual sumarizando o histórico de sucesso/falha dos últimos ciclos de backup.
- **Critério 3:** Deve conter os controles interativos primários: "Executar Manualmente", "Parar" e "Exibir Logs".
- **Critério 4:** Indicador evidente informando data/hora do "Próximo Backup Agendado".

### 3.2. Aba: "Conexões/Drivers"
- **Critério 1:** Formulário de credenciais JDBC/ODBC com campos para Host, Porta, Instância, Usuário e Senha.
- **Critério 2:** O campo "Senha" não pode persistir em texto limpo; o botão "Salvar" deve encriptá-lo (Fernet) antes de gravar em disco.
- **Critério 3:** Botão interativo "Testar Conexão", retornando validação síncrona visual em caso de sucesso/falha com o driver `pyodbc`.
- **Critério 4:** Seletor de `StorageEngine` onde o usuário aponta o diretório destino (HD local ou pasta de rede) para o armazenamento dos `.bak`/`.zip`.

### 3.3. Aba: "Frequência e GFS"
- **Critério 1:** Configuração intuitiva da rotina de agendamento: seleção entre diário (horário exato), semanal (dias da semana) ou mensal (dia específico).
- **Critério 2:** Controles numéricos para a contagem do algoritmo de expurgo (GFS): Quantos Diários (Filhos), Semanais (Pais) e Mensais (Avôs) manter de forma rotativa.
- **Critério 3:** Um toggle obrigatório "Exigir DBCC CHECKDB" e a exibição configurável do "Timeout da Conexão" (default 3600s), garantindo que grandes volumes não quebrem o canal ODBC durante validações demoradas.

## 4. Conformidade LGPD e Auditoria
- **Criptografia em Repouso:** As senhas da string de conexão (ODBC) serão cifradas pela biblioteca `cryptography` (algoritmo Fernet) de maneira determinística, protegendo o arquivo `config.json`/`.ini` contra acessos de usuários de baixo privilégio.
- **Banco de Dados Local (Auditoria):** O histórico transacional e métricas (sucessos, falhas, volumetria) serão armazenados em um banco **SQLite** local. Em respeito à LGPD e melhores práticas de segurança, as colunas contendo dados sensíveis serão cifradas em repouso usando `security.py` (Fernet) antes de cada comando `INSERT`, sendo decifradas sob demanda apenas na renderização da interface gráfica (Dashboard).
- **Ransomware Protection (ACL):** Utilizando o manifesto `requireAdministrator`, a Thread de backup mudará as permissões NTFS do diretório destino do backup, bloqueando alterações/exclusões provindas de usuários sem privilégio total após a inserção do arquivo no destino.

## 5. Isenção de Responsabilidade (Disclaimer MIT)
O software "Poneglyph Backup" é distribuído na condição "como está" (*as is*), sem garantias de qualquer natureza, sejam expressas ou implícitas, incluindo mas não se limitando a garantias de comercialização, adequação a um propósito específico ou não violação. Em hipótese alguma os autores ou detentores de direitos autorais assumirão responsabilidades sobre perda de dados, corrupção, indisponibilidade ou demais danos resultantes de má configuração ou falhas inerentes ao uso deste sistema. O uso em ambiente de produção exige testes prévios, homologação estrita e configuração consciente pelo administrador responsável.
