import customtkinter as ctk

from src.core.orchestrator import format_elapsed
from src.ui import theme as ui
from src.ui.status import is_backup, result_level

RESULTS = {"ok": "Concluído", "warn": "Com ressalvas", "error": "Falhou"}
ALL, PROBLEMS = "Tudo", "Só problemas"


class HistoryPage(ui.Page):
    title = "Histórico"
    help_topic = "Se algo falhar"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.logs = {}
        self.filter = ui.segmented(self, [ALL, PROBLEMS], self._on_filter, ALL)
        self.filter.pack(anchor="w", padx=32, pady=(0, 12))
        self.details = ctk.CTkTextbox(
            self, height=150, fg_color=ui.SURFACE, text_color=ui.TEXT, font=ui.font(13), corner_radius=8,
            border_width=1, border_color=ui.BORDER, wrap="word",
        )
        self.details.pack(side="bottom", fill="x", padx=32, pady=(12, 24))
        self.table = ui.Table(
            self, [("Data", 150), ("Operação", 140), ("Resultado", 120), ("Tamanho", 90), ("Duração", 90), ("Perfil / item", 260)],
            self._show_details,
        )
        self.table.pack(fill="both", expand=True, padx=32)
        self._show_details(None)

    def _on_filter(self, value):
        ui.highlight_segment(self.filter, value)
        self.refresh_data()

    def refresh_data(self):
        rows = []
        logs = self.app.orchestrator.db_manager.get_logs()
        self.logs = {str(log["id"]): log for log in logs}
        for row_id, log in self.logs.items():
            level = result_level(log["status"])
            if self.filter.get() == PROBLEMS and level == "ok":
                continue
            operation = "Backup" if is_backup(log) else log["integrity_check"] or "Outro"
            size = ui.format_size(log["file_size_bytes"]) if log["file_size_bytes"] else "-"
            duration = "-" if log["duration_seconds"] is None else format_elapsed(log["duration_seconds"])
            date = f"{log['timestamp'][8:10]}/{log['timestamp'][5:7]}/{log['timestamp'][:4]} {log['timestamp'][11:16]}"
            rows.append((row_id, (date, operation, RESULTS[level], size, duration, log["database_name"]), level))
        self.table.fill(rows)

    def _show_details(self, row_id):
        log = self.logs.get(row_id)
        text = (log["error_message"] or "Sem detalhes.") if log else "Selecione uma linha para ver os detalhes."
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", text)
        self.details.configure(state="disabled")
