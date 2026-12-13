"""Cores, textos e componentes compartilhados pelas telas. Cada cor é (claro, escuro)."""
import os
import re
from tkinter import filedialog, ttk

import customtkinter as ctk

from src.core.paths import assets_dir

BG = ("#F6F6F3", "#16181B")
SURFACE = ("#FFFFFF", "#1E2124")
FIELD = ("#FFFFFF", "#16181B")
BORDER = ("#DFDFDA", "#33373C")
HOVER = ("#ECECE7", "#2A2E32")
TEXT = ("#1B1D20", "#ECECE8")
MUTED = ("#5F646B", "#A0A5AC")
ACCENT = ("#0B3F78", "#7DB2EA")
ACCENT_HOVER = ("#082F5B", "#9CC5F0")
ON_ACCENT = ("#FFFFFF", "#0C1A2A")
OK = ("#1C7347", "#62C493")
WARN = ("#8A5A00", "#E3AE52")
DANGER = ("#B0261D", "#F0908A")
SIDEBAR = "#0A2342"
SIDEBAR_ACTIVE = "#173A63"

LEVEL_COLORS = {"ok": OK, "warn": WARN, "error": DANGER, "none": MUTED, "busy": ACCENT}


def font(size=13, bold=False):
    return ctk.CTkFont(family="Segoe UI", size=size, weight="bold" if bold else "normal")


def label(parent, text="", size=13, bold=False, color=TEXT, wrap=0, **kwargs):
    return ctk.CTkLabel(
        parent, text=text, font=font(size, bold), text_color=color, anchor="w", justify="left",
        wraplength=wrap, height=20, **kwargs
    )


def button(parent, text, command, kind="secondary", width=0, **kwargs):
    """primary: a ação principal da tela; secondary: as demais; danger: apaga ou substitui; link: só texto."""
    styles = {
        "primary": dict(fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=ON_ACCENT, border_width=0),
        "secondary": dict(fg_color=SURFACE, hover_color=HOVER, text_color=TEXT, border_width=1, border_color=BORDER),
        "danger": dict(fg_color=SURFACE, hover_color=HOVER, text_color=DANGER, border_width=1, border_color=DANGER),
        "link": dict(fg_color="transparent", hover_color=HOVER, text_color=ACCENT, border_width=0),
    }
    return ctk.CTkButton(
        parent, text=text, command=command, height=34, corner_radius=6, border_spacing=7, font=font(13),
        width=width or 20,
        **dict(styles[kind], **kwargs)
    )


def entry(parent, width=240, **kwargs):
    return ctk.CTkEntry(
        parent, width=width, height=34, corner_radius=6, border_width=1, font=font(13), fg_color=FIELD,
        border_color=BORDER, text_color=TEXT, placeholder_text_color=MUTED, **kwargs
    )


def menu(parent, values, command=None, width=240):
    return ctk.CTkOptionMenu(
        parent, values=values, command=command, width=width, height=34, corner_radius=6, font=font(13),
        dropdown_font=font(13), fg_color=HOVER, text_color=TEXT, button_color=HOVER, button_hover_color=BORDER,
        dropdown_fg_color=SURFACE, dropdown_text_color=TEXT, dropdown_hover_color=HOVER, dynamic_resizing=False,
    )


def checkbox(parent, text, value=False, command=None, width=24):
    widget = ctk.CTkCheckBox(
        parent, text=text, command=command, font=font(13), text_color=TEXT, fg_color=ACCENT, hover_color=ACCENT_HOVER,
        checkmark_color=ON_ACCENT, border_color=MUTED, border_width=1, checkbox_width=20, checkbox_height=20,
        corner_radius=4, width=width,
    )
    if value:
        widget.select()
    return widget


def segmented(parent, values, command, value):
    widget = ctk.CTkSegmentedButton(
        parent, values=values, command=command, font=font(13), height=36, corner_radius=6, fg_color=BORDER,
        selected_color=ACCENT, selected_hover_color=ACCENT_HOVER, unselected_color=SURFACE,
        unselected_hover_color=HOVER, text_color=TEXT,
    )
    for item in widget._buttons_dict.values():
        item.configure(border_spacing=7)
    widget.set(value)
    highlight_segment(widget, value)
    return widget


