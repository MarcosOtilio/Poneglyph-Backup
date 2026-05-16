import os
import sys
import pathlib
import customtkinter as ctk
from tkinter import ttk, messagebox
from customtkinter import filedialog
from src.core.orchestrator import Orchestrator
from src.ui.tray_manager import TrayManager
from src.config import ConfigManager
from datetime import datetime

class DynamicListFrame(ctk.CTkFrame):
    def __init__(self, master, title, items, add_text="+ Adicionar", is_path=False, title_font=None, **kwargs):
        super().__init__(master, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=8, border_width=1, border_color=("#E5E7EB", "#374151"), **kwargs)
        self.is_path = is_path
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=15, pady=(15, 5))
        if title_font is None: title_font = ctk.CTkFont(size=14, weight="bold")
        ctk.CTkLabel(header, text=title, font=title_font, text_color=("#111827", "#F9FAFB")).pack(side="left")
        ctk.CTkButton(header, text=add_text, width=80, fg_color="transparent", text_color=("#3B82F6", "#60A5FA"), border_width=1, border_color=("#3B82F6", "#60A5FA"), hover_color=("#EFF6FF", "#1E3A8A"), command=self.add_item).pack(side="right")
        
        self.list_frame = ctk.CTkScrollableFrame(self, height=140, fg_color="transparent")
        self.list_frame.pack(fill="both", expand=True, padx=10, pady=10)
        self.row_widgets = []
        self.set_items(items)

    def set_items(self, items):
        for r, e in self.row_widgets:
            r.destroy()
        self.row_widgets.clear()
        for i in items:
            self._create_row(i)

    def _create_row(self, text):
        row = ctk.CTkFrame(self.list_frame, fg_color="transparent")
        row.pack(fill="x", pady=2)
        entry = ctk.CTkEntry(row, justify="left" if self.is_path else "center", fg_color=("#F9FAFB", "#374151"), border_width=0, text_color=("#111827", "#F9FAFB"))
        entry.pack(side="left", fill="x", expand=True, padx=(0, 5))
        entry.insert(0, text)
        if self.is_path:
            entry.configure(state="disabled")
        else:
            entry.bind('<KeyRelease>', lambda e, w=entry: self._time_mask(e, w))
        btn_del = ctk.CTkButton(row, text="X", width=30, fg_color="transparent", text_color="#E74C3C", hover_color=("#FEE2E2", "#7F1D1D"), 
                                command=lambda r=row, e=entry: self._delete_row(r, e))
        btn_del.pack(side="right")
        self.row_widgets.append((row, entry))

    def _time_mask(self, event, widget):
        if event.keysym in ('BackSpace', 'Delete', 'Left', 'Right', 'Up', 'Down', 'Tab'): return
        raw = widget.get().replace(':', '')
        digits = ''.join([c for c in raw if c.isdigit()])[:4]
        if len(digits) >= 2 and int(digits[:2]) > 23: digits = '23' + digits[2:]
        if len(digits) >= 4 and int(digits[2:4]) > 59: digits = digits[:2] + '59'
        formatted = digits
        if len(digits) >= 3: formatted = digits[:2] + ':' + digits[2:]
        if formatted != widget.get():
            widget.delete(0, 'end')
            widget.insert(0, formatted)

    def add_item(self):
        if self.is_path:
            path = filedialog.askdirectory(title="Selecione a pasta de Backup")
            if path: self._create_row(path.replace("/", "\\"))
        else: self._create_row("00:00")

    def _delete_row(self, row, entry):
        row.destroy()
        self.row_widgets = [rw for rw in self.row_widgets if rw[1] != entry]

    def get_items(self):
        return [entry.get().strip() for row, entry in self.row_widgets if entry.get().strip()]

