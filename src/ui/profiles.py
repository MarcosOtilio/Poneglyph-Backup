import copy
import json
from tkinter import filedialog, messagebox

from src.config import DEFAULT_PROFILE, same_package_name
from src.core.orchestrator import database_list, make_driver
from src.core.scheduler import DAY_INDEX, WEEKDAYS
from src.storage.package import AUTO_THREADS, CPU_CORES, THREAD_LIMIT
from src.ui import theme as ui
from src.ui.status import describe_profile, has_files

STEPS = ["Origem", "Destino", "Agenda", "Retenção"]
DAY_NAMES = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
PORTS = {"SQL Server": 1433, "MongoDB": 27017}
PRESET_LABELS = {"Rápida": "rapida", "Equilibrada": "equilibrada", "Máxima": "maxima"}
AUTO_LABEL = f"Automático ({AUTO_THREADS})"
RETENTION = {"Por quantidade": "Quantidade", "Por dias": "Dias", "Por períodos": "GFS"}
RETENTION_FIELDS = {
    "Quantidade": [("retention_quantity", "backups mais recentes")],
    "Dias": [("retention_age_days", "dias")],
    "GFS": [("gfs_daily", "dias (o último backup de cada um)"), ("gfs_weekly", "semanas (o último de cada uma)"),
            ("gfs_monthly", "meses (o último de cada um)")],
}


def validate_profile(conn: dict, other_names: list):
    """Retorna (passo, mensagem) do primeiro problema, ou None se o perfil puder ser salvo."""
    files = conn["file_backup"]
    if not conn["name"].strip():
        return "Origem", "Dê um nome ao perfil."
    if any(same_package_name(conn["name"], other) for other in other_names):
        return "Origem", "Já existe um perfil com esse nome, ou com um nome que gera os mesmos arquivos."
    if not conn["db_backup_enabled"] and not files["enabled"]:
        return "Origem", "Escolha o que copiar: bancos de dados, pastas ou os dois."
    if conn["db_backup_enabled"]:
        if not conn["host"].strip():
            return "Origem", "Informe o servidor do banco de dados."
        if not str(conn["port"]).isdigit() or not 0 < int(conn["port"]) < 65536:
            return "Origem", "A porta deve ser um número de 1 a 65535."
        if not database_list(conn):
            return "Origem", "Escolha pelo menos um banco de dados."
        if not conn["destinations"]:
            return "Destino", "Escolha onde guardar os backups dos bancos."
    if files["enabled"]:
        if not files["sources"]:
            return "Origem", "Adicione pelo menos uma pasta ou arquivo."
        if not files["destinations"]:
            return "Destino", "Escolha onde guardar os backups das pastas."
        if files["incremental_schedules"] and not files["full_schedules"]:
            return "Agenda", "Escolha pelo menos um dia para o backup completo: os incrementais dependem dele."
    limits = []
    if conn["db_backup_enabled"]:
        limits += [conn[key] for key, _text in RETENTION_FIELDS[conn["retention_type"]]]
    if files["enabled"]:
        limits.append(files["retention_full_qty"])
    if not all(str(n).isdigit() and int(n) >= 1 for n in limits):
        return "Retenção", "Use números inteiros a partir de 1."
    return None