def highlight_segment(widget, value):
    """O CTkSegmentedButton usa uma cor de texto só; o item ativo precisa de contraste com o fundo."""
    for name, item in widget._buttons_dict.items():
        item.configure(text_color=ON_ACCENT if name == value else TEXT)


def card(parent, **kwargs):
    return ctk.CTkFrame(parent, fg_color=SURFACE, corner_radius=8, border_width=1, border_color=BORDER, **kwargs)


def plain(parent, **kwargs):
    return ctk.CTkFrame(parent, fg_color="transparent", corner_radius=0, **kwargs)


def scroll(parent, **kwargs):
    frame = ctk.CTkScrollableFrame(parent, fg_color="transparent", corner_radius=0, **kwargs)
    bar = frame._scrollbar

    def update(first, last):
        # Sem nada para rolar, a barra some.
        hidden = float(first) <= 0 and float(last) >= 1
        bar.configure(button_color=BG if hidden else BORDER, button_hover_color=BG if hidden else MUTED)
        bar.set(first, last)

    frame._parent_canvas.configure(yscrollcommand=update)
    return frame


def clear(frame):
    for child in frame.winfo_children():
        child.destroy()


def center_on(window, parent, width, height):
    parent.update_idletasks()
    x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - height) // 3
    window.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")


def set_window_icon(window):
    path = os.path.join(assets_dir(), "poneglyph-logo.ico")
    if os.path.exists(path):
        # O CTkToplevel troca o ícone sozinho logo depois de abrir.
        window.after(250, lambda: window.winfo_exists() and window.iconbitmap(path))