class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Poneglyph Backup - Enterprise")
        self.geometry("1050x700")
        
        self.config_mgr = ConfigManager()
        ctk.set_appearance_mode(self.config_mgr.get("theme", "Light"))
        
        self.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self.orchestrator = Orchestrator()
        self.orchestrator.set_callback(self.on_state_change)
        self.tray = TrayManager(self)
        self.tray.setup_tray()
        
        self.active_conn_idx = 0
        self._build_ui()
        
        # Injeção da Logomarca nativa
        icon_path = os.path.join(self._get_assets_path(), "..", "poneglyph-logo.ico")
        if os.path.exists(icon_path):
            try: self.iconbitmap(os.path.normpath(icon_path))
            except: pass
        self.switch_view("backup")
        self.update_logs_grid()

    def _get_assets_path(self):
        if getattr(sys, 'frozen', False):
            base_path = pathlib.Path(sys._MEIPASS) / "assets"
        else:
            base_path = pathlib.Path(__file__).resolve().parent.parent / "assets"
        return str(base_path)

    def _load_icon(self, filename, size=(24, 24)):
        from PIL import Image
        import os
        path = os.path.join(self._get_assets_path(), filename)
        if not os.path.exists(path):
            img = Image.new("RGBA", size, (200, 200, 200, 0))
            return ctk.CTkImage(img, img, size)
        img = Image.open(path)
        return ctk.CTkImage(img, img, size)

    def _get_connections_list(self):
        return self.config_mgr.current_config.get("connections", [])

    def _get_active_conn(self):
        conns = self._get_connections_list()
        if not conns: return {}
        if self.active_conn_idx >= len(conns): self.active_conn_idx = 0
        return conns[self.active_conn_idx]

    def _build_ui(self):
        # 1. Sidebar (Menu Lateral Acronis Style)
        self.sidebar = ctk.CTkFrame(self, fg_color=("#042042", "#042042"), corner_radius=0, width=220)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        
        logo_bg = ctk.CTkFrame(self.sidebar, fg_color="transparent", corner_radius=0)
        logo_bg.pack(pady=(30, 40), padx=20, fill="x")
        self.logo_label = ctk.CTkLabel(logo_bg, text="", image=self._load_icon("logomarca.png", (140, 40)))
        self.logo_label.pack(pady=15)
        
        self.btn_backup = self._create_nav_button("  BACKUP", "backup", "backup.png")
        self.btn_settings = self._create_nav_button("  CONEXÃO", "settings", "connection.png")
        self.btn_automation = self._create_nav_button("  AUTOMAÇÃO", "automation", "automation.png")
        self.btn_activity = self._create_nav_button("  ACTIVITY", "activity", "activity.png")
        
        # Theme Toggle no rodapé do Sidebar
        self.theme_menu = ctk.CTkOptionMenu(self.sidebar, values=["Light", "Dark"], command=self.change_theme, fg_color="#09346E", button_color="#09346E", text_color="white", width=180)
        self.theme_menu.pack(side="bottom", pady=30)
        self.theme_menu.set(self.config_mgr.get("theme", "Light"))
        
        # 2. Main Content Area
        self.main_container = ctk.CTkFrame(self, fg_color=("#F2F4F7", "#1E1E1E"), corner_radius=0)
        self.main_container.pack(side="left", fill="both", expand=True)
        
        # Profile Selector Bar & Management (Header agrupado)
        self.profile_bar = ctk.CTkFrame(self.main_container, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=8, border_width=1, border_color=("#E5E7EB", "#374151"))
        self.profile_bar.pack(fill="x", padx=40, pady=(30, 20))
        
        ctk.CTkLabel(self.profile_bar, text="Conexão:", font=ctk.CTkFont(size=14, weight="bold"), text_color=("#4B5563", "#9CA3AF")).pack(side="left", padx=(15, 5), pady=15)
        self.conn_var = ctk.StringVar()
        self.combo_conns = ctk.CTkOptionMenu(self.profile_bar, variable=self.conn_var, command=self._on_connection_selected, width=220, fg_color=("#F9FAFB", "#374151"), text_color=("#111827", "#F9FAFB"), button_color=("#E5E7EB", "#4B5563"), button_hover_color=("#D1D5DB", "#6B7280"))
        self.combo_conns.pack(side="left", padx=5, pady=15)
        
        # Botões de gerenciamento
        self.btn_add_conn = ctk.CTkButton(self.profile_bar, text="Novo", image=self._load_icon("new_conn.png", (16,16)), compound="left", fg_color="transparent", text_color=("#3B82F6", "#60A5FA"), hover_color=("#E5E7EB", "#374151"), border_width=0, font=ctk.CTkFont(size=14, weight="bold"), width=70, command=self._action_new_conn)
        self.btn_add_conn.pack(side="left", padx=5)
        
        self.btn_del_conn = ctk.CTkButton(self.profile_bar, text="Excluir", image=self._load_icon("delete.png", (16,16)), compound="left", font=ctk.CTkFont(size=14), fg_color="transparent", text_color="#E74C3C", hover_color=("#E5E7EB", "#374151"), border_width=0, width=70, command=self._action_del_conn)
        self.btn_del_conn.pack(side="left", padx=5)
        
        self.btn_export_conn = ctk.CTkButton(self.profile_bar, text="Exportar", image=self._load_icon("export.png", (16,16)), compound="left", font=ctk.CTkFont(size=14), fg_color="transparent", text_color=("#6B7280", "#9CA3AF"), hover_color=("#E5E7EB", "#374151"), border_width=0, width=70, command=self.action_export_conn)
        self.btn_export_conn.pack(side="right", padx=(5, 15))
        
        self.btn_import_conn = ctk.CTkButton(self.profile_bar, text="Importar", image=self._load_icon("import.png", (16,16)), compound="left", font=ctk.CTkFont(size=14), fg_color="transparent", text_color=("#6B7280", "#9CA3AF"), hover_color=("#E5E7EB", "#374151"), border_width=0, width=70, command=self.action_import_conn)
        self.btn_import_conn.pack(side="right", padx=5)
        
        # Views Container
        self.views_container = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.views_container.pack(fill="both", expand=True, padx=40, pady=(0, 20))
        
        self.views = {}
        self.view_backup = ctk.CTkFrame(self.views_container, fg_color="transparent")
        self.view_settings = ctk.CTkFrame(self.views_container, fg_color="transparent")
        self.view_automation = ctk.CTkFrame(self.views_container, fg_color="transparent")
        self.view_activity = ctk.CTkFrame(self.views_container, fg_color="transparent")
        
        self.views["backup"] = self.view_backup
        self.views["settings"] = self.view_settings
        self.views["automation"] = self.view_automation
        self.views["activity"] = self.view_activity
        
        self._build_view_backup()
        self._build_view_settings()
        self._build_view_automation()
        self._build_view_activity()
        
        self._refresh_conn_dropdown()

    def _create_nav_button(self, text, nav_id, icon_file):
        btn = ctk.CTkButton(self.sidebar, text=text, image=self._load_icon(icon_file, (24,24)), compound="left", fg_color="transparent", text_color="#899AA8", font=ctk.CTkFont(size=14, weight="bold"), anchor="w", width=220, height=55, corner_radius=0, hover_color="#09346E", command=lambda: self.switch_view(nav_id))
        btn.pack()
        return btn

    def switch_view(self, view_id):
        for vid, frame in self.views.items(): frame.pack_forget()
        self.views[view_id].pack(fill="both", expand=True)
        buttons = {"backup": self.btn_backup, "settings": self.btn_settings, "automation": self.btn_automation, "activity": self.btn_activity}
        for vid, btn in buttons.items():
            if vid == view_id: btn.configure(fg_color="#09346E", text_color="#FFFFFF")
            else: btn.configure(fg_color="transparent", text_color="#899AA8")

    def change_theme(self, new_theme: str):
        ctk.set_appearance_mode(new_theme)
        cfg = self.config_mgr.current_config
        cfg["theme"] = new_theme
        self.config_mgr.save_config(cfg)

    def _build_view_backup(self):
        flow_center = ctk.CTkFrame(self.view_backup, fg_color="transparent")
        flow_center.place(relx=0.5, rely=0.45, anchor="center")
        
        card_src = ctk.CTkFrame(flow_center, fg_color=("#FFFFFF", "#2B2B2B"), width=240, height=260, corner_radius=12, border_width=1, border_color=("#E5E7EB", "#374151"))
        card_src.pack_propagate(False)
        card_src.grid(row=0, column=0, padx=20)
        ctk.CTkLabel(card_src, text="", image=self._load_icon("source.png", (70, 70))).pack(pady=(50, 10))
        self.lbl_src_title = ctk.CTkLabel(card_src, text="Entire PC", font=ctk.CTkFont(size=18, weight="bold"), text_color=("#111827", "#F9FAFB"))
        self.lbl_src_title.pack()
        
        lbl_conn = ctk.CTkLabel(flow_center, text="· · · · ·  ( ℹ )  · · · · ·", font=ctk.CTkFont(size=30, weight="bold"), text_color=("#3B82F6", "#60A5FA"))
        lbl_conn.grid(row=0, column=1)
        
        card_dest = ctk.CTkFrame(flow_center, fg_color=("#FFFFFF", "#2B2B2B"), width=240, height=260, corner_radius=12, border_width=1, border_color=("#E5E7EB", "#374151"))
        card_dest.pack_propagate(False)
        card_dest.grid(row=0, column=2, padx=20)
        ctk.CTkLabel(card_dest, text="", image=self._load_icon("dest.png", (70, 70))).pack(pady=(50, 10))
        self.lbl_dest_title = ctk.CTkLabel(card_dest, text="Acronis Cloud", font=ctk.CTkFont(size=18, weight="bold"), text_color=("#111827", "#F9FAFB"))
        self.lbl_dest_title.pack()
        self.lbl_dest_sub = ctk.CTkLabel(card_dest, text="Destinos mapeados", text_color=("#6B7280", "#9CA3AF"))
        self.lbl_dest_sub.pack()

        footer = ctk.CTkFrame(self.view_backup, fg_color="transparent")
        footer.pack(side="bottom", fill="x")
        
        ctk.CTkFrame(footer, height=1, fg_color=("#E5E7EB", "#374151")).pack(side="top", fill="x", pady=(0, 15))
        
        self.lbl_next_run = ctk.CTkLabel(footer, text="Next backup: Not scheduled", font=ctk.CTkFont(size=14), text_color=("#6B7280", "#9CA3AF"))
        self.lbl_next_run.pack(side="left", padx=10)
        
        self.btn_run_main = ctk.CTkButton(footer, text="Executar Agora", fg_color="transparent", text_color=("#3B82F6", "#60A5FA"), border_color=("#3B82F6", "#60A5FA"), border_width=2, hover_color=("#EFF6FF", "#1E3A8A"), font=ctk.CTkFont(size=14, weight="bold"), height=40, command=self.action_manual_backup)
        self.btn_run_main.pack(side="right", padx=10)
        
        self.btn_restore = ctk.CTkButton(footer, text="Restaurar", fg_color="transparent", text_color=("#F59E0B", "#FCD34D"), border_color=("#F59E0B", "#FCD34D"), border_width=2, hover_color=("#FEF3C7", "#78350F"), font=ctk.CTkFont(size=14, weight="bold"), height=40, command=self.action_restore_backup)
        self.btn_restore.pack(side="right", padx=10)

    def _build_view_settings(self):
        action_bar = ctk.CTkFrame(self.view_settings, fg_color="transparent")
        action_bar.pack(side="bottom", fill="x", pady=20)
        
        self.btn_test = ctk.CTkButton(action_bar, text="Testar Conexão", image=self._load_icon("test.png", (20,20)), compound="left", font=ctk.CTkFont(size=14, weight="bold"), fg_color="transparent", text_color=("#F59E0B", "#FCD34D"), border_color=("#F59E0B", "#FCD34D"), border_width=2, hover_color=("#FEF3C7", "#78350F"), command=self.action_test_connection, height=40)
        self.btn_test.pack(side="left")
        self.btn_save_conn = ctk.CTkButton(action_bar, text="Salvar Configuração", fg_color=("#3B82F6", "#3B82F6"), hover_color=("#2563EB", "#2563EB"), text_color="white", command=self.save_connections, height=40)
        self.btn_save_conn.pack(side="right")
        
        card = ctk.CTkScrollableFrame(self.view_settings, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=12, border_width=1, border_color=("#E5E7EB", "#374151"))
        card.pack(side="top", fill="both", expand=True, pady=(0, 10))
        
        main_grid = ctk.CTkFrame(card, fg_color="transparent")
        main_grid.pack(fill="both", expand=True, padx=20, pady=20)
        main_grid.grid_columnconfigure(0, weight=1)
        main_grid.grid_columnconfigure(1, weight=1)
        
        col1 = ctk.CTkFrame(main_grid, fg_color="transparent")
        col1.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        
        col2 = ctk.CTkFrame(main_grid, fg_color="transparent")
        col2.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        
        ctk.CTkLabel(col1, text="Credenciais de Acesso (SQL Server)", font=ctk.CTkFont(size=18, weight="bold"), text_color=("#111827", "#F9FAFB")).pack(anchor="w", pady=(0, 10))
        
        grid = ctk.CTkFrame(col1, fg_color="transparent")
        grid.pack(fill="x")
        
        def make_label(r, c, txt): ctk.CTkLabel(grid, text=txt, text_color=("#4B5563", "#9CA3AF")).grid(row=r, column=c, sticky="e", padx=10, pady=8)
        
        make_label(0, 0, "Perfil:")
        self.entry_name = ctk.CTkEntry(grid, width=250, fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_name.grid(row=0, column=1, sticky="w", pady=8, padx=(0, 10))
        
        make_label(1, 0, "Host/IP:")
        self.entry_host = ctk.CTkEntry(grid, width=250, fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_host.grid(row=1, column=1, sticky="w", pady=8, padx=(0, 10))
        
        make_label(2, 0, "Porta:")
        self.entry_port = ctk.CTkEntry(grid, width=100, fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_port.grid(row=2, column=1, sticky="w", pady=8)
        
        make_label(3, 0, "Banco:")
        self.entry_db = ctk.CTkEntry(grid, width=250, fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_db.grid(row=3, column=1, sticky="w", pady=8, padx=(0, 10))
        
        make_label(4, 0, "Instância:")
        self.entry_instance = ctk.CTkEntry(grid, width=250, placeholder_text="Opcional", fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_instance.grid(row=4, column=1, sticky="w", pady=8)
        
        make_label(5, 0, "Usuário:")
        self.entry_user = ctk.CTkEntry(grid, width=250, fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_user.grid(row=5, column=1, sticky="w", pady=8, padx=(0, 10))
        
        make_label(6, 0, "Senha:")
        frame_pwd = ctk.CTkFrame(grid, fg_color="transparent")
        frame_pwd.grid(row=6, column=1, sticky="w", pady=8)
        self.entry_pass = ctk.CTkEntry(frame_pwd, width=210, show="*", placeholder_text="Omitida", fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_pass.pack(side="left")
        self.btn_eye = ctk.CTkButton(frame_pwd, text="", image=self._load_icon("eye.png", (16,16)), width=35, fg_color=("#E5E7EB", "#4B5563"), text_color=("#111827", "#F9FAFB"), hover_color=("#D1D5DB", "#6B7280"), command=self._toggle_pwd)
        self.btn_eye.pack(side="left", padx=(5, 0))
        
        self.dest_list = DynamicListFrame(col2, "Destinos do Backup", [], add_text="+ Local", is_path=True, title_font=ctk.CTkFont(size=14, weight="bold"))
        self.dest_list.pack(fill="both", expand=True)
        
    def _toggle_pwd(self):
        if self.entry_pass.cget("show") == "*":
            self.entry_pass.configure(show=""); self.btn_eye.configure(image=self._load_icon("eye_off.png", (16,16))) 
        else:
            self.entry_pass.configure(show="*"); self.btn_eye.configure(image=self._load_icon("eye.png", (16,16))) 

    def _build_view_automation(self):
        action_bar = ctk.CTkFrame(self.view_automation, fg_color="transparent")
        action_bar.pack(side="bottom", fill="x", pady=20)
        
        self.btn_save_gfs = ctk.CTkButton(action_bar, text="Salvar Automação", fg_color=("#3B82F6", "#3B82F6"), hover_color=("#2563EB", "#2563EB"), text_color="white", command=self.save_gfs, height=40)
        self.btn_save_gfs.pack(side="right")
        self.btn_gfs_manual = ctk.CTkButton(action_bar, text="Forçar Expurgo", image=self._load_icon("force.png", (20,20)), compound="left", font=ctk.CTkFont(size=14, weight="bold"), fg_color="transparent", text_color=("#E67E22", "#F39C12"), border_color=("#E67E22", "#F39C12"), border_width=2, hover_color=("#FEF3C7", "#78350F"), command=self.action_manual_gfs, height=40)
        self.btn_gfs_manual.pack(side="left")

        card = ctk.CTkScrollableFrame(self.view_automation, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=12, border_width=1, border_color=("#E5E7EB", "#374151"))
        card.pack(side="top", fill="both", expand=True, pady=(0, 10))
        
        main_grid = ctk.CTkFrame(card, fg_color="transparent")
        main_grid.pack(fill="both", expand=True, padx=20, pady=20)
        main_grid.grid_columnconfigure(0, weight=1)
        main_grid.grid_columnconfigure(1, weight=1)
        
        col1 = ctk.CTkFrame(main_grid, fg_color="transparent")
        col1.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        
        col2 = ctk.CTkFrame(main_grid, fg_color="transparent")
        col2.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        
        ctk.CTkLabel(col1, text="Retenção e Expurgo (Limpeza)", font=ctk.CTkFont(size=18, weight="bold"), text_color=("#111827", "#F9FAFB")).pack(anchor="w", pady=(0, 5))
        
        self.container_retention = ctk.CTkFrame(col1, fg_color="transparent")
        self.container_retention.pack(fill="x", padx=0, pady=0)
        
        self.retention_mode = ctk.CTkOptionMenu(self.container_retention, values=["QUANTITY", "AGE", "GFS"], command=self._on_retention_mode_change, width=200, fg_color=("#F9FAFB", "#374151"), text_color=("#111827", "#F9FAFB"), button_color=("#E5E7EB", "#4B5563"), button_hover_color=("#D1D5DB", "#6B7280"))
        self.retention_mode.pack(anchor="w", pady=10)
        
        self.frame_qty = ctk.CTkFrame(self.container_retention, fg_color="transparent")
        ctk.CTkLabel(self.frame_qty, text="Manter os últimos X backups:").pack(side="left", padx=(0, 5))
        self.entry_qty = ctk.CTkEntry(self.frame_qty, width=80, justify="center", fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_qty.pack(side="left")
        
        self.frame_age = ctk.CTkFrame(self.container_retention, fg_color="transparent")
        ctk.CTkLabel(self.frame_age, text="Apagar backups mais velhos que X dias:").pack(side="left", padx=(0, 5))
        self.entry_age = ctk.CTkEntry(self.frame_age, width=80, justify="center", fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_age.pack(side="left")
        
        self.frame_gfs = ctk.CTkFrame(self.container_retention, fg_color="transparent")
        btn_gfs_info = ctk.CTkButton(self.frame_gfs, text="O que é GFS?", image=self._load_icon("info.png", (16,16)), compound="left", font=ctk.CTkFont(size=14), width=100, fg_color="transparent", text_color=("#3B82F6", "#60A5FA"), hover_color=("#E5E7EB", "#374151"), command=self.show_gfs_info)
        btn_gfs_info.grid(row=0, column=0, padx=(0, 10), pady=2)
        
        ctk.CTkLabel(self.frame_gfs, text="Diários:").grid(row=1, column=0, sticky="e", padx=(5, 5), pady=2)
        self.entry_daily = ctk.CTkEntry(self.frame_gfs, width=60, justify="center", fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_daily.grid(row=1, column=1)
        ctk.CTkLabel(self.frame_gfs, text="Semanais:").grid(row=2, column=0, sticky="e", padx=5, pady=2)
        self.entry_weekly = ctk.CTkEntry(self.frame_gfs, width=60, justify="center", fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_weekly.grid(row=2, column=1)
        ctk.CTkLabel(self.frame_gfs, text="Mensais:").grid(row=3, column=0, sticky="e", padx=5, pady=2)
        self.entry_monthly = ctk.CTkEntry(self.frame_gfs, width=60, justify="center", fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_monthly.grid(row=3, column=1)
        
        self.sched_list = DynamicListFrame(col2, "Cronograma Automático (HH:MM)", [], add_text="+ Horário", is_path=False, title_font=ctk.CTkFont(size=14, weight="bold"))
        self.sched_list.pack(fill="both", expand=True)
        
        ctk.CTkFrame(col1, height=1, fg_color=("#E5E7EB", "#374151")).pack(fill="x", pady=15)
        
        sec_frame = ctk.CTkFrame(col1, fg_color="transparent")
        sec_frame.pack(fill="x", pady=5)
        
        dbcc_container = ctk.CTkFrame(sec_frame, fg_color="transparent")
        dbcc_container.pack(anchor="w", pady=5)
        self.switch_dbcc = ctk.CTkSwitch(dbcc_container, text="DBCC CHECKDB de Segurança", progress_color="#2ECC71")
        self.switch_dbcc.pack(side="left")
        
        btn_dbcc_info = ctk.CTkButton(dbcc_container, text="?", image=self._load_icon("info.png", (16,16)), compound="left", font=ctk.CTkFont(size=14, weight="bold"), width=30, fg_color="transparent", text_color=("#3B82F6", "#60A5FA"), hover_color=("#E5E7EB", "#374151"), command=self.show_dbcc_info)
        btn_dbcc_info.pack(side="left", padx=(10, 0))
        
        timeout_f = ctk.CTkFrame(sec_frame, fg_color="transparent")
        timeout_f.pack(anchor="w", pady=10)
        ctk.CTkLabel(timeout_f, text="Timeout da Conexão ODBC (seg):").pack(side="left", padx=(0, 5))
        self.entry_timeout = ctk.CTkEntry(timeout_f, width=80, justify="center", fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_timeout.pack(side="left")

    def _on_retention_mode_change(self, mode: str):
        self.frame_qty.pack_forget()
        self.frame_age.pack_forget()
        self.frame_gfs.pack_forget()
        if mode == "QUANTITY": self.frame_qty.pack(pady=10, anchor="w")
        elif mode == "AGE": self.frame_age.pack(pady=10, anchor="w")
        elif mode == "GFS": self.frame_gfs.pack(pady=10, anchor="w")

    def show_gfs_info(self):
        msg = (
            "A retenção GFS (Grandfather-Father-Son) é uma estratégia hierárquica de backup corporativo:\n\n"
            "• Diários (Son): Mantém os últimos X backups realizados (ex: 7 dias).\n"
            "• Semanais (Father): Mantém 1 backup por semana durante X semanas (ex: 4 semanas).\n"
            "• Mensais (Grandfather): Mantém 1 backup por mês durante X meses (ex: 12 meses).\n\n"
            "Isso permite voltar no tempo em longos períodos sem consumir muito espaço em disco!"
        )
        messagebox.showinfo("O que é Retenção GFS?", msg)

    def show_dbcc_info(self):
        msg = (
            "DBCC CHECKDB (Database Console Command):\n\n"
            "É uma rotina crítica de validação interna executada diretamente no motor do SQL Server.\n\n"
            "• Verifica a integridade lógica e física de todos os objetos do banco de dados antes de iniciar a extração do backup.\n"
            "• Garante que você nunca faça um backup de um banco de dados corrompido, evitando falsas sensações de segurança.\n"
            "• Pode consumir recursos de processamento no servidor de banco de dados durante sua execução."
        )
        messagebox.showinfo("DBCC CHECKDB", msg)

    def _build_view_activity(self):
        frame_cards = ctk.CTkFrame(self.view_activity, fg_color="transparent")
        frame_cards.pack(fill="x", pady=(0, 15))
        
        def make_card(parent, title, value_color):
            c = ctk.CTkFrame(parent, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=8, border_width=1, border_color=("#E5E7EB", "#374151"))
            c.pack(side="left", fill="both", expand=True, padx=5)
            ctk.CTkLabel(c, text=title, font=ctk.CTkFont(size=12), text_color=("#6B7280", "#9CA3AF")).pack(pady=(15, 0))
            lbl = ctk.CTkLabel(c, text="--", font=ctk.CTkFont(size=24, weight="bold"), text_color=value_color)
            lbl.pack(pady=(5, 15))
            return lbl

        self.lbl_status = make_card(frame_cards, "Status Global", ("#2ECC71", "#2ECC71"))
        self.lbl_storage = make_card(frame_cards, "Armazenamento", ("#111827", "#F9FAFB"))
        
        filter_bar = ctk.CTkFrame(self.view_activity, fg_color="transparent")
        filter_bar.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(filter_bar, text="Filtrar Período:", font=ctk.CTkFont(weight="bold", size=14)).pack(side="left", padx=(5, 10))
        self.combo_filter_logs = ctk.CTkOptionMenu(filter_bar, values=["Últimos 7 dias", "Últimos 15 dias", "Últimos 30 dias", "Todo o Período"], command=self._on_log_filter_change)
        self.combo_filter_logs.pack(side="left")
        self.combo_filter_logs.set("Últimos 7 dias")
        self.log_filter_days = 7
        
        card = ctk.CTkFrame(self.view_activity, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=12, border_width=1, border_color=("#E5E7EB", "#374151"))
        card.pack(fill="both", expand=True)
        
        self.tree = ttk.Treeview(card, columns=("Data", "Banco", "Status", "Tamanho", "Integridade"), show='headings')
        for col in self.tree["columns"]:
            self.tree.heading(col, text=col)
            self.tree.column(col, anchor="center")
            
        self.tree.tag_configure("SUCCESS", foreground="#2ECC71") 
        self.tree.tag_configure("ERROR", foreground="#E74C3C")
        self.tree.pack(fill="both", expand=True, padx=2, pady=2)
        
        self.tree.bind("<Double-1>", self._on_activity_double_click)
        self.current_logs_map = {}

    def _on_log_filter_change(self, choice):
        if choice == "Últimos 7 dias": self.log_filter_days = 7
        elif choice == "Últimos 15 dias": self.log_filter_days = 15
        elif choice == "Últimos 30 dias": self.log_filter_days = 30
        else: self.log_filter_days = 0
        self.update_logs_grid()

    def _on_activity_double_click(self, event):
        selection = self.tree.selection()
        if not selection: return
        item_id = selection[0]
        log = self.current_logs_map.get(item_id)
        if not log: return
        
        msg = f"Data: {log['timestamp']}\nBanco: {log['database_name']}\nStatus: {log['status']}\nIntegridade DBCC: {log['integrity_check']}\n\n"
        if log.get("error_message"):
            msg += f"=== DETALHES TÉCNICOS DA FALHA ===\n{log['error_message']}"
        else:
            msg += "Nenhuma falha registrada. Execução imaculada."
            
        # Cria janela de texto para suportar Tracebacks grandes
        win = ctk.CTkToplevel(self)
        win.title("Auditoria de Evento")
        win.geometry("700x500")
        win.transient(self)
        win.grab_set()
        
        txt = ctk.CTkTextbox(win, wrap="word", font=ctk.CTkFont(size=13))
        txt.pack(fill="both", expand=True, padx=10, pady=10)
        txt.insert("1.0", msg)
        txt.configure(state="disabled")

    def _refresh_conn_dropdown(self):
        conns = self._get_connections_list()
        names = [c.get("name", f"Conexao_{i}") for i, c in enumerate(conns)]
        if not names: names = ["Nenhuma Configurada"]
        self.combo_conns.configure(values=names)
        if conns:
            self.conn_var.set(names[self.active_conn_idx])
            self._load_ui_from_active_conn()
        else: self.conn_var.set(names[0])

    def _on_connection_selected(self, choice):
        names = [c.get("name") for c in self._get_connections_list()]
        if choice in names:
            self.active_conn_idx = names.index(choice)
            self._load_ui_from_active_conn()

    def _action_new_conn(self):
        new_conn = {
            "name": f"Nova Conexão {len(self._get_connections_list()) + 1}",
            "host": "localhost", "port": 1433, "instance": "", "username": "sa", "password": "",
            "database": "DB", "destinations": [], "schedules": [],
            "retention_type": "QUANTITY", "retention_quantity": 10, "retention_age_days": 15,
            "gfs_daily": 7, "gfs_weekly": 4, "gfs_monthly": 12, "timeout": 3600, "require_dbcc": True
        }
        cfg = self.config_mgr.current_config
        cfg["connections"].append(new_conn)
        self.config_mgr.save_config(cfg)
        self.active_conn_idx = len(cfg["connections"]) - 1
        self._refresh_conn_dropdown()

    def _action_del_conn(self):
        conns = self._get_connections_list()
        if len(conns) <= 1: return messagebox.showwarning("Aviso", "O sistema precisa de pelo menos uma conexão ativa.")
        
        conn_name = self._get_active_conn().get('name', '')
        
        dialog = ctk.CTkInputDialog(text=f"Para confirmar a exclusão,\ndigite o nome exato do perfil:\n\n'{conn_name}'", title="Validação de Segurança")
        user_input = dialog.get_input()
        
        if user_input == conn_name:
            cfg = self.config_mgr.current_config
            cfg["connections"].pop(self.active_conn_idx)
            self.config_mgr.save_config(cfg)
            self.active_conn_idx = 0
            self._refresh_conn_dropdown()
            messagebox.showinfo("Sucesso", "Perfil de conexão excluído.")
        elif user_input is not None:
            messagebox.showerror("Acesso Negado", "Nome do perfil incorreto. Exclusão abortada para prevenir falha acidental.")

    def action_import_conn(self):
        file_path = filedialog.askopenfilename(filetypes=[("Arquivos JSON", "*.json")], title="Importar Configuração de Perfil")
        if file_path:
            import json
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    new_conn = json.load(f)
                if isinstance(new_conn, dict):
                    if "connections" in new_conn: conns_to_import = new_conn["connections"]
                    else: conns_to_import = [new_conn]
                elif isinstance(new_conn, list): conns_to_import = new_conn
                else: raise ValueError("Formato de arquivo JSON não reconhecido.")
                    
                cfg = self.config_mgr.current_config
                cfg["connections"].extend(conns_to_import)
                self.config_mgr.save_config(cfg)
                self.active_conn_idx = len(cfg["connections"]) - 1
                self._refresh_conn_dropdown()
                messagebox.showinfo("Importação", f"{len(conns_to_import)} perfil(is) importado(s) com sucesso!")
            except Exception as e:
                messagebox.showerror("Erro", f"Falha na importação:\n{str(e)}")

    def action_export_conn(self):
        conn = self._get_active_conn()
        if not conn: return
        file_path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("Arquivos JSON", "*.json")], title="Exportar Configuração de Perfil", initialfile=f"{conn.get('name', 'perfil')}.json")
        if file_path:
            import json
            try:
                with open(file_path, 'w', encoding='utf-8') as f:
                    json.dump(conn, f, indent=4)
                messagebox.showinfo("Exportação", f"Perfil '{conn.get('name')}' exportado com sucesso!")
            except Exception as e:
                messagebox.showerror("Erro", f"Falha na exportação:\n{str(e)}")

    def _load_ui_from_active_conn(self):
        conn = self._get_active_conn()
        if not conn: return
        
        self.entry_name.delete(0, 'end'); self.entry_name.insert(0, conn.get("name", ""))
        self.entry_host.delete(0, 'end'); self.entry_host.insert(0, conn.get("host", ""))
        self.entry_port.delete(0, 'end'); self.entry_port.insert(0, str(conn.get("port", "1433")))
        self.entry_instance.delete(0, 'end'); self.entry_instance.insert(0, conn.get("instance", ""))
        self.entry_db.delete(0, 'end'); self.entry_db.insert(0, conn.get("database", ""))
        self.entry_user.delete(0, 'end'); self.entry_user.insert(0, conn.get("username", ""))
        self.entry_pass.delete(0, 'end')
        self.dest_list.set_items(conn.get("destinations", []))
        
        self.sched_list.set_items(conn.get("schedules", []))
        self.retention_mode.set(conn.get("retention_type", "QUANTITY"))
        self.entry_qty.delete(0, 'end'); self.entry_qty.insert(0, str(conn.get("retention_quantity", 10)))
        self.entry_age.delete(0, 'end'); self.entry_age.insert(0, str(conn.get("retention_age_days", 15)))
        self.entry_daily.delete(0, 'end'); self.entry_daily.insert(0, str(conn.get("gfs_daily", 7)))
        self.entry_weekly.delete(0, 'end'); self.entry_weekly.insert(0, str(conn.get("gfs_weekly", 4)))
        self.entry_monthly.delete(0, 'end'); self.entry_monthly.insert(0, str(conn.get("gfs_monthly", 12)))
        
        if conn.get("require_dbcc", True): self.switch_dbcc.select()
        else: self.switch_dbcc.deselect()
        self.entry_timeout.delete(0, 'end'); self.entry_timeout.insert(0, str(conn.get("timeout", 3600)))
        self._on_retention_mode_change(self.retention_mode.get())
        
        # Update Diagram
        self.lbl_src_title.configure(text=conn.get("database", "Banco Desconhecido"))
        self.lbl_dest_sub.configure(text=f"{len(conn.get('destinations', []))} Destinos")

    def _test_connection_logic(self):
        import pyodbc
        host = self.entry_host.get()
        port = self.entry_port.get() or "1433"
        instance = self.entry_instance.get()
        db = self.entry_db.get()
        user = self.entry_user.get()
        pwd = self.entry_pass.get()
        if not pwd:
            conn = self.config_mgr.current_config["connections"][self.active_conn_idx]
            if conn.get("password"): pwd = self.config_mgr.security.decrypt_data(conn.get("password"))
                
        server_str = f"{host},{port}"
        if instance: server_str = f"{host}\\{instance},{port}"
        try:
            conn = pyodbc.connect(f"DRIVER={{SQL Server}};SERVER={server_str};DATABASE={db};UID={user};PWD={pwd}", timeout=5)
            conn.close()
            return True, "OK"
        except Exception as e: return False, str(e)

    def action_test_connection(self):
        self.btn_test.configure(text="Testando...", state="disabled")
        self.update()
        success, msg = self._test_connection_logic()
        self.btn_test.configure(text="⚡ Testar Conexão", state="normal")
        if success: 
            messagebox.showinfo("Sucesso", "Conexão com o banco efetuada!")
            self.orchestrator.db_manager.log_event(self.entry_name.get() or "Novo Perfil", "SUCESSO", 0, "TESTE CONEXÃO", "Conexão de teste bem sucedida.")
        else: 
            messagebox.showerror("Falha", "Não foi possível conectar ao banco de dados. Verifique a aba de Atividades para detalhes técnicos.")
            self.orchestrator.db_manager.log_event(self.entry_name.get() or "Novo Perfil", "FALHA CRÍTICA", 0, "TESTE CONEXÃO", msg)
        self.update_logs_grid()

    def save_connections(self):
        self.btn_save_conn.configure(text="Validando...", state="disabled")
        self.update()
        success, msg = self._test_connection_logic()
        self.btn_save_conn.configure(text="Salvar Perfil", state="normal")
        if not success: 
            messagebox.showerror("Validação Recusada", "As credenciais fornecidas não acessam o banco. A configuração NÃO foi salva. Detalhes em Atividades.")
            self.orchestrator.db_manager.log_event(self.entry_name.get() or "Novo Perfil", "FALHA CRÍTICA", 0, "VALIDAÇÃO PERFIL", msg)
            self.update_logs_grid()
            return
            
        cfg = self.config_mgr.current_config
        conn = cfg["connections"][self.active_conn_idx]
        conn["name"] = self.entry_name.get()
        conn["host"] = self.entry_host.get()
        conn["port"] = int(self.entry_port.get() or 1433)
        conn["instance"] = self.entry_instance.get()
        conn["database"] = self.entry_db.get()
        conn["username"] = self.entry_user.get()
        conn["destinations"] = self.dest_list.get_items()
        
        pwd = self.entry_pass.get()
        if pwd: conn["password"] = self.config_mgr.security.encrypt_data(pwd)
            
        self.config_mgr.save_config(cfg)
        self._refresh_conn_dropdown()
        messagebox.showinfo("Blindagem Ativa", "Perfil validado e salvo!")

    def save_gfs(self):
        try:
            cfg = self.config_mgr.current_config
            conn = cfg["connections"][self.active_conn_idx]
            conn_name = conn.get("name", "Desconhecido")
            conn["schedules"] = self.sched_list.get_items()
            conn["retention_type"] = self.retention_mode.get()
            conn["retention_quantity"] = int(self.entry_qty.get() or 10)
            conn["retention_age_days"] = int(self.entry_age.get() or 15)
            conn["gfs_daily"] = int(self.entry_daily.get() or 7)
            conn["gfs_weekly"] = int(self.entry_weekly.get() or 4)
            conn["gfs_monthly"] = int(self.entry_monthly.get() or 12)
            conn["require_dbcc"] = bool(self.switch_dbcc.get())
            conn["timeout"] = int(self.entry_timeout.get() or 3600)
            
            self.config_mgr.save_config(cfg)
            messagebox.showinfo("Configuração", "Automação salva com sucesso.")
            self.orchestrator.db_manager.log_event(conn_name, "SUCESSO", 0, "CONFIGURAÇÃO", "Regras de automação atualizadas com sucesso.")
            self.update_logs_grid() 
        except Exception as e:
            messagebox.showerror("Erro", "Houve um problema ao salvar as configurações. Verifique a aba de Atividades.")
            import traceback
            self.orchestrator.db_manager.log_event(conn_name, "FALHA CRÍTICA", 0, "CONFIGURAÇÃO", f"Erro:\n{traceback.format_exc()}")
            self.update_logs_grid()

    def hide_to_tray(self): self.withdraw()

    def on_state_change(self, state, message):
        self.tray.update_state(state, message)
        def safe_ui_update():
            color = "#2ECC71" if state == "STANDBY" else "dodgerblue" if state == "PROGRESS" else "#E74C3C"
            self.lbl_status.configure(text=f"[{state}]\n{message[:60]}...", text_color=color)
            if state in ["STANDBY", "ERROR"]: self.update_logs_grid()
        self.after(0, safe_ui_update)

    def action_manual_backup(self):
        conn = self._get_active_conn()
        if not conn: return
        self.orchestrator.execute_backup_batch([conn], is_manual=True)

    def action_restore_backup(self):
        conn = self._get_active_conn()
        if not conn: return
        
        conn_name = conn.get("name", "Desconhecido")
        db_name = conn.get("database", "Desconhecido")
        
        dialog = ctk.CTkInputDialog(text=f"ALERTA VERMELHO: O Restore irá substituir TODOS OS DADOS atuais do banco de dados '{db_name}'.\n\nPara confirmar a restauração neste destino,\ndigite o nome exato do perfil de conexão:\n\n'{conn_name}'", title="Validação de Segurança - RESTORE")
        user_input = dialog.get_input()
        
        if user_input != conn_name:
            if user_input is not None:
                messagebox.showerror("Acesso Negado", "Nome do perfil incorreto. Operação de Restore abortada.")
            return
            
        file_path = filedialog.askopenfilename(filetypes=[("Poneglyph Package", "*.pgb"), ("Arquivos Bak", "*.bak")], title="Selecione o pacote para Restauração")
        if file_path:
            self.orchestrator.execute_restore_batch(conn, file_path)

    def action_manual_gfs(self):
        conn = self._get_active_conn()
        if not conn: return
        self.orchestrator.db_manager.log_event(conn.get('name', 'N/A'), "SUCESSO", 0, "EXPURGO", "Solicitação manual de expurgo disparada pelo usuário.")
        self.update_logs_grid()
        self.orchestrator.force_gfs_cleanup_batch([conn])

    def update_logs_grid(self):
        for row in self.tree.get_children(): self.tree.delete(row)
        self.current_logs_map.clear()
        
        from datetime import datetime, timedelta
        cutoff_date = (datetime.now() - timedelta(days=self.log_filter_days)).strftime("%Y-%m-%d %H:%M:%S") if getattr(self, 'log_filter_days', 0) > 0 else None
        
        for log in self.orchestrator.db_manager.get_logs():
            if cutoff_date and log["timestamp"] < cutoff_date:
                continue
            sz_mb = f"{log['file_size_bytes'] / (1024**2):.2f} MB" if log['file_size_bytes'] else "0.00 MB"
            tag = "ERROR" if log["status"] in ["FALHA CRÍTICA", "FALHA"] else "SUCCESS"
            row_id = self.tree.insert("", "end", values=(log["timestamp"], log["database_name"], log["status"], sz_mb, log["integrity_check"]), tags=(tag,))
            self.current_logs_map[row_id] = log
        self._update_telemetry()

    def _update_telemetry(self):
        total_bytes = 0
        all_schedules = []
        for conn in self._get_connections_list():
            all_schedules.extend(conn.get("schedules", []))
            for dest in conn.get("destinations", []):
                if os.path.exists(dest):
                    for f in os.listdir(dest):
                        if f.endswith(".pgb"): total_bytes += os.path.getsize(os.path.join(dest, f))
                            
        self.lbl_storage.configure(text=f"{total_bytes / (1024**3):.2f} GB" if total_bytes > 1024**3 else f"{total_bytes / (1024**2):.2f} MB")
        
        if not all_schedules: self.lbl_next_run.configure(text="Próximo backup: Desativado")
        else:
            current_time = datetime.now().strftime("%H:%M")
            future = [s for s in all_schedules if s > current_time]
            self.lbl_next_run.configure(text=f"Próximo backup global: {sorted(future)[0] if future else sorted(all_schedules)[0]}")
