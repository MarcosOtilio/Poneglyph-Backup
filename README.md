# Poneglyph Backup 🏴‍☠️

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
O histórico de logs exposto no *Painel do Capitão* é gerenciado por um banco de dados local **SQLite**. Para evitar que invasores manipulem os registros de auditoria ou exponham nomes de tabelas/bancos, todas as mensagens de erro e metadados confidenciais sofrem criptografia simétrica antes de serem inseridos via instrução SQL `INSERT`.

### 4. Integridade em Primeiro Lugar (Anti-Dumps Corruptos)
O motor de backup executa obrigatoriamente a varredura estrutural completa através da query `DBCC CHECKDB WITH NO_INFOMSGS, ALL_ERRORMSGS` antes de iniciar a extração. Se qualquer corrupção lógica ou física for detectada nas páginas do SQL Server, o processo é abortado imediatamente para preservar os históricos de backups anteriores intactos.

### 5. Auto-Discovery & Restauração Descomplicada
O Poneglyph abstrai o uso do SQL Server ao realizar varreduras automatizadas nos metadados (`sys.databases`), listando bancos sem a necessidade de preenchimento manual. O sistema também embarca uma rotina cirúrgica de Restauração Física com dupla validação anti-acidente para substituir bancos corrompidos diretamente pela interface, descompactando e injetando dumps (`.pgb` ou `.bak`) em tempo real.

---

## 🚀 Recursos Principais

- **Abstração de Drivers (SOLID):** Core desacoplado por interfaces. Integrado nativamente ao **Microsoft SQL Server** via `pyodbc` e ao **MongoDB** (v3.0–v8.0) via `pymongo`, com timeouts granulares por operação e degradação graciosa na validação de integridade.
- **Retenção Avançada (GFS):** Algoritmo nativo baseado no modelo *Grandfather-Father-Son* (Manutenção inteligente de backups Diários, Semanais e Mensais) para economia de espaço.
- **Envelope Multi-Banco (TAR+ZSTD):** Consolidação de múltiplos dumps de bancos em um único contêiner TAR comprimido com **Zstandard (ZSTD)**, mascarado sob a extensão `.pgb`. Otimiza o dicionário de compressão global e reduz fragmentação em destinos de rede.
- **Furtividade no Boot (Stealth Startup):** Injeção em Registro (`HKCU\Run`) com suporte à Inicialização Oculta no System Tray de forma 100% autônoma.
- **System Tray Inteligente:** Badge colorido (verde/azul/vermelho) gerado dinamicamente via `PIL` sobre a sua logomarca corporativa, indicando o status atual do robô na bandeja do sistema.
- **Presets de Agendamento Rápido:** Botões de intervalo (1h, 2h, 3h, 4h, 6h, 8h, 12h) que preenchem automaticamente o cronograma de backup, eliminando cadastro manual.
- **Cronômetro de Performance:** Cada ciclo de backup registra o tempo de execução nos logs de auditoria (ex: `Tempo: 2m 35s`), permitindo análise de performance.
- **Safety Backup Preventivo:** Antes de qualquer operação de Restore, o sistema cria automaticamente uma cópia de segurança do banco ativo na pasta `\backup`.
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
C:\Caminho\Para\poneglyph.exe --import "C:\Caminho\do\seu\perfil_cliente.json"
```

---

## ⚙️ Pré-requisitos de Instalação

Como o aplicativo é compilado em **32-bits** para garantir compatibilidade com sistemas legados, o servidor Windows de destino deve possuir obrigatoriamente:
1. **Driver ODBC do SQL Server de 32-bits** instalado (para conexões SQL Server). Em sistemas operacionais de 64-bits, certifique-se de configurar a conexão através do gerenciador ODBC localizado em `C:\Windows\SysWOW64\odbcad32.exe`.
2. **MongoDB Server** compatível (v3.0 a v8.0) para conexões MongoDB. As ferramentas `mongodump`/`mongorestore` são embutidas na pasta de assets.
3. Execução obrigatória em modo **Administrador** (UAC elevado).

---

## ⚖️ Licença e Isenção de Responsabilidade

Distribuído sob a **Licença MIT**. O software é fornecido "no estado em que se encontra" (*as-is*), sem garantias de qualquer tipo. Os desenvolvedores não se responsabilizam por falhas de infraestrutura de terceiros ou perdas acidentais de dados. Faça testes prévios de restauração periodicamente.
