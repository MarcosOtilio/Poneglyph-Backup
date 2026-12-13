# Arquitetura

```
src/main.py              argumentos, elevação, instância única
src/config.py            config.json: leitura, migração e gravação atômica
src/core/orchestrator.py executa backup, limpeza e restauração, uma operação por vez
src/core/scheduler.py    agenda e regras de retenção
src/core/updater.py      procura, baixa, confere e instala versões novas
src/core/security.py     chave de cifra e permissões NTFS
src/core/database.py     histórico (SQLite)
src/drivers/             SQL Server, MongoDB e pastas
src/storage/             formato dos pacotes, conferência e entrega nos destinos
src/ui/                  uma tela por arquivo; theme.py tem cores e componentes
installer/poneglyph.iss  instalador
```

## Regras que não podem quebrar

1. **Só um backup conferido autoriza a limpeza**, e só na pasta que o recebeu. Se algum banco do perfil falhou, nada é apagado.
2. **O backup mais recente nunca vence**, qualquer que seja a configuração.
3. **O pacote chega ao destino com nome `.tmp`**, é relido e só então renomeado. Um arquivo com o nome final está completo.
4. **Um problema parcial nunca aparece como sucesso.** Os motores acumulam em `.problems`; o orquestrador registra `PARCIAL`.
5. **Dois perfis não podem gerar arquivos com o mesmo nome** (`same_package_name`): a limpeza de um apagaria os do outro.
6. **Só a thread da interface mexe na interface.** As outras usam `App.post` ou `App.run_async`.
7. **O atualizador segura `run_mutex` ao instalar**, para nenhum backup começar no meio.

## Pacotes

| Arquivo | Conteúdo |
|---|---|
| `poneglyph_<perfil>_<data>.pgb` | TAR + Zstandard com um `.bak` por banco e `PONEGLYPH-MANIFEST.json` |
| `poneglyph_files_<perfil>_<data>_full.pgb-files` | todos os arquivos e o manifesto com SHA-256 de cada um |
| `..._incremental.pgb-files` | só o que mudou; o manifesto lista o estado completo naquele momento |

Data no formato `AAAAMMDD_HHMMSS`. Os pacotes das versões 1.x e 2.x continuam podendo ser restaurados.

Restaurar um incremental lê a cadeia do mais novo para o mais antigo até encontrar todos os arquivos do manifesto. Por isso um
completo só vence junto com os seus incrementais.

## Arquivos na pasta do programa

`config.json` e `config.json.bak`, `poneglyph_audit.db`, `schedule_state.json`, `work\tmp` (dumps temporários, apagados ao iniciar),
`work\SafetyBackups` (últimas três cópias de cada banco substituído) e `updates`.
