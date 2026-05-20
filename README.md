# Poneglyph Backup 

[![License: MIT](https://shields.io)](https://opensource.org)
[![Python: 3.8 (32-bit)](https://shields.io)](https://python.org)
[![Platform: Windows](https://shields.io)](https://microsoft.com)

**Poneglyph Backup** é um utilitário open-source de proteção de dados de nível corporativo, projetado especificamente para ambientes Windows. Desenvolvido em Python 3.8 (32-bit), ele garante compatibilidade universal com arquiteturas legadas e modernas, atuando de forma autônoma como um guardião imutável dos seus bancos de dados **SQL Server** e **MongoDB** (v3.0 a v8.0).

---

## 🛡️ Diferenciais de Segurança e Conformidade

### 1. Proteção Extrema contra Ransomware (Imutabilidade Local)
Utilizando a API Win32 nativa (`win32security`), o aplicativo modifica dinamicamente as **DACLs (Access Control Lists)** NTFS do arquivo final comprimido e desativa a herança de permissões. O arquivo final `.pgb` é blindado com propriedades estritas de somente leitura (*Read-Only*). Nenhum processo ou malware em execução no escopo do usuário comum consegue modificar ou deletar os backups.

### 2. Segurança de Credenciais (Zero Texto-Plano)
Em total conformidade com as diretrizes da **LGPD**, nenhuma credencial de banco de dados ou string de conexão é salva em arquivos de configuração locais abertos. O sistema gera uma chave simétrica de alta segurança através da biblioteca `cryptography` (Fernet) e a armazena no escopo protegido **`HKEY_LOCAL_MACHINE` (HKLM)** do Registro do Windows. As senhas são descriptografadas estritamente em memória durante o runtime.

### 3. Auditoria Imutável (SQLite Cifrado)
O histórico de logs exposto no *Painel* é gerenciado por um banco de dados local **SQLite**. Para evitar que invasores manipulem os registros de auditoria ou exponham nomes de tabelas/bancos, todas as mensagens de erro e metadados confidenciais sofrem criptografia simétrica antes de serem inseridos via instrução SQL `INSERT`.

### 4. Integridade em Primeiro Lugar (Anti-Dumps Corruptos)
O motor de backup executa obrigatoriamente a varredura estrutural completa através da query `DBCC CHECKDB WITH NO_INFOMSGS, ALL_ERRORMSGS` antes de iniciar a extração. Se qualquer corrupção lógica ou física for detectada nas páginas do SQL Server, o processo é abortado imediatamente para preservar os históricos de backups anteriores intactos.

### 5. Auto-Discovery & Restauração Descomplicada
O Poneglyph abstrai o uso do SQL Server ao realizar varreduras automatizadas nos metadados (`sys.databases`), listando bancos sem a necessidade de preenchimento manual. O sistema também embarca uma rotina cirúrgica de Restauração Física com dupla validação anti-acidente para substituir bancos corrompidos diretamente pela interface, descompactando e injetando dumps (`.pgb` ou `.bak`) em tempo real. Antes de restaurar, o pacote é validado contra o motor da conexão selecionada, impedindo a aplicação acidental de um backup MongoDB em uma conexão SQL Server, ou vice-versa.

---

## 🚀 Recursos Principais

- **Abstração de Drivers (SOLID):** Core desacoplado por interfaces. Integrado nativamente ao **Microsoft SQL Server** via `pyodbc` e ao **MongoDB** (v3.0–v8.0) via `pymongo`, com timeouts granulares por operação e degradação graciosa na validação de integridade.
- **Retenção Avançada (GFS):** Algoritmo nativo baseado no modelo *Grandfather-Father-Son* (Manutenção inteligente de backups Diários, Semanais e Mensais) para economia de espaço.
- **Envelope Multi-Banco (TAR+ZSTD):** Consolidação de múltiplos dumps de bancos em um único contêiner TAR comprimido com **Zstandard (ZSTD)**, mascarado sob a extensão `.pgb`. O pacote inclui um manifesto interno (`PONEGLYPH-MANIFEST.json`) com motor, bancos e payloads, permitindo validações de restore antes de qualquer escrita no banco ativo.
- **Furtividade no Boot (Stealth Startup):** Inicialização automática oculta no System Tray com Task Scheduler elevado e fallbacks em `HKCU\Run`/`shell:startup`.
- **Inicializacao Robusta com UAC:** O auto-start usa o Agendador de Tarefas do Windows como mecanismo primario (`ONLOGON`, `RunLevel=HIGHEST`), evitando a falha comum de apps `requireAdministrator` iniciados diretamente por `shell:startup` ou `HKCU\Run`. As entradas de `shell:startup` e `HKCU\Run` passam a funcionar como fallbacks que chamam a tarefa agendada, e os diagnosticos ficam em `C:\ProgramData\PoneglyphBackup\logs`.
- **Central Sobre e Atualizacoes:** A aba Configuracoes possui uma janela Sobre com versao instalada, changelog interno, verificacao remota via GitHub e botao de atualizacao que abre a release oficial sem executar auto-update silencioso.
- **System Tray Inteligente:** Badge colorido (verde/azul/vermelho) gerado dinamicamente via `PIL` sobre a sua logomarca corporativa, indicando o status atual do robô na bandeja do sistema.
- **Dashboard Repaginado de Alta Fidelidade (Rich Aesthetics)**: Painel principal com 4 cards de KPIs dinâmicos (Espaço Consolidado, Taxa de Sucesso baseada em logs de auditoria, Perfis Cadastrados e Status do Core) e Grafo Dinâmico de Topologia de Fluxo de Dados (Origem Ativa, Tubo Shield com status de processamento e Destinos Blindados).
- **Auditoria de Eventos de Segurança**: Painel de atividades integrado que exibe os 3 logs de execução mais recentes com badges coloridos de status (`[SUCESSO]`, `[FALHA]`, etc.) na parte inferior do Dashboard.
- **Auto-salvamento Reativo de Configurações**: Salvamento instantâneo de configurações globais reativas e registro assíncrono de inicialização oculta do Windows em tempo de alteração de switches, eliminando a necessidade de botões manuais.
- **Proteção Anti-Cliques e Concorrência (Debouncing)**: Bloqueio total e reativo de todos os botões de execução, restore e expurgo da interface durante processos em andamento para evitar cliques múltiplos ou concorrência de I/O.
- **Presets de Agendamento Rápido:** Botões de intervalo (1h, 2h, 3h, 4h, 6h, 8h, 12h) que preenchem automaticamente o cronograma de backup, eliminando cadastro manual.
- **Cronômetro de Performance:** Cada ciclo de backup registra o tempo de execução nos logs de auditoria (ex: `Tempo: 2m 35s`), permitindo análise de performance.
- **Safety Backup Preventivo:** Antes de qualquer operação de Restore, o sistema cria automaticamente uma cópia de segurança do banco ativo em `C:\Users\Public\PoneglyphTemp\SafetyBackups`, evitando bloqueios comuns de escrita em `Program Files` quando o dump é criado pelo serviço do SQL Server.
- **Proteção Anti-Restore Cruzado:** Pacotes novos usam manifesto de motor; pacotes legados MongoDB sem manifesto ainda são identificados pela assinatura do formato `mongodump --archive`, bloqueando restore no driver errado antes do Safety Backup.
- **Portabilidade e Deploy Inteligente:** Ferramentas nativas para Exportar/Importar *presets* JSON via GUI, além de suportar injeção autônoma via CLI (`poneglyph.exe --import "config.json"`) para automação com ferramentas de RMM.

---

## 🧰 Guia de Uso: Importação e Deploy de Perfis

Para cenários onde você precisa provisionar múltiplos clientes de forma rápida, utilize nosso mecanismo de portabilidade de perfis de backup:

**Via Interface Gráfica (GUI):**
1. Configure todo o banco de dados, expurgo GFS, agendamentos e locais de destino de um cliente padrão.
2. Na aba de Backup, clique em **Exportar**. O sistema irá gerar um arquivo `.json` com o layout exato das regras daquele perfil (credenciais são mantidas vazias por segurança se não registradas).
3. Na nova máquina do cliente, instale o software e clique em **Importar** na mesma tela, selecionando o `.json` gerado.

**Via Linha de Comando (Automação Silenciosa):**
Ideal para scripts em PowerShell, executáveis personalizados ou RMM. Ao rodar a flag de importação, o Poneglyph irá absorver e fundir a conexão de forma limpa, sem a necessidade de intervenção humana (Exit code `0` para sucesso, `1` para falhas):
```cmd
C:\Program Files (x86)\Poneglyph Backup\PoneglyphBackup.exe --import "C:\Caminho\do\seu\perfil_cliente.json"
```

**Personalização de Parâmetros de Configuração via CLI:**
Para customizar configurações globais ou específicas de conexões existentes pelo terminal sem abrir a GUI:

1. **Alterar Configurações Globais:**
   ```cmd
   PoneglyphBackup.exe --set-global theme=Dark --set-global start_minimized=true
   ```
2. **Alterar Configurações de Conexões Específicas (com suporte a Dot-Notation e criptografia automática de senhas):**
   ```cmd
   PoneglyphBackup.exe --set-conn "MinhaConexao" host=192.168.1.50 --set-conn "MinhaConexao" file_backup.enabled=false --set-conn "MinhaConexao" password=MinhaSenhaSecreta
   ```


---

## Atualizacoes e Changelog

O Poneglyph usa GitHub Releases como fonte oficial de distribuicao. A janela **Sobre**, disponivel em Configuracoes, exibe primeiro o changelog interno empacotado em `src/assets/changelog.json`. Ao iniciar, o app tenta baixar `update-manifest.json` do repositorio no GitHub em background, salva uma copia em cache local e atualiza o conteudo da janela quando a rede estiver disponivel.

O botao **Atualizar** abre a release oficial no GitHub. Nesta etapa, o app nao baixa nem substitui o executavel automaticamente.

Contrato minimo do `update-manifest.json`:

```json
{
  "schema_version": 1,
  "latest_version": "2.3.0",
  "release_url": "https://github.com/MarcosOtilio/Poneglyph-Backup/releases/tag/v2.3.0",
  "download_url": "https://github.com/MarcosOtilio/Poneglyph-Backup/releases",
  "sha256": "",
  "critical": false,
  "channel": "stable",
  "changelog": [
    {
      "version": "2.3.0",
      "date": "2026-05-20",
      "title": "Titulo da entrega",
      "items": ["Item publicado para o usuario"]
    }
  ]
}
```

### Checklist para cada nova versao

1. Atualize `APP_VERSION` em `src/version.py`.
2. Adicione a entrada da versao em `src/assets/changelog.json`.
3. Atualize o `latest_version`, `release_url`, `download_url` e `changelog` em `update-manifest.json`.
4. Rode a suite de testes.
5. Gere o build final.
6. Crie uma tag Git no formato `vX.Y.Z`.
7. Publique uma GitHub Release usando a mesma tag.
8. Anexe o instalador/zip gerado na release.
9. Depois do merge na branch publicada, abra o app instalado e use **Sobre > Verificar atualizacao** para validar a leitura do manifest remoto.

---

## 🗜️ Estratégia de Compressão

O formato `.pgb` utiliza **TAR + Zstandard** com nível padrão **3**, priorizando equilíbrio entre taxa de compressão, velocidade e consumo de CPU durante janelas de backup em produção. Este nível é seguro para rotinas frequentes e reduz o risco de backups muito longos em servidores de clientes.

É possível reduzir mais o tamanho dos pacotes aumentando o nível ZSTD, mas isso troca espaço por tempo de CPU. Em SQL Server, outra melhoria possível é habilitar compressão nativa no próprio `BACKUP DATABASE`, reduzindo o `.bak` antes do empacotamento final. O caminho recomendado é tratar isso como perfil configurável, com opções como `Rápido`, `Balanceado` e `Arquivo`, e validar o ganho em bases reais antes de mudar o padrão.

---

## ⚙️ Pré-requisitos de Instalação

Como o aplicativo é compilado em **32-bits** para garantir compatibilidade com sistemas legados, o servidor Windows de destino deve possuir obrigatoriamente:
1. **Driver ODBC do SQL Server de 32-bits** instalado (para conexões SQL Server). Em sistemas operacionais de 64-bits, certifique-se de configurar a conexão através do gerenciador ODBC localizado em `C:\Windows\SysWOW64\odbcad32.exe`.
2. **MongoDB Server** compatível (v3.0 a v8.0) para conexões MongoDB. As ferramentas `mongodump`/`mongorestore` são embutidas na pasta de assets.
3. Execução obrigatória em modo **Administrador** (UAC elevado).

---

## ⚖️ Licença e Isenção de Responsabilidade

Distribuído sob a **Licença MIT**. O software é fornecido "no estado em que se encontra" (*as-is*), sem garantias de qualquer tipo. Os desenvolvedores não se responsabilizam por falhas de infraestrutura de terceiros ou perdas acidentais de dados. Faça testes prévios de restauração periodicamente.
