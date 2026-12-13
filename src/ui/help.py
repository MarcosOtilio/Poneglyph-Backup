from src.ui import theme as ui

TOPICS = {
    "Primeiros passos": [
        ("1. Crie um perfil", "Em Perfis, clique em Novo perfil. Escolha os bancos de dados, as pastas ou os dois."),
        ("2. Escolha o destino", "Use um disco diferente do original. Um segundo destino, em outro computador ou em um disco "
         "externo, protege até contra a perda da máquina inteira."),
        ("3. Defina os horários", "O Poneglyph precisa estar aberto, mesmo minimizado ao lado do relógio. Se o computador "
         "estava desligado na hora marcada, o backup roda assim que o Poneglyph voltar."),
        ("4. Faça o primeiro backup", "Na tela Início, clique em Fazer backup agora e espere o perfil ficar Em dia."),
        ("5. Teste uma restauração", "Só um backup restaurado é um backup garantido. Uma vez por mês, restaure em um banco "
         "com outro nome ou em uma pasta vazia e confira o conteúdo."),
    ],
    "Perfis": [
        ("Bancos de dados", "Informe o servidor e clique em Conectar e listar bancos. No SQL Server, deixe o usuário vazio "
         "para usar a conta do Windows. O Poneglyph precisa rodar na mesma máquina do SQL Server."),
        ("Pastas e arquivos", "O backup completo copia tudo. O incremental copia só o que mudou desde o backup anterior, por "
         "isso depende do completo e dos incrementais anteriores a ele: não apague esses arquivos à mão."),
        ("Pastas de rede", "Prefira o endereço completo, como \\\\servidor\\backups. Letras como Z: podem não existir para o "
         "Poneglyph, que roda como administrador."),
        ("Mudança de nome", "Os backups antigos continuam sendo reconhecidos depois que você muda o nome do perfil."),
        ("Exportar e importar", "O arquivo exportado leva a configuração, mas não a senha. Digite a senha de novo no outro "
         "computador."),
    ],
    "Retenção": [
        ("Quando a limpeza acontece", "Depois de cada backup gravado e conferido. Se o backup falhar, nada é apagado. O mais "
         "recente nunca é apagado."),
        ("Por quantidade", "Guarda os últimos N backups. Com quatro backups por dia, 40 equivale a dez dias."),
        ("Por dias", "Guarda os backups feitos nos últimos N dias."),
        ("Por períodos", "Guarda o último backup de cada dia, de cada semana e de cada mês. Permite voltar meses usando pouco "
         "espaço. É a opção indicada para a maioria dos casos."),
        ("Pastas e arquivos", "A conta é por backup completo. Quando um completo sai, os incrementais dele saem junto."),
    ],
    "Restaurar": [
        ("Bancos de dados", "Em Restaurar, escolha o perfil e o backup. Marque os bancos e confira o nome de destino. Antes de "
         "substituir um banco, o Poneglyph guarda uma cópia do atual."),
        ("Restaurar sem substituir", "Troque o nome de destino por um que não exista, como ERP_TESTE. No SQL Server, um banco "
         "novo é criado. No MongoDB, o nome precisa ser o mesmo do backup."),
        ("Pastas e arquivos", "Escolha o ponto no tempo e uma pasta de destino. Cada arquivo é conferido depois de gravado. "
         "Arquivos que existem só na pasta de destino não são apagados."),
        ("Em outro computador", "Instale o Poneglyph, crie um perfil com os dados do servidor novo e use Abrir outro arquivo na "
         "tela Restaurar."),
        ("Desfazer uma restauração", "As três últimas cópias de segurança de cada banco ficam na pasta work\\SafetyBackups, "
         "dentro da pasta do Poneglyph."),
    ],
    "Se algo falhar": [
        ("Onde ver o motivo", "No Histórico, selecione a linha em vermelho. O texto completo aparece embaixo da tabela."),
        ("Com ressalvas", "O backup existe, mas algo ficou de fora: um arquivo em uso, um destino sem acesso ou um backup antigo "
         "que não pôde ser apagado. Os detalhes dizem o quê."),
        ("Acesso negado no SQL Server", "A conta do serviço do SQL Server precisa gravar na pasta work do Poneglyph. A mensagem "
         "mostra o caminho exato para dar a permissão."),
        ("Todos os destinos sem acesso", "O backup é gravado em C:\\backup, como último recurso. Corrija o destino e mova o arquivo."),
        ("Falta de espaço", "O Poneglyph precisa de espaço temporário do tamanho dos bancos no disco em que está instalado."),
    ],
    "Atualizações": [
        ("Como funciona", "O Poneglyph procura versões novas no GitHub a cada seis horas, confere o arquivo baixado e instala "
         "quando nenhum backup está rodando. Depois, reabre sozinho."),
        ("Sem internet", "Nada muda: os backups não dependem da internet. Para atualizar, baixe o instalador em outro "
         "computador e execute-o."),
        ("Desligar", "Em Ajustes, desligue Instalar atualizações automaticamente. O aviso de versão nova continua aparecendo ali."),
    ],
}


class HelpPage(ui.Page):
    title = "Ajuda"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        body = ui.plain(self)
        body.pack(fill="both", expand=True, padx=32, pady=(0, 24))
        menu = ui.plain(body)
        menu.pack(side="left", fill="y", padx=(0, 20))
        self.items = {}
        for name in TOPICS:
            self.items[name] = ui.button(menu, name, lambda n=name: self._open(n), "link", width=160, anchor="w")
            self.items[name].pack(fill="x", pady=1)
        self.text = ui.scroll(body)
        self.text.pack(side="left", fill="both", expand=True)
        self._open(next(iter(TOPICS)))

    def refresh(self, topic=None):
        if topic:
            self._open(topic)

    def _open(self, name):
        for key, item in self.items.items():
            item.configure(fg_color=ui.HOVER if key == name else "transparent", text_color=ui.TEXT)
        ui.clear(self.text)
        for heading, paragraph in TOPICS[name]:
            ui.label(self.text, heading, 15, bold=True).pack(fill="x", padx=8, pady=(4, 2))
            ui.label(self.text, paragraph, wrap=520).pack(fill="x", padx=8, pady=(0, 14))
        self.text._parent_canvas.yview_moveto(0)