def format_size(size: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit in ("B", "KB") else f"{size:.1f} {unit}".replace(".", ",")
        size /= 1024


class Page(ctk.CTkFrame):
    """Base das telas: título, botão de ajuda do assunto e área de conteúdo."""
    title = ""
    help_topic = ""

    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent", corner_radius=0)
        self.app = app
        self.header = plain(self)
        self.header.pack(fill="x", padx=32, pady=(26, 14))
        self.title_label = label(self.header, self.title, 22, bold=True)
        self.title_label.pack(side="left")
        if self.help_topic:
            button(self.header, "?", lambda: app.show("help", topic=self.help_topic), width=34).pack(side="right")

    def refresh(self, **kwargs):
        """Chamado ao abrir a tela."""
        self.refresh_data()

    def refresh_data(self):
        """Chamado com a tela aberta: a cada minuto e quando uma operação termina."""

    def can_leave(self) -> bool:
        return True


class Dialog(ctk.CTkToplevel):
    """Confirmação com a lista do que vai acontecer. `word`: texto que precisa ser digitado para liberar o botão."""

    def __init__(self, parent, title, message, items, action, on_confirm, word=""):
        super().__init__(parent, fg_color=SURFACE)
        self.title(title)
        self.transient(parent)
        self.resizable(False, False)
        set_window_icon(self)
        center_on(self, parent, 520, 430)
        self.on_confirm = on_confirm

        footer = plain(self)
        footer.pack(side="bottom", fill="x", padx=24, pady=20)
        self.confirm_button = button(footer, action, self._confirm, "danger", width=130)
        self.confirm_button.pack(side="right")
        button(footer, "Cancelar", self.destroy, width=100).pack(side="right", padx=8)

        label(self, title, 17, bold=True).pack(fill="x", padx=24, pady=(22, 6))
        label(self, message, color=MUTED, wrap=470).pack(fill="x", padx=24)
        if word:
            row = plain(self)
            row.pack(side="bottom", fill="x", padx=24)
            label(row, f"Digite {word} para continuar:").pack(side="left")
            field = entry(row, width=170)
            field.pack(side="right")
            field.bind("<KeyRelease>", lambda _e: self.confirm_button.configure(
                state="normal" if field.get().strip().upper() == word else "disabled"))
            self.confirm_button.configure(state="disabled")
            self.after(150, field.focus_set)
        box = ctk.CTkTextbox(self, fg_color=BG, text_color=TEXT, font=font(12), corner_radius=6, wrap="none")
        box.pack(fill="both", expand=True, padx=24, pady=14)
        box.insert("1.0", "\n".join(items))
        box.configure(state="disabled")

        self.bind("<Escape>", lambda _e: self.destroy())
        self.after(100, self.grab_set)

    def _confirm(self):
        self.destroy()
        self.on_confirm()


class PathList(ctk.CTkFrame):
    """Lista editável de pastas e, se allow_files, de arquivos."""

    def __init__(self, parent, title, items, empty, allow_files=False, allow_typing=False):
        super().__init__(parent, fg_color="transparent")
        self.items, self.empty = list(items), empty
        head = plain(self)
        head.pack(fill="x")
        label(head, title).pack(side="left")
        if allow_files:
            button(head, "Adicionar arquivo", self._add_file).pack(side="right", padx=(8, 0))
        button(head, "Adicionar pasta", self._add_folder).pack(side="right")
        if allow_typing:
            # O seletor de pastas não mostra unidades de rede do usuário quando o app roda como administrador.
            row = plain(self)
            row.pack(fill="x", pady=(8, 0))
            self.field = entry(row, width=420, placeholder_text="ou digite: \\\\servidor\\pasta")
            self.field.pack(side="left")
            self.field.bind("<Return>", lambda _e: self.add_typed())
            button(row, "Adicionar", self.add_typed).pack(side="left", padx=8)
        self.body = card(self)
        self.body.pack(fill="x", pady=(8, 0))
        self._render()

    def _render(self):
        clear(self.body)
        if not self.items:
            label(self.body, self.empty, color=MUTED).pack(fill="x", padx=14, pady=12)
        for path in self.items:
            row = plain(self.body)
            row.pack(fill="x", padx=14, pady=4)
            button(row, "Remover", lambda p=path: self._remove(p), "link").pack(side="right")
            label(row, path, wrap=520).pack(side="left", fill="x", expand=True)

    def _add(self, path):
        path = os.path.normpath(path) if path else ""
        if path and os.path.normcase(path) not in map(os.path.normcase, self.items):
            self.items.append(path)
            self._render()

    def add_typed(self) -> bool:
        """Retorna False se sobrar no campo um texto que não é uma pasta válida."""
        text = self.field.get().strip()
        if os.path.isabs(text):
            self._add(text)
            self.field.delete(0, "end")
        return not text or os.path.isabs(text)

    def _add_folder(self):
        self._add(filedialog.askdirectory(parent=self, title="Escolha a pasta"))

    def _add_file(self):
        self._add(filedialog.askopenfilename(parent=self, title="Escolha o arquivo"))

    def _remove(self, path):
        self.items.remove(path)
        self._render()


def parse_time(text: str) -> str:
    """Aceita 8, 8:30, 0830 e 08h30. Retorna HH:MM ou vazio se não for um horário."""
    match = re.match(r"^(\d{1,2})(?:[:hH]?(\d{2}))?[hH]?$", text.strip())
    if not match or int(match.group(1)) > 23 or int(match.group(2) or 0) > 59:
        return ""
    return f"{int(match.group(1)):02d}:{match.group(2) or '00'}"


class TimeList(ctk.CTkFrame):
    """Horários do dia, com atalhos de intervalo."""
    PRESETS = {f"A cada {h} hora{'s' if h > 1 else ''}": h for h in (1, 2, 3, 4, 6, 8, 12)}

    def __init__(self, parent, title, items):
        super().__init__(parent, fg_color="transparent")
        self.items = sorted(set(items))
        label(self, title).pack(fill="x")
        row = plain(self)
        row.pack(fill="x", pady=(8, 0))
        self.field = entry(row, width=90, placeholder_text="23:00")
        self.field.pack(side="left")
        self.field.bind("<Return>", lambda _e: self.add())
        button(row, "Adicionar horário", self.add).pack(side="left", padx=8)
        self.preset = menu(row, list(self.PRESETS), self._apply_preset, width=160)
        self.preset.set("Usar intervalo")
        self.preset.pack(side="left")
        button(row, "Limpar", lambda: self._set([]), "link").pack(side="left", padx=8)
        self.error = label(self, "", 12, color=DANGER)
        self.chips = plain(self)
        self.chips.pack(fill="x", pady=(8, 0))
        self._set(self.items)

    def _set(self, items):
        self.items = sorted(set(items))
        self.error.pack_forget()
        clear(self.chips)
        if not self.items:
            label(self.chips, "Nenhum horário: este backup só roda manualmente.", color=MUTED).pack(fill="x")
        for i, text in enumerate(self.items):
            chip = button(self.chips, f"{text}   ×", lambda t=text: self._set([x for x in self.items if x != t]), width=78)
            chip.grid(row=i // 8, column=i % 8, padx=(0, 6), pady=3)

    def add(self) -> bool:
        text = self.field.get()
        if not text.strip():
            return True
        value = parse_time(text)
        if not value:
            self.error.configure(text="Use o formato HH:MM, por exemplo 23:00.")
            self.error.pack(fill="x", after=self.field.master)
            return False
        self.field.delete(0, "end")
        self._set(self.items + [value])
        return True

    def _apply_preset(self, choice):
        self._set([f"{h:02d}:00" for h in range(0, 24, self.PRESETS[choice])])
        self.preset.set("Usar intervalo")


def style_tables(window):
    """O Treeview é do ttk: não acompanha sozinho o tema nem a escala do CustomTkinter."""
    dark = 1 if ctk.get_appearance_mode() == "Dark" else 0
    scale = ctk.ScalingTracker.get_window_scaling(window)
    style = ttk.Style(window)
    style.theme_use("clam")
    style.configure(
        "P.Treeview", background=SURFACE[dark], fieldbackground=SURFACE[dark], foreground=TEXT[dark], borderwidth=0,
        relief="flat", rowheight=int(32 * scale), font=("Segoe UI", -int(13 * scale)),
    )
    style.configure(
        "P.Treeview.Heading", background=SURFACE[dark], foreground=MUTED[dark], borderwidth=0, relief="flat",
        padding=(int(4 * scale), int(8 * scale)), font=("Segoe UI", -int(12 * scale)),
    )
    style.map("P.Treeview", background=[("selected", ACCENT[dark])], foreground=[("selected", ON_ACCENT[dark])])
    style.map("P.Treeview.Heading", background=[("active", HOVER[dark])])
    style.layout("P.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])


class Table(ctk.CTkFrame):
    """Tabela com seleção de uma linha. columns: [(título, largura)]; a última coluna ocupa a sobra."""

    def __init__(self, parent, columns, on_select, height=8):
        super().__init__(parent, fg_color=SURFACE, corner_radius=8, border_width=1, border_color=BORDER)
        style_tables(self.winfo_toplevel())
        ids = [str(i) for i in range(len(columns))]
        scale = ctk.ScalingTracker.get_window_scaling(self.winfo_toplevel())
        self.tree = ttk.Treeview(
            self, columns=ids, show="headings", style="P.Treeview", selectmode="browse", height=height
        )
        for i, (title, width) in zip(ids, columns):
            self.tree.heading(i, text=title, anchor="w")
            self.tree.column(i, width=int(width * scale), minwidth=40, anchor="w", stretch=i == ids[-1])
        bar = ctk.CTkScrollbar(
            self, command=self.tree.yview, button_color=BORDER, button_hover_color=MUTED, fg_color="transparent"
        )
        self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y", padx=(0, 4), pady=6)
        self.tree.pack(fill="both", expand=True, padx=(8, 0), pady=6)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: on_select(self.selected()))

    def fill(self, rows):
        """rows: [(id, valores, nível)]. Mantém a seleção se a linha continuar existindo."""
        selected = self.selected()
        self.tree.delete(*self.tree.get_children())
        dark = 1 if ctk.get_appearance_mode() == "Dark" else 0
        for level in ("warn", "error"):
            self.tree.tag_configure(level, foreground=LEVEL_COLORS[level][dark])
        for row_id, values, level in rows:
            self.tree.insert("", "end", iid=row_id, values=values, tags=(level,))
        if selected and self.tree.exists(selected):
            self.tree.selection_set(selected)

    def selected(self):
        return next(iter(self.tree.selection()), None)