class ProfilesPage(ui.Page):
    title = "Perfis"
    help_topic = "Perfis"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.actions = ui.plain(self.header)
        self.actions.pack(side="right", padx=8)
        ui.button(self.actions, "Importar", self._import).pack(side="left", padx=8)
        ui.button(self.actions, "Novo perfil", lambda: self._edit(None), "primary").pack(side="left")
        self.list = ui.scroll(self)
        self.editor = None
        self._shown = None

    def refresh(self, new=False, import_file=False):
        if not self.editor:
            self._show_list()
        if new:
            self._edit(None)
        if import_file:
            self._import()

    def refresh_data(self):
        if self.editor:
            return
        rows = [(c["name"], describe_profile(c)) for c in self.app.config_mgr.current_config["connections"]]
        if rows != self._shown:
            self._shown = rows
            self._render(rows)

    def can_leave(self):
        if self.editor and not self.editor.confirm_discard():
            return False
        self._close_editor()
        return True

    def _close_editor(self):
        if self.editor:
            self.editor.destroy()
            self.editor = None

    def _show_list(self):
        self._close_editor()
        self.title_label.configure(text=self.title)
        self.actions.pack(side="right", padx=8)
        self.list.pack(fill="both", expand=True, padx=(26, 12), pady=(0, 16))
        self._shown = None
        self.refresh_data()

    def _render(self, rows):
        ui.clear(self.list)
        if not rows:
            ui.label(self.list, "Nenhum perfil ainda. Clique em Novo perfil para começar.", color=ui.MUTED).pack(
                fill="x", padx=6, pady=8)
        for name, description in rows:
            box = ui.card(self.list)
            box.pack(fill="x", padx=6, pady=5)
            ui.button(box, "Editar", lambda n=name: self._edit(n)).pack(side="right", padx=(4, 20))
            ui.button(box, "Excluir", lambda n=name: self._delete(n), "link").pack(side="right")
            ui.button(box, "Exportar", lambda n=name: self._export(n), "link").pack(side="right")
            text = ui.plain(box)
            text.pack(side="left", fill="x", expand=True, padx=20, pady=14)
            ui.label(text, name, 15, bold=True).pack(fill="x")
            ui.label(text, description, color=ui.MUTED).pack(fill="x")

    def _find(self, name):
        return next(c for c in self.app.config_mgr.current_config["connections"] if c["name"] == name)

    def _edit(self, name):
        self.list.pack_forget()
        self.actions.pack_forget()
        self._close_editor()
        self.title_label.configure(text=f"Editar {name}" if name else "Novo perfil")
        self.editor = ProfileEditor(self, self.app, self._find(name) if name else None, self._show_list)
        self.editor.pack(fill="both", expand=True)

    def _delete(self, name):
        def confirm():
            config = copy.deepcopy(self.app.config_mgr.current_config)
            config["connections"] = [c for c in config["connections"] if c["name"] != name]
            self.app.save_config(config)
            self.refresh_data()

        conn = self._find(name)
        folders = conn.get("destinations", []) + conn.get("file_backup", {}).get("destinations", [])
        ui.Dialog(
            self.app, f"Excluir o perfil {name}?",
            "Os horários deixam de rodar. Os backups já feitos continuam nestas pastas:",
            list(dict.fromkeys(folders)), "Excluir", confirm,
        )

    def _export(self, name):
        path = filedialog.asksaveasfilename(
            parent=self.app, title="Exportar perfil", defaultextension=".json", initialfile=f"{name}.json",
            filetypes=[("Perfil do Poneglyph", "*.json")],
        )
        if not path:
            return
        conn = copy.deepcopy(self._find(name))
        conn.pop("password", None)
        with open(path, "w", encoding="utf-8") as fp:
            json.dump(conn, fp, indent=4, ensure_ascii=False)
        self.app.say("Perfil exportado sem a senha. Digite-a de novo no outro computador.")

    def _import(self):
        path = filedialog.askopenfilename(
            parent=self.app, title="Importar perfil", filetypes=[("Perfil do Poneglyph", "*.json")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8-sig") as fp:
                names = self.app.config_mgr.import_profiles(json.load(fp))
        except (OSError, ValueError) as exc:
            messagebox.showerror("Importar perfil", f"Não foi possível importar este arquivo.\n\n{exc}", parent=self.app)
            return
        self.refresh_data()
        without_password = [n for n in names if self._find(n).get("username") and not self._find(n).get("password")]
        if without_password:
            self.app.say("Importado. Falta digitar a senha em: " + ", ".join(without_password))


class ProfileEditor(ui.ctk.CTkFrame):
    """Um perfil em quatro passos. Os campos ficam em self.draft; nada é gravado antes de Salvar."""

    def __init__(self, parent, app, conn, on_close):
        super().__init__(parent, fg_color="transparent")
        self.app, self.original, self.on_close = app, conn, on_close
        self.draft = self._load(conn)
        self.found = []
        self.step = STEPS[0]
        self.collect = lambda: True

        self.steps = ui.segmented(self, STEPS, self._go, self.step)
        self.steps.pack(anchor="w", padx=32, pady=(0, 10))
        footer = ui.plain(self)
        footer.pack(side="bottom", fill="x", padx=32, pady=(10, 22))
        self.next_button = ui.button(footer, "Continuar", self._next, "primary", width=110)
        self.next_button.pack(side="right")
        self.save_button = ui.button(footer, "Salvar", self._save, width=90)
        ui.button(footer, "Cancelar", lambda: self.confirm_discard() and self.on_close()).pack(side="right", padx=8)
        self.error = ui.label(footer, "", color=ui.DANGER, wrap=420)
        self.error.pack(side="left")
        self.body = ui.scroll(self)
        self.body.pack(fill="both", expand=True, padx=(26, 12))
        self._render()
        self.collect()
        self.start = copy.deepcopy(self.draft)

    def _load(self, conn):
        draft = copy.deepcopy(DEFAULT_PROFILE)
        files = draft["file_backup"]
        if conn:
            source = copy.deepcopy(conn)
            files.update(source.pop("file_backup", {}))
            draft.update(source)
            # Em configurações antigas, a falta da chave significa ligado.
            draft["db_backup_enabled"] = conn.get("db_backup_enabled", True)
            files["enabled"] = has_files(conn)
            fulls = files["full_schedules"]
            if isinstance(fulls, list):
                fulls = {day: "22:00" for day in fulls}
            files["full_schedules"] = {
                WEEKDAYS[DAY_INDEX[d.strip().lower()]]: t for d, t in fulls.items() if d.strip().lower() in DAY_INDEX
            }
        else:
            files["full_schedules"] = {"Sunday": "22:00"}
            draft["retention_type"] = "GFS"
        try:
            draft["password"] = self.app.config_mgr.security.decrypt_data(draft["password"]) if draft["password"] else ""
        except ValueError:
            draft["password"] = ""
        return draft

    def confirm_discard(self) -> bool:
        complete = self.collect()
        if complete and self.draft == self.start:
            return True
        return messagebox.askyesno(
            "Descartar alterações?", "As alterações neste perfil não foram salvas. Sair mesmo assim?", icon="warning",
            parent=self.app,
        )

    # ---------------------------------------------------------------- navegação

    def _go(self, step):
        if self.collect():
            self.step = step
            self._render()
        self.steps.set(self.step)
        ui.highlight_segment(self.steps, self.step)

    def _render(self):
        ui.clear(self.body)
        self.error.configure(text="")
        self.collect = {
            "Origem": self._source, "Destino": self._destination, "Agenda": self._schedule, "Retenção": self._retention,
        }[self.step]()
        last = self.step == STEPS[-1]
        self.next_button.configure(text="Salvar" if last else "Continuar")
        self.save_button.pack_forget()
        if self.original and not last:
            self.save_button.pack(side="right", after=self.next_button, padx=(0, 8))
        self.body._parent_canvas.yview_moveto(0)

    def _next(self):
        if self.step == STEPS[-1]:
            self._save()
        else:
            self._go(STEPS[STEPS.index(self.step) + 1])

    def _save(self):
        if not self.collect():
            return
        config = copy.deepcopy(self.app.config_mgr.current_config)
        old_name = self.original["name"] if self.original else None
        others = [c["name"] for c in config["connections"] if c["name"] != old_name]
        problem = validate_profile(self.draft, others)
        if problem:
            self._go(problem[0])
            self.error.configure(text=problem[1])
            return

        conn = copy.deepcopy(self.draft)
        conn["port"] = int(conn["port"]) if str(conn["port"]).isdigit() else PORTS[conn["engine"]]
        conn["password"] = self.app.config_mgr.security.encrypt_data(conn["password"]) if conn["password"] else ""
        for key in [k for fields in RETENTION_FIELDS.values() for k, _t in fields]:
            conn[key] = int(conn[key]) if str(conn[key]).isdigit() else DEFAULT_PROFILE[key]
        if old_name and old_name != conn["name"]:
            # A limpeza e a restauração continuam achando os pacotes feitos com o nome anterior.
            names = conn.get("previous_names", []) + [old_name]
            conn["previous_names"] = [n for n in dict.fromkeys(names) if n != conn["name"]]
        if old_name:
            config["connections"] = [conn if c["name"] == old_name else c for c in config["connections"]]
        else:
            config["connections"].append(conn)
        if self.app.save_config(config):
            self.on_close()

    # ---------------------------------------------------------------- passos: cada um retorna a função que lê os campos

    def _section(self, title, hint=""):
        box = ui.card(self.body)
        box.pack(fill="x", padx=6, pady=5)
        inner = ui.plain(box)
        inner.pack(fill="x", padx=20, pady=16)
        ui.label(inner, title, 15, bold=True).pack(fill="x")
        if hint:
            ui.label(inner, hint, color=ui.MUTED, wrap=620).pack(fill="x", pady=(2, 0))
        return inner

    def _toggle(self, parent, text, target, key):
        def flip():
            self.collect()
            target[key] = bool(widget.get())
            self._render()
        widget = ui.checkbox(parent, text, target[key], flip)
        widget.pack(anchor="w", pady=(10, 0))

    @staticmethod
    def _field(parent, row, column, title, value, width=250, **kwargs):
        ui.label(parent, title, 12, color=ui.MUTED).grid(row=row * 2, column=column, sticky="w", pady=(10, 2))
        widget = ui.entry(parent, width=width, **kwargs)
        widget.insert(0, str(value))
        widget.grid(row=row * 2 + 1, column=column, sticky="w", padx=(0, 16))
        return widget

    def _source(self):
        draft, files = self.draft, self.draft["file_backup"]
        section = self._section("Nome do perfil")
        name = ui.entry(section, width=340, placeholder_text="Por exemplo: Loja Centro")
        if draft["name"]:
            name.insert(0, draft["name"])
        name.pack(anchor="w", pady=(8, 0))
        fields = {"name": name}

        section = self._section("O que copiar")
        self._toggle(section, "Bancos de dados (SQL Server ou MongoDB)", draft, "db_backup_enabled")
        self._toggle(section, "Pastas e arquivos", files, "enabled")

        paths = extras = None
        if draft["db_backup_enabled"]:
            sql = draft["engine"] == "SQL Server"
            section = self._section("Bancos de dados")
            ui.segmented(section, list(PORTS), self._set_engine, draft["engine"]).pack(anchor="w", pady=(10, 0))
            grid = ui.plain(section)
            grid.pack(fill="x")
            fields["host"] = self._field(grid, 0, 0, "Servidor", draft["host"])
            if sql:
                fields["instance"] = self._field(grid, 0, 1, "Instância (vazio se for a padrão)", draft["instance"])
            fields["port"] = self._field(grid, 0, 2, "Porta", draft["port"], 90)
            user_title = "Usuário (vazio: conta do Windows)" if sql else "Usuário (vazio se não houver)"
            fields["username"] = self._field(grid, 1, 0, user_title, draft["username"])
            fields["password"] = self._field(grid, 1, 1, "Senha", draft["password"], show="•")
            show = ui.checkbox(
                grid, "Mostrar", command=lambda: fields["password"].configure(show="" if show.get() else "•"))
            show.grid(row=3, column=2, sticky="w")
            row = ui.plain(section)
            row.pack(fill="x", pady=(14, 0))
            self.connect_button = ui.button(row, "Conectar e listar bancos", self._list_databases)
            self.connect_button.pack(side="left")
            self.connect_text = ui.label(row, "", wrap=440)
            self.connect_text.pack(side="left", padx=12)
            self.db_box = ui.plain(section, height=1)
            self.db_box.pack(fill="x", pady=(8, 0))
            self._render_databases()
            check = ui.checkbox(section, "Verificar se o banco está íntegro antes de copiar", draft["require_dbcc"])
            check.pack(anchor="w", pady=(14, 0))
            if draft.get("extras"):
                extras = ui.PathList(section, "Arquivos extras no pacote dos bancos", draft["extras"], "Nenhum.", True)
                extras.pack(fill="x", pady=(14, 0))
        if files["enabled"]:
            paths = ui.PathList(
                self._section("Pastas e arquivos"), "O que copiar", files["sources"], "Nenhuma pasta ainda.", True)
            paths.pack(fill="x", pady=(8, 0))

        def collect():
            for key, widget in fields.items():
                draft[key] = widget.get() if key == "password" else widget.get().strip()
            if str(draft["port"]).isdigit():
                draft["port"] = int(draft["port"])
            if paths:
                files["sources"] = list(paths.items)
            if extras:
                draft["extras"] = list(extras.items)
            if "host" in fields:
                draft["require_dbcc"] = bool(check.get())
            return True
        return collect

    def _set_engine(self, engine):
        self.collect()
        self.draft.update(engine=engine, port=PORTS[engine], database="")
        self.found = []
        self._render()

    def _render_databases(self):
        """Mostra os bancos achados no servidor e os já escolhidos, mesmo que o servidor esteja fora do ar."""
        ui.clear(self.db_box)
        chosen = database_list(self.draft)
        names = sorted(set(self.found) | set(chosen), key=str.lower)
        if not names:
            return
        ui.label(self.db_box, "Bancos que entram no backup", 12, color=ui.MUTED).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=4)

        def toggle(name, widget):
            selected = [n for n in database_list(self.draft) if n != name] + ([name] if widget.get() else [])
            self.draft["database"] = ",".join(sorted(selected, key=str.lower))

        for i, name in enumerate(names):
            missing = bool(self.found) and name not in self.found
            widget = ui.checkbox(self.db_box, f"{name} (não existe mais)" if missing else name, name in chosen, width=220)
            widget.configure(command=lambda n=name, w=widget: toggle(n, w))
            widget.grid(row=1 + i // 3, column=i % 3, sticky="w", pady=4, padx=(0, 10))

    def _list_databases(self):
        self.collect()
        if not str(self.draft["port"]).isdigit():
            self.connect_text.configure(text="A porta deve ser um número.", text_color=ui.DANGER)
            return
        conn = dict(self.draft)
        security = self.app.config_mgr.security
        conn["password"] = security.encrypt_data(conn["password"]) if conn["password"] else ""
        button, text = self.connect_button, self.connect_text
        button.configure(state="disabled")
        text.configure(text="Conectando...", text_color=ui.MUTED)

        def task():
            driver = make_driver(conn, "admin" if conn["engine"] == "MongoDB" else "master")
            driver.connect_for_restore()
            try:
                return driver.get_databases()
            finally:
                driver.disconnect()

        def done(names, error):
            if not text.winfo_exists():  # o usuário saiu deste passo durante a conexão
                return
            button.configure(state="normal")
            if error:
                text.configure(text=f"Não conectou. {str(error)[:300]}", text_color=ui.DANGER)
                return
            # O perfil guarda os bancos separados por vírgula.
            self.found = [n for n in names if "," not in n]
            text.configure(
                text=f"Conectado. {len(names)} banco(s) encontrado(s)." if names else "Conectado, mas não há bancos.",
                text_color=ui.OK)
            self._render_databases()

        self.app.run_async(task, done)

    def _destination(self):
        draft, files = self.draft, self.draft["file_backup"]
        hint = ("Cada backup vai para todas as pastas da lista. Use um disco diferente do original e, se puder, "
                "uma pasta em outro computador.")
        widgets = []
        for target, title, enabled in (
            (draft, "Backups dos bancos", draft["db_backup_enabled"]),
            (files, "Backups das pastas e arquivos", files["enabled"]),
        ):
            if enabled:
                widget = ui.PathList(
                    self._section(title, hint), "Guardar em", target["destinations"], "Nenhuma pasta ainda.",
                    allow_typing=True)
                widget.pack(fill="x", pady=(12, 0))
                widgets.append((target, widget))
                hint = ""
        if not widgets:
            self._section("Destino", "Primeiro escolha o que copiar, no passo Origem.")
        else:
            preset, threads = self._compression()

        def collect():
            if not all([widget.add_typed() for _target, widget in widgets]):
                self.error.configure(text="Digite o caminho completo da pasta, como D:\\Backups.")
                return False
            for target, widget in widgets:
                target["destinations"] = list(widget.items)
            if widgets:
                draft["compression"] = {
                    "preset": PRESET_LABELS[preset.get()],
                    "threads": "auto" if threads.get() == AUTO_LABEL else int(threads.get()),
                }
            return True
        return collect

    def _compression(self):
        current = self.draft.get("compression") or {}
        section = self._section(
            "Compactação", "Rápida: o backup termina antes e o arquivo fica maior. Máxima: arquivo menor, "
            "mas o backup demora bem mais.")
        label = next((k for k, v in PRESET_LABELS.items() if v == current.get("preset")), "Rápida")
        preset = ui.segmented(section, list(PRESET_LABELS), lambda v: ui.highlight_segment(preset, v), label)
        preset.pack(anchor="w", pady=(12, 4))

        row = ui.plain(section)
        row.pack(fill="x", pady=(10, 0))
        ui.label(row, "Núcleos da CPU").pack(side="left")
        threads = ui.menu(row, [AUTO_LABEL] + [str(n) for n in range(1, THREAD_LIMIT + 1)], width=170)
        value = current.get("threads", "auto")
        threads.set(AUTO_LABEL if not str(value).isdigit() else str(max(1, min(int(value), THREAD_LIMIT))))
        threads.pack(side="left", padx=10)
        hint = f"Este computador tem {CPU_CORES} núcleo(s)."
        if THREAD_LIMIT < CPU_CORES:
            hint += f" Esta versão de 32 bits usa no máximo {THREAD_LIMIT}."
        elif THREAD_LIMIT > AUTO_THREADS:
            hint += " Mais de 4 usa mais memória e deixa o computador mais lento durante o backup."
        ui.label(section, hint, 12, color=ui.MUTED, wrap=620).pack(fill="x", pady=(6, 0))
        return preset, threads

    def _schedule(self):
        draft, files = self.draft, self.draft["file_backup"]
        times, days = [], {}
        if draft["db_backup_enabled"]:
            widget = ui.TimeList(
                self._section("Bancos de dados", "Cada backup de banco é completo."), "Todos os dias, nestes horários",
                draft["schedules"])
            widget.pack(fill="x", pady=(12, 0))
            times.append((draft, "schedules", widget))
        if files["enabled"]:
            section = self._section("Pastas: backup completo", "Copia tudo. Um por semana costuma bastar.")
            grid = ui.plain(section)
            grid.pack(fill="x", pady=(10, 0))
            for i, (day, text) in enumerate(zip(WEEKDAYS, DAY_NAMES)):
                check = ui.checkbox(grid, text, day in files["full_schedules"], width=110)
                check.grid(row=i % 4, column=i // 4 * 2, sticky="w", pady=4)
                field = ui.entry(grid, width=80)
                field.insert(0, files["full_schedules"].get(day, "22:00"))
                field.grid(row=i % 4, column=i // 4 * 2 + 1, sticky="w", padx=(0, 50))
                days[day] = (check, field)
            widget = ui.TimeList(
                self._section("Pastas: backup incremental", "Copia só o que mudou desde o backup anterior."),
                "Todos os dias, nestes horários", files["incremental_schedules"])
            widget.pack(fill="x", pady=(12, 0))
            times.append((files, "incremental_schedules", widget))
        if not times:
            self._section("Agenda", "Primeiro escolha o que copiar, no passo Origem.")

        def collect():
            # Um horário digitado e não adicionado também conta: ninguém deve descobrir depois que ele não rodou.
            if not all([widget.add() for _t, _k, widget in times]):
                return False
            fulls = {day: ui.parse_time(field.get()) for day, (check, field) in days.items() if check.get()}
            if not all(fulls.values()):
                self.error.configure(text="Confira os horários do backup completo: use HH:MM.")
                return False
            for target, key, widget in times:
                target[key] = list(widget.items)
            if days:
                files["full_schedules"] = fulls
            return True
        return collect

    def _retention(self):
        draft, files = self.draft, self.draft["file_backup"]
        fields = []
        if draft["db_backup_enabled"]:
            section = self._section(
                "Bancos de dados", "Depois de cada backup conferido, os que passam do limite são apagados. "
                "O mais recente nunca é apagado.")
            current = next((k for k, v in RETENTION.items() if v == draft["retention_type"]), "Por quantidade")
            draft["retention_type"] = RETENTION[current]
            ui.segmented(section, list(RETENTION), self._set_retention, current).pack(anchor="w", pady=(12, 4))
            fields += [(draft, key, self._number(section, draft[key], text))
                       for key, text in RETENTION_FIELDS[draft["retention_type"]]]
        if files["enabled"]:
            section = self._section("Pastas e arquivos", "Ao sair, um backup completo leva junto os seus incrementais.")
            fields.append((files, "retention_full_qty", self._number(
                section, files["retention_full_qty"], "backups completos, com os incrementais")))
        if not fields:
            self._section("Retenção", "Primeiro escolha o que copiar, no passo Origem.")

        def collect():
            for target, key, widget in fields:
                text = widget.get().strip()
                target[key] = int(text) if text.isdigit() else text
            return True
        return collect

    def _set_retention(self, choice):
        self.collect()
        self.draft["retention_type"] = RETENTION[choice]
        self._render()

    @staticmethod
    def _number(parent, value, text):
        row = ui.plain(parent)
        row.pack(fill="x", pady=(10, 0))
        ui.label(row, "Guardar").pack(side="left")
        widget = ui.entry(row, width=70)
        widget.insert(0, str(value))
        widget.pack(side="left", padx=10)
        ui.label(row, text).pack(side="left")
        return widget
