# Poneglyph Backup

Backup automático de bancos **SQL Server** e **MongoDB** e de **pastas** no Windows. Código aberto, licença [MIT](LICENSE).

**[Baixar a última versão](https://github.com/MarcosOtilio/Poneglyph-Backup/releases/latest/download/PoneglyphBackup_Setup.exe)** ·
[Novidades](https://github.com/MarcosOtilio/Poneglyph-Backup/releases/latest)

![Tela Início, com a situação de cada perfil de backup](docs/images/inicio.png)

## Objetivo

O Poneglyph Backup faz cópias agendadas dos bancos de dados e das pastas de um computador Windows, confere cada cópia e permite
restaurá-las pela mesma tela. Foi feito para quem mantém servidores e computadores de empresas sem uma equipe dedicada a backup:
o objetivo é que exista sempre uma cópia recente que possa ser restaurada e que uma falha nunca passe despercebida.

## Funcionalidades

- **Bancos e pastas no mesmo perfil.** SQL Server, MongoDB e pastas, com backup completo ou incremental para as pastas.
- **Agenda e vários destinos.** Cada perfil tem seus horários e grava em um ou mais discos locais, externos ou pastas de rede.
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

Baixe o [`PoneglyphBackup_Setup.exe`](https://github.com/MarcosOtilio/Poneglyph-Backup/releases/latest/download/PoneglyphBackup_Setup.exe) e execute.
Funciona no Windows 7 SP1 ou mais novo, 32 ou 64 bits. Backup de MongoDB exige Windows de 64 bits.

O Poneglyph precisa rodar como administrador e na mesma máquina do SQL Server. O instalador não é assinado digitalmente, então o
Windows pode pedir confirmação na primeira vez.

**Vindo da versão 2.x:** instale por cima. Perfis, senhas e histórico continuam. A tela Início mostra os backups antigos que
passaram do prazo e pede sua confirmação uma vez; depois disso, a limpeza é automática.

## Primeiros passos

1. Em **Perfis**, crie um perfil e escolha os bancos, as pastas ou os dois.
2. Escolha um destino em um disco diferente do original. Um segundo destino, fora da máquina, protege até contra a perda dela.
3. Defina os horários e por quanto tempo guardar.
4. Na tela **Início**, clique em **Fazer backup agora** e espere o perfil ficar "Em dia".
5. Restaure uma vez em um banco com outro nome ou em uma pasta vazia e confira o conteúdo. Repita todo mês.
   No MongoDB, o banco volta sempre com o mesmo nome: teste em outro servidor.

O passo a passo completo está em **Ajuda**, dentro do aplicativo.

### Bom saber

- O Poneglyph precisa estar aberto para os horários funcionarem, mesmo que minimizado ao lado do relógio. Por padrão, ele inicia
  com o Windows.
- Ele usa espaço temporário do tamanho dos bancos no disco em que está instalado.
- Se nenhum destino aceitar o backup, ele é guardado em `C:\backup` e aparece "com ressalvas".
- O motivo de cada falha está em **Histórico**. O log completo fica em `C:\ProgramData\PoneglyphBackup\logs`.

## Restaurar em outro computador

![Tela Restaurar, com a lista de backups e a escolha dos bancos](docs/images/restaurar.png)

1. Instale o Poneglyph e crie um perfil com os dados do servidor novo. Para restaurar pastas, o perfil precisa ter uma pasta de
   origem, mesmo que seja outra.
2. Em **Restaurar**, clique em **Abrir outro arquivo** e escolha o pacote. Para pastas com backup incremental, copie também o
   completo e os incrementais anteriores para a mesma pasta.
3. Confira o banco ou a pasta de destino e restaure.

Os pacotes não dependem do Poneglyph para serem lidos: são arquivos TAR comprimidos com Zstandard. O `.pgb` do SQL Server contém um
`.bak` comum por banco.

## Linha de comando

Para implantação em vários computadores. Use o Prompt de Comando (`cmd`) **aberto como administrador**, na pasta do programa. O
`start /wait` faz o script esperar o fim; depois dele, `%ERRORLEVEL%` vale `0` em caso de sucesso.

```cmd
start /wait "" PoneglyphBackup.exe --import "C:\perfil_cliente.json"
start /wait "" PoneglyphBackup.exe --set-global theme=Dark --set-global auto_update=false
start /wait "" PoneglyphBackup.exe --set-conn "Loja" host=192.168.1.50 --set-conn "Loja" password=MinhaSenha
```

Uma senha passada em `--set-conn` pode ficar visível na lista de processos, no histórico do terminal e no próprio script. Em
computadores compartilhados, digite-a no aplicativo.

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

Requer Python 3.8 (a última linha que roda no Windows 7). Para desenvolver basta o de 32 bits; para gerar o instalador, que leva as versões 32 e 64 bits, também o de 64 bits e o [Inno Setup 6.3+](https://jrsoftware.org/isinfo.php).

```cmd
py -3.8-32 -m venv venv
venv\Scripts\pip install -r requirements.txt
venv\Scripts\python -m pytest
venv\Scripts\python -m src.main

rem só para gerar o instalador
py -3.8-64 -m venv venv64
venv64\Scripts\pip install -r requirements.txt
build.bat
```

Os testes não usam o registro, as permissões nem a configuração reais. A organização do código está em [ARCHITECTURE.md](ARCHITECTURE.md).
O roteiro para publicar uma versão também está lá.

## Licença

O Poneglyph é fornecido "como está", sem garantia de qualquer tipo, nos termos da licença MIT. Teste suas restaurações com
frequência e mantenha uma cópia fora da máquina.

[MIT](LICENSE). Os componentes de terceiros distribuídos junto mantêm suas próprias licenças: veja
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
