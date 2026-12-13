# Poneglyph Backup

Backup automático de bancos **SQL Server** e **MongoDB** e de **pastas** no Windows. Código aberto, licença [MIT](LICENSE).

## O que ele faz

- **Confere o que gravou.** Cada pacote é relido e comparado depois de copiado para cada destino. No SQL Server, o dump
  passa por `CHECKSUM` e `RESTORE VERIFYONLY`.
- **Limpa os antigos com segurança.** Por quantidade, por dias ou por períodos (diário, semanal e mensal). A limpeza só roda
  depois de um backup conferido e nunca apaga o mais recente.
- **Recupera horários perdidos.** Se o computador estava desligado na hora marcada, o backup roda quando o Poneglyph volta.
- **Restaura sem surpresa.** Você escolhe os bancos e o destino de cada um. O banco atual é copiado antes de ser substituído.
- **Avisa quando algo ficou de fora.** Arquivo em uso, destino sem acesso: o backup aparece "com ressalvas", não como sucesso.
- **Atualiza sozinho.** Baixa a versão nova daqui, confere o SHA-256 e instala quando nenhum backup está rodando. Dá para
  desligar em Ajustes.

## Instalar

Baixe `PoneglyphBackup_Setup.exe` na [última versão](https://github.com/MarcosOtilio/Poneglyph-Backup/releases/latest) e execute.
Funciona no Windows 7 SP1 ou mais novo, 32 ou 64 bits. Backup de MongoDB exige Windows de 64 bits.

O Poneglyph precisa rodar como administrador e na mesma máquina do SQL Server. O instalador não é assinado digitalmente, então o
Windows pode pedir confirmação na primeira vez.

**Vindo da versão 2.x:** instale por cima. Perfis, senhas e histórico continuam. A tela Início mostra os backups antigos que
passaram do prazo e pede sua confirmação uma vez; depois disso, a limpeza é automática.

O passo a passo de uso está em **Ajuda**, dentro do aplicativo.

## Linha de comando

Para implantação em vários computadores. Código de saída `0` para sucesso e `1` para falha.

```cmd
PoneglyphBackup.exe --import "C:\perfil_cliente.json"
PoneglyphBackup.exe --set-global theme=Dark --set-global auto_update=false
PoneglyphBackup.exe --set-conn "Loja" host=192.168.1.50 --set-conn "Loja" password=MinhaSenha
```

O arquivo exportado pelo aplicativo não contém a senha. Para importar já com senha, inclua `"_plaintext_password"` no JSON: ela é
cifrada na importação. Apague o arquivo depois.

## Segurança: o que é e o que não é protegido

- As senhas dos bancos e os detalhes do histórico ficam cifrados em disco. A chave está no registro do Windows, legível só por
  administradores e pelo sistema.
- Em discos NTFS, os pacotes só podem ser lidos e alterados por administradores e pelo sistema. Em pastas de rede e discos FAT,
  valem as permissões do próprio local.
- **Os pacotes não são cifrados.** Quem tiver acesso ao arquivo consegue ler os dados. Proteja a pasta de destino.
- **Não é proteção completa contra ransomware.** Um programa malicioso com privilégio de administrador pode apagar os backups.
  Mantenha uma cópia fora da máquina ou desconectada.

Encontrou uma falha? Use *Security → Report a vulnerability* neste repositório em vez de abrir uma issue pública.

## Desenvolver

Requer Python 3.8 de 32 bits (a última linha que roda no Windows 7) e, para o instalador, [Inno Setup 6](https://jrsoftware.org/isinfo.php).

```cmd
py -3.8-32 -m venv venv
venv\Scripts\pip install -r requirements.txt
venv\Scripts\python -m pytest
venv\Scripts\python -m src.main
build.bat
```

Os testes não usam o registro, as permissões nem a configuração reais. A organização do código está em [ARCHITECTURE.md](ARCHITECTURE.md).

### Publicar uma versão

1. Mude `APP_VERSION` em `src/version.py` e `latest_version` em `update-manifest.json` (usado só pelas versões 2.x).
2. Rode `build.bat` e teste o instalador em uma máquina que não seja de produção.
3. Crie a release com a tag `vX.Y.Z` e anexe `PoneglyphBackup_Setup.exe` **com esse nome exato**. Marque-a como *latest*.

Os computadores com atualização automática instalam a versão em até seis horas. Uma release com defeito chega a todos: use
*pre-release* para testar antes, porque o atualizador a ignora.

## Licença

[MIT](LICENSE). Os componentes de terceiros distribuídos junto mantêm suas próprias licenças: veja
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
