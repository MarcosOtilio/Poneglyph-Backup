import os
import sys
import pathlib
import customtkinter as ctk
from tkinter import ttk, messagebox
from customtkinter import filedialog
from src.core.orchestrator import Orchestrator
from src.ui.tray_manager import TrayManager
from src.config import ConfigManager
from src.core.update_checker import UpdateChecker
from src.version import APP_VERSION, GITHUB_RELEASES_URL
from datetime import datetime

class DynamicListFrame(ctk.CTkFrame):
    def __init__(self, master, title, items, add_text="+ Adicionar", is_path=False, title_font=None, list_height=70, expand_list=False, **kwargs):
        super().__init__(master, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=8, border_width=1, border_color=("#E5E7EB", "#374151"), **kwargs)
        self.is_path = is_path
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=15, pady=(8, 2))
        if title_font is None: title_font = ctk.CTkFont(size=14, weight="bold")
        ctk.CTkLabel(header, text=title, font=title_font, text_color=("#111827", "#F9FAFB")).pack(side="left")
        ctk.CTkButton(header, text=add_text, width=80, fg_color="transparent", text_color=("#3B82F6", "#60A5FA"), border_width=1, border_color=("#3B82F6", "#60A5FA"), hover_color=("#EFF6FF", "#1E3A8A"), command=self.add_item).pack(side="right")
        
        self.list_frame = ctk.CTkScrollableFrame(self, height=list_height, fg_color="transparent")
        if expand_list:
            self.list_frame.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        else:
            self.list_frame.pack(fill="x", padx=10, pady=(0, 8))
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
        if self.is_path == 'dir':
            path = filedialog.askdirectory(title="Selecione a pasta")
            if path: self._create_row(path.replace("/", "\\"))
        elif self.is_path == 'any':
            d = ctk.CTkToplevel(self)
            d.title("Adicionar...")
            d.geometry("300x150")
            d.attributes("-topmost", True)
            
            def center_window(window, width, height):
                # Centraliza em relação a tela baseada no widget parent
                window.update_idletasks()
                x = window.winfo_screenwidth() // 2 - width // 2
                y = window.winfo_screenheight() // 2 - height // 2
                window.geometry(f"{width}x{height}+{x}+{y}")
            
            center_window(d, 300, 150)
            
            ctk.CTkLabel(d, text="O que deseja incluir no backup?").pack(pady=(20, 15))
            f = ctk.CTkFrame(d, fg_color="transparent")
            f.pack()
            
            def choose_file():
                d.destroy()
                path = filedialog.askopenfilename(title="Selecione um Arquivo")
                if path: self._create_row(path.replace("/", "\\"))
                
            def choose_dir():
                d.destroy()
                path = filedialog.askdirectory(title="Selecione uma Pasta")
                if path: self._create_row(path.replace("/", "\\"))
                
            ctk.CTkButton(f, text="📄 Arquivo", width=100, fg_color="#374151", hover_color="#4B5563", command=choose_file).pack(side="left", padx=10)
            ctk.CTkButton(f, text="📁 Pasta", width=100, fg_color="#374151", hover_color="#4B5563", command=choose_dir).pack(side="left", padx=10)
        elif self.is_path == True:
            path = filedialog.askdirectory(title="Selecione a pasta de Backup")
            if path: self._create_row(path.replace("/", "\\"))
        else:
            self._create_row("00:00")

    def _delete_row(self, row, entry):
        row.destroy()
        self.row_widgets = [rw for rw in self.row_widgets if rw[1] != entry]

    def get_items(self):
        return [entry.get().strip() for row, entry in self.row_widgets if entry.get().strip()]

class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Poneglyph Backup - Enterprise")
        
        width = 1050
        height = 650
        self.update_idletasks()
        x = (self.winfo_screenwidth() // 2) - (width // 2)
        y = (self.winfo_screenheight() // 2) - (height // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")
        
        self.config_mgr = ConfigManager()
        ctk.set_appearance_mode(self.config_mgr.get("theme", "Light"))
        
        self.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self.orchestrator = Orchestrator()
        self.orchestrator.set_callback(self.on_state_change)
        self.tray = TrayManager(self)
        self.tray.setup_tray()
        self.update_checker = UpdateChecker(local_manifest_path=os.path.join(self._get_assets_path(), "changelog.json"))
        self.update_status = self.update_checker.get_local_status()
        self._update_check_running = False
        self.about_window = None
        
        self.active_conn_idx = 0
        self._build_ui()
        
        # Injeção da Logomarca nativa
        icon_path = os.path.join(self._get_assets_path(), "..", "poneglyph-logo.ico")
        if os.path.exists(icon_path):
            try: self.iconbitmap(os.path.normpath(icon_path))
            except: pass
        self.switch_view("backup")
        self.update_logs_grid()
        self.after(800, self._start_update_check)
        
        if self.config_mgr.get("start_minimized", False):
            self.after(100, self.withdraw)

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
        # 1. Sidebar (Menu Lateral Style)
        self.sidebar = ctk.CTkFrame(self, fg_color=("#042042", "#042042"), corner_radius=0, width=220)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        
        logo_bg = ctk.CTkFrame(self.sidebar, fg_color="transparent", corner_radius=0)
        logo_bg.pack(pady=(30, 40), padx=20, fill="x")
        self.logo_label = ctk.CTkLabel(logo_bg, text="", image=self._load_icon("logomarca.png", (220, 150)))
        self.logo_label.pack(pady=10)
        
        self.btn_backup = self._create_nav_button("  DASHBOARD", "backup", "backup.png")
        self.btn_settings = self._create_nav_button("  BANCO DE DADOS", "settings", "connection.png")
        self.btn_file_backup = self._create_nav_button("  ARQUIVOS", "file_backup", "arquivos.png")
        self.btn_activity = self._create_nav_button("  ATIVIDADES", "activity", "activity.png")        
        self.btn_config = self._create_nav_button("  CONFIGURAÇÕES", "config", "config.png")
        
        # Theme Toggle no rodapé do Sidebar
        self.theme_menu = ctk.CTkOptionMenu(self.sidebar, values=["Light", "Dark"], command=self.change_theme, fg_color="#09346E", button_color="#09346E", text_color="white", width=180)
        self.theme_menu.pack(side="bottom", pady=(0, 20))
        self.theme_menu.set(self.config_mgr.get("theme", "Light"))
        
        # GitHub and Version in sidebar
        version_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        version_frame.pack(side="bottom", pady=(0, 20))
        
        btn_github = ctk.CTkButton(version_frame, text=" GitHub", image=self._load_icon("github.png", (16,16)), fg_color="transparent", text_color="#9CA3AF", hover_color="#09346E", font=ctk.CTkFont(size=12), width=100, command=lambda: os.system("start https://github.com/MarcosOtilio/Poneglyph-Backup"))
        btn_github.pack(pady=5)
        
        ctk.CTkLabel(version_frame, text=f"Versao {APP_VERSION} (Enterprise)", font=ctk.CTkFont(size=10), text_color="#6B7280").pack()
        
        # 2. Main Content Area
        self.main_container = ctk.CTkFrame(self, fg_color=("#F2F4F7", "#1E1E1E"), corner_radius=0)
        self.main_container.pack(side="left", fill="both", expand=True)
        
        # Profile Selector Bar & Management (Header agrupado)
        self.profile_bar = ctk.CTkFrame(self.main_container, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=8, border_width=1, border_color=("#E5E7EB", "#374151"))
        self.profile_bar.pack(fill="x", padx=40, pady=(30, 20))
        
        lbl_conexao = ctk.CTkLabel(self.profile_bar, text="Conexão:", font=ctk.CTkFont(size=14, weight="bold"), text_color=("#4B5563", "#9CA3AF"))
        lbl_conexao.pack(side="left", padx=(15, 5), pady=15)
        self.conn_var = ctk.StringVar()
        self.combo_conns = ctk.CTkOptionMenu(self.profile_bar, variable=self.conn_var, command=self._on_connection_selected, width=220, fg_color=("#F9FAFB", "#374151"), text_color=("#111827", "#F9FAFB"), button_color=("#E5E7EB", "#4B5563"), button_hover_color=("#D1D5DB", "#6B7280"))
        self.combo_conns.pack(side="left", padx=5, pady=15)
        
        # Intercepta o clique de abertura para reler config.json do disco (sincronismo CLI)
        orig_clicked = self.combo_conns._clicked
        def dropdown_clicked(event=None):
            self._refresh_conn_dropdown_only()
            orig_clicked(event)
        self.combo_conns._clicked = dropdown_clicked
        
        # Botão de refresh manual ao lado do dropdown
        self.btn_refresh_conn = ctk.CTkButton(self.profile_bar, text="", image=self._load_icon("refresh.png", (16,16)), width=35, height=30, fg_color="transparent", text_color=("#3B82F6", "#60A5FA"), hover_color=("#E5E7EB", "#374151"), border_width=0, command=self._refresh_conn_dropdown)
        self.btn_refresh_conn.pack(side="left", padx=2, pady=15)
        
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
        self.view_activity = ctk.CTkFrame(self.views_container, fg_color="transparent")
        self.view_file_backup = ctk.CTkFrame(self.views_container, fg_color="transparent")
        self.view_config = ctk.CTkFrame(self.views_container, fg_color="transparent")
        
        self.views["backup"] = self.view_backup
        self.views["settings"] = self.view_settings
        self.views["activity"] = self.view_activity
        self.views["file_backup"] = self.view_file_backup
        self.views["config"] = self.view_config
        
        self._build_view_backup()
        self._build_view_settings()
        self._build_view_activity()
        self._build_view_file_backup()
        self._build_view_config()
        
        self._refresh_conn_dropdown()

    def _create_nav_button(self, text, nav_id, icon_file):
        btn = ctk.CTkButton(self.sidebar, text=text, image=self._load_icon(icon_file, (24,24)), compound="left", fg_color="transparent", text_color="#899AA8", font=ctk.CTkFont(size=14, weight="bold"), anchor="w", width=220, height=55, corner_radius=0, hover_color="#09346E", command=lambda: self.switch_view(nav_id))
        btn.pack()
        return btn

    def switch_view(self, view_id):
        for vid, frame in self.views.items(): frame.pack_forget()
        self.views[view_id].pack(fill="both", expand=True)
        buttons = {
            "backup": self.btn_backup,
            "settings": self.btn_settings,
            "file_backup": self.btn_file_backup,
            "activity": self.btn_activity,
            "config": self.btn_config
        }
        for vid, btn in buttons.items():
            if vid == view_id: btn.configure(fg_color="#09346E", text_color="#FFFFFF")
            else: btn.configure(fg_color="transparent", text_color="#899AA8")

    def change_theme(self, new_theme: str):
        ctk.set_appearance_mode(new_theme)
        cfg = self.config_mgr.current_config
        cfg["theme"] = new_theme
        self.config_mgr.save_config(cfg)

    def _build_view_backup(self):
        # Card de Status Global no topo da aba Backup
        status_card = ctk.CTkFrame(self.view_backup, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=8, border_width=1, border_color=("#E5E7EB", "#374151"))
        status_card.pack(side="top", fill="x", pady=(0, 10))
        ctk.CTkLabel(status_card, text="Status Global:", font=ctk.CTkFont(size=14, weight="bold"), text_color=("#6B7280", "#9CA3AF")).pack(side="left", padx=(20, 10), pady=10)
        self.lbl_status = ctk.CTkLabel(status_card, text="STANDBY", font=ctk.CTkFont(size=14, weight="bold"), text_color=("#2ECC71", "#2ECC71"), wraplength=600, justify="left")
        self.lbl_status.pack(side="left", fill="x", expand=True, padx=5, pady=10)

        # KPI Bar (4 Cards)
        self.kpi_bar = ctk.CTkFrame(self.view_backup, fg_color="transparent")
        self.kpi_bar.pack(side="top", fill="x", pady=(10, 15))
        self.kpi_bar.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="kpi")
        
        # 1. Armazenamento Card
        self.card_storage = ctk.CTkFrame(self.kpi_bar, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=10, border_width=1, border_color=("#E5E7EB", "#374151"))
        self.card_storage.grid(row=0, column=0, padx=5, sticky="nsew")
        ctk.CTkLabel(self.card_storage, text="Total Armazenado", font=ctk.CTkFont(size=11, weight="bold"), text_color=("#6B7280", "#9CA3AF")).pack(pady=(10, 2))
        self.lbl_kpi_storage = ctk.CTkLabel(self.card_storage, text="0.00 MB", font=ctk.CTkFont(size=18, weight="bold"), text_color=("#3B82F6", "#60A5FA"))
        self.lbl_kpi_storage.pack(pady=(0, 10))
        
        # 2. Taxa de Sucesso Card
        self.card_success = ctk.CTkFrame(self.kpi_bar, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=10, border_width=1, border_color=("#E5E7EB", "#374151"))
        self.card_success.grid(row=0, column=1, padx=5, sticky="nsew")
        ctk.CTkLabel(self.card_success, text="Taxa de Sucesso", font=ctk.CTkFont(size=11, weight="bold"), text_color=("#6B7280", "#9CA3AF")).pack(pady=(10, 2))
        self.lbl_kpi_success = ctk.CTkLabel(self.card_success, text="100%", font=ctk.CTkFont(size=18, weight="bold"), text_color=("#2ECC71", "#2ECC71"))
        self.lbl_kpi_success.pack(pady=(0, 10))
        
        # 3. Conexões Ativas Card
        self.card_conns = ctk.CTkFrame(self.kpi_bar, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=10, border_width=1, border_color=("#E5E7EB", "#374151"))
        self.card_conns.grid(row=0, column=2, padx=5, sticky="nsew")
        ctk.CTkLabel(self.card_conns, text="Perfis Ativos", font=ctk.CTkFont(size=11, weight="bold"), text_color=("#6B7280", "#9CA3AF")).pack(pady=(10, 2))
        self.lbl_kpi_conns = ctk.CTkLabel(self.card_conns, text="0 Perfis", font=ctk.CTkFont(size=18, weight="bold"), text_color=("#F59E0B", "#FCD34D"))
        self.lbl_kpi_conns.pack(pady=(0, 10))
        
        # 4. Status Integridade Card
        self.card_health = ctk.CTkFrame(self.kpi_bar, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=10, border_width=1, border_color=("#E5E7EB", "#374151"))
        self.card_health.grid(row=0, column=3, padx=5, sticky="nsew")
        ctk.CTkLabel(self.card_health, text="Status do Core", font=ctk.CTkFont(size=11, weight="bold"), text_color=("#6B7280", "#9CA3AF")).pack(pady=(10, 2))
        self.lbl_kpi_health = ctk.CTkLabel(self.card_health, text="PROTEGIDO", font=ctk.CTkFont(size=15, weight="bold"), text_color=("#2ECC71", "#2ECC71"))
        self.lbl_kpi_health.pack(pady=(0, 10))

        # Central Data Flow / Topology Map
        self.flow_center = ctk.CTkFrame(self.view_backup, fg_color="transparent")
        self.flow_center.pack(fill="x", expand=True, pady=(15, 15))
        self.flow_center.grid_columnconfigure((0, 1, 2), weight=1)
        
        # 1. Source Connection Info Card (Left)
        self.card_src = ctk.CTkFrame(self.flow_center, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=12, border_width=1, border_color=("#E5E7EB", "#374151"), height=160)
        self.card_src.pack_propagate(False)
        self.card_src.grid(row=0, column=0, padx=10, sticky="nsew")
        ctk.CTkLabel(self.card_src, text="", image=self._load_icon("source.png", (45, 45))).pack(pady=(15, 2))
        self.lbl_src_title = ctk.CTkLabel(self.card_src, text="Origem Ativa", font=ctk.CTkFont(size=13, weight="bold"), text_color=("#111827", "#F9FAFB"))
        self.lbl_src_title.pack()
        self.lbl_src_details = ctk.CTkLabel(self.card_src, text="Carregando...", font=ctk.CTkFont(size=11), text_color=("#6B7280", "#9CA3AF"))
        self.lbl_src_details.pack(pady=3)
        
        # 2. Connection Pipe (Middle Shield)
        self.pipe_frame = ctk.CTkFrame(self.flow_center, fg_color="transparent")
        self.pipe_frame.grid(row=0, column=1, sticky="nsew")
        self.lbl_shield_icon = ctk.CTkLabel(self.pipe_frame, text="", image=self._load_icon("force.png", (40, 40)))
        self.lbl_shield_icon.pack(expand=True, pady=(15, 2))
        self.lbl_pipe_status = ctk.CTkLabel(self.pipe_frame, text="· · ·  CORE ACTIVE  · · ·", font=ctk.CTkFont(size=12, weight="bold"), text_color=("#3B82F6", "#60A5FA"))
        self.lbl_pipe_status.pack(pady=(0, 10))
        
        # 3. Destination Card (Right)
        self.card_dest = ctk.CTkFrame(self.flow_center, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=12, border_width=1, border_color=("#E5E7EB", "#374151"), height=160)
        self.card_dest.pack_propagate(False)
        self.card_dest.grid(row=0, column=2, padx=10, sticky="nsew")
        ctk.CTkLabel(self.card_dest, text="", image=self._load_icon("dest.png", (45, 45))).pack(pady=(15, 2))
        self.lbl_dest_title = ctk.CTkLabel(self.card_dest, text="Destino Blindado", font=ctk.CTkFont(size=13, weight="bold"), text_color=("#111827", "#F9FAFB"))
        self.lbl_dest_title.pack()
        self.lbl_dest_desc = ctk.CTkLabel(self.card_dest, text="Carregando...", font=ctk.CTkFont(size=11), text_color=("#6B7280", "#9CA3AF"), wraplength=210, justify="center")
        self.lbl_dest_desc.pack(pady=3)

        # Lower Section: Activity & Auditoria
        self.bottom_grid = ctk.CTkFrame(self.view_backup, fg_color="transparent")
        self.bottom_grid.pack(side="bottom", fill="x", pady=(15, 0))
        self.bottom_grid.grid_columnconfigure((0, 1), weight=1, uniform="bottom")
        
        # Col 1: Ultimos Eventos Recentes
        self.card_events = ctk.CTkFrame(self.bottom_grid, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=12, border_width=1, border_color=("#E5E7EB", "#374151"), height=150)
        self.card_events.pack_propagate(False)
        self.card_events.grid(row=0, column=0, padx=5, sticky="nsew")
        ctk.CTkLabel(self.card_events, text="Últimos Eventos de Auditoria", font=ctk.CTkFont(size=12, weight="bold"), text_color=("#111827", "#F9FAFB")).pack(anchor="w", padx=15, pady=(8, 2))
        
        self.frame_events_list = ctk.CTkFrame(self.card_events, fg_color="transparent")
        self.frame_events_list.pack(fill="both", expand=True, padx=15, pady=5)
        self.lbl_no_events = ctk.CTkLabel(self.frame_events_list, text="Sem atividades recentes gravadas.", font=ctk.CTkFont(size=12), text_color=("#6B7280", "#9CA3AF"))
        self.lbl_no_events.pack(pady=15)
        
        # Col 2: Informações de Próxima Execução e Métricas
        self.card_next = ctk.CTkFrame(self.bottom_grid, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=12, border_width=1, border_color=("#E5E7EB", "#374151"), height=150)
        self.card_next.pack_propagate(False)
        self.card_next.grid(row=0, column=1, padx=5, sticky="nsew")
        ctk.CTkLabel(self.card_next, text="Próximas Atividades & Agendamentos", font=ctk.CTkFont(size=12, weight="bold"), text_color=("#111827", "#F9FAFB")).pack(anchor="w", padx=15, pady=(8, 2))
        
        self.lbl_next_run = ctk.CTkLabel(self.card_next, text="Next backup: Not scheduled", font=ctk.CTkFont(size=13, weight="bold"), text_color=("#6B7280", "#9CA3AF"))
        self.lbl_next_run.pack(anchor="w", padx=20, pady=8)
        
        self.lbl_compression_ratio = ctk.CTkLabel(self.card_next, text="Mecanismo de Compressão: Zstandard Ativo", font=ctk.CTkFont(size=11), text_color=("#6B7280", "#9CA3AF"))
        self.lbl_compression_ratio.pack(anchor="w", padx=20, pady=2)

    def _build_view_settings(self):
        action_bar = ctk.CTkFrame(self.view_settings, fg_color="transparent")
        action_bar.pack(side="bottom", fill="x", pady=20)
        
        self.btn_test = ctk.CTkButton(action_bar, text="Testar Conexão", image=self._load_icon("test.png", (20,20)), compound="left", font=ctk.CTkFont(size=14, weight="bold"), fg_color="transparent", text_color=("#F59E0B", "#FCD34D"), border_color=("#F59E0B", "#FCD34D"), border_width=2, hover_color=("#FEF3C7", "#78350F"), command=self.action_test_connection, height=40)
        self.btn_test.pack(side="left", padx=(0, 10))
        
        self.btn_save_conn = ctk.CTkButton(action_bar, text="Salvar Configuração", fg_color=("#3B82F6", "#3B82F6"), hover_color=("#2563EB", "#2563EB"), text_color="white", command=self.save_connections, height=40)
        self.btn_save_conn.pack(side="right", padx=(10, 0))
        
        self.btn_run_main = ctk.CTkButton(action_bar, text="Executar Agora", fg_color="transparent", text_color=("#2ECC71", "#2ECC71"), border_color=("#2ECC71", "#2ECC71"), border_width=2, hover_color=("#E8F8F5", "#1E3D30"), font=ctk.CTkFont(size=14, weight="bold"), height=40, command=self.action_manual_backup)
        self.btn_run_main.pack(side="right", padx=(10, 0))
        
        self.btn_restore = ctk.CTkButton(action_bar, text="Restaurar", fg_color="transparent", text_color=("#F59E0B", "#FCD34D"), border_color=("#F59E0B", "#FCD34D"), border_width=2, hover_color=("#FEF3C7", "#78350F"), font=ctk.CTkFont(size=14, weight="bold"), height=40, command=self.action_restore_backup)
        self.btn_restore.pack(side="right")
        
        card = ctk.CTkScrollableFrame(self.view_settings, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=12, border_width=1, border_color=("#E5E7EB", "#374151"))
        card.pack(side="top", fill="both", expand=True, pady=(0, 10))
        
        main_grid = ctk.CTkFrame(card, fg_color="transparent")
        main_grid.pack(fill="both", expand=True, padx=20, pady=20)
        main_grid.grid_columnconfigure(0, weight=1, uniform="settings_cols")
        main_grid.grid_columnconfigure(1, weight=1, uniform="settings_cols")
        
        col1 = ctk.CTkFrame(main_grid, fg_color="transparent")
        col1.grid(row=0, column=0, sticky="nsew", padx=(0, 15))
        
        col2 = ctk.CTkFrame(main_grid, fg_color="transparent")
        col2.grid(row=0, column=1, sticky="nsew", padx=(15, 0))
        
        # COL1: CREDENCIAIS E DESTINOS
        self.switch_db_backup_enabled = ctk.CTkSwitch(col1, text="Habilitar Backup de Banco de Dados", progress_color="#2ECC71", font=ctk.CTkFont(size=14, weight="bold"))
        self.switch_db_backup_enabled.pack(anchor="w", pady=(0, 15))
        
        self.lbl_credentials_title = ctk.CTkLabel(col1, text="Credenciais de Acesso", font=ctk.CTkFont(size=18, weight="bold"), text_color=("#111827", "#F9FAFB"))
        self.lbl_credentials_title.pack(anchor="w", pady=(0, 10))
        
        grid = ctk.CTkFrame(col1, fg_color="transparent")
        grid.pack(fill="x")
        
        def make_label(r, c, txt): 
            lbl = ctk.CTkLabel(grid, text=txt, text_color=("#4B5563", "#9CA3AF"))
            lbl.grid(row=r, column=c, sticky="e", padx=10, pady=6)
            return lbl
            
        make_label(0, 0, "Motor:")
        self.entry_engine = ctk.CTkOptionMenu(grid, width=220, fg_color=("#F9FAFB", "#374151"), text_color=("#111827", "#F9FAFB"), button_color=("#E5E7EB", "#4B5563"), button_hover_color=("#D1D5DB", "#6B7280"), values=["SQL Server", "MongoDB"], command=self._on_engine_change)
        self.entry_engine.grid(row=0, column=1, sticky="w", pady=6, padx=(0, 10))
        
        make_label(1, 0, "Perfil:")
        self.entry_name = ctk.CTkEntry(grid, width=220, fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_name.grid(row=1, column=1, sticky="w", pady=6, padx=(0, 10))
        
        make_label(2, 0, "Host/IP:")
        self.entry_host = ctk.CTkEntry(grid, width=220, fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_host.grid(row=2, column=1, sticky="w", pady=6, padx=(0, 10))
        
        make_label(3, 0, "Porta:")
        self.entry_port = ctk.CTkEntry(grid, width=100, fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_port.grid(row=3, column=1, sticky="w", pady=6)
        
        make_label(4, 0, "Usuário:")
        self.entry_user = ctk.CTkEntry(grid, width=220, fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_user.grid(row=4, column=1, sticky="w", pady=6, padx=(0, 10))
        
        make_label(5, 0, "Senha:")
        frame_pwd = ctk.CTkFrame(grid, fg_color="transparent")
        frame_pwd.grid(row=5, column=1, sticky="w", pady=6)
        self.entry_pass = ctk.CTkEntry(frame_pwd, width=180, show="*", placeholder_text="*******", fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_pass.pack(side="left")
        self.btn_eye = ctk.CTkButton(frame_pwd, text="", image=self._load_icon("eye.png", (16,16)), width=35, fg_color=("#E5E7EB", "#4B5563"), text_color=("#111827", "#F9FAFB"), hover_color=("#D1D5DB", "#6B7280"), command=self._toggle_pwd)
        self.btn_eye.pack(side="left", padx=(5, 0))
        
        self.lbl_instance = make_label(6, 0, "Instância:")
        self.entry_instance = ctk.CTkEntry(grid, width=220, placeholder_text="Opcional", fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_instance.grid(row=6, column=1, sticky="w", pady=6)
        
        make_label(7, 0, "Bancos:")
        db_frame = ctk.CTkFrame(grid, fg_color="transparent")
        db_frame.grid(row=7, column=1, sticky="w", pady=6, padx=(0, 10))
        self.entry_db = ctk.CTkTextbox(db_frame, width=180, height=60, fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        self.entry_db.insert("1.0", "Opcional")
        self.entry_db.pack(side="left")
        self.btn_fetch_dbs = ctk.CTkButton(db_frame, text="", image=self._load_icon("automation.png", (16,16)), width=35, fg_color=("#E5E7EB", "#4B5563"), text_color=("#111827", "#F9FAFB"), hover_color=("#D1D5DB", "#6B7280"), command=self.action_fetch_databases)
        self.btn_fetch_dbs.pack(side="left", padx=(5, 0))
        
        self.db_dest_list = DynamicListFrame(col1, "Diretorio de Backup", [], add_text="+ Adicionar", is_path='dir', title_font=ctk.CTkFont(size=14, weight="bold"), list_height=30, expand_list=True)
        self.db_dest_list.pack(fill="both", expand=True, pady=(15, 0))

        # COL2: AUTOMAÇÃO, RETENÇÃO E AGENDAMENTOS
        ctk.CTkLabel(col2, text="Retenção de backups (Limpeza)", font=ctk.CTkFont(size=18, weight="bold"), text_color=("#111827", "#F9FAFB")).pack(anchor="w", pady=(0, 5))
        
        self.container_retention = ctk.CTkFrame(col2, fg_color="transparent")
        self.container_retention.pack(fill="x", padx=0, pady=0)
        
        self.retention_mode = ctk.CTkOptionMenu(self.container_retention, values=["Quantidade", "Dias", "GFS"], command=self._on_retention_mode_change, width=200, fg_color=("#F9FAFB", "#374151"), text_color=("#111827", "#F9FAFB"), button_color=("#E5E7EB", "#4B5563"), button_hover_color=("#D1D5DB", "#6B7280"))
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
        
        self.btn_gfs_manual = ctk.CTkButton(
            col2, text="Forçar Expurgo de Backups", image=self._load_icon("force.png", (20,20)), 
            compound="left", font=ctk.CTkFont(size=13, weight="bold"), 
            fg_color="transparent", text_color=("#E67E22", "#F39C12"), 
            border_color=("#E67E22", "#F39C12"), border_width=2, 
            hover_color=("#FEF3C7", "#78350F"), command=self.action_manual_gfs, height=35
        )
        self.btn_gfs_manual.pack(anchor="w", pady=(10, 5))
        
        ctk.CTkLabel(col2, text="Cronograma de backup Automático", font=ctk.CTkFont(size=14, weight="bold"), text_color=("#111827", "#F9FAFB")).pack(anchor="w", pady=(15, 5))
        
        # Presets de intervalo rápido
        preset_frame = ctk.CTkFrame(col2, fg_color=("#F3F4F6", "#374151"), corner_radius=8)
        preset_frame.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(preset_frame, text="Presets:", font=ctk.CTkFont(size=12, weight="bold"), text_color=("#6B7280", "#9CA3AF")).pack(side="left", padx=(10, 5), pady=8)
        
        presets = [
            ("1h", 1), ("2h", 2), ("3h", 3), ("4h", 4), ("6h", 6), ("8h", 8), ("12h", 12)
        ]
        for label, interval in presets:
            ctk.CTkButton(
                preset_frame, text=label, width=42, height=28, corner_radius=6,
                fg_color=("#E5E7EB", "#4B5563"), text_color=("#111827", "#F9FAFB"),
                hover_color=("#3B82F6", "#2563EB"), font=ctk.CTkFont(size=12, weight="bold"),
                command=lambda h=interval: self._apply_schedule_preset(h)
            ).pack(side="left", padx=2, pady=8)
        
        self.sched_list = DynamicListFrame(col2, "Horários (HH:MM)", [], add_text="+ Adicionar", is_path=False, title_font=ctk.CTkFont(size=14, weight="bold"), expand_list=True)
        self.sched_list.pack(fill="both", expand=True)
        
        ctk.CTkFrame(col2, height=1, fg_color=("#E5E7EB", "#374151")).pack(fill="x", pady=15)
        
        sec_frame = ctk.CTkFrame(col2, fg_color="transparent")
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
        
    def _on_engine_change(self, choice):
        current_port = self.entry_port.get().strip()
        if choice == "MongoDB":
            if not current_port or current_port == "1433":
                self.entry_port.delete(0, 'end')
                self.entry_port.insert(0, "27017")
            self.entry_instance.grid_remove()
            self.lbl_instance.grid_remove()
        else:
            if not current_port or current_port == "27017":
                self.entry_port.delete(0, 'end')
                self.entry_port.insert(0, "1433")
            self.lbl_instance.grid()
            self.entry_instance.grid()

    def _toggle_pwd(self):
        if self.entry_pass.cget("show") == "*":
            self.entry_pass.configure(show=""); self.btn_eye.configure(image=self._load_icon("eye_off.png", (16,16))) 
        else:
            self.entry_pass.configure(show="*"); self.btn_eye.configure(image=self._load_icon("eye.png", (16,16))) 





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

    def _build_view_config(self):
        card = ctk.CTkFrame(self.view_config, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=12, border_width=1, border_color=("#E5E7EB", "#374151"))
        card.pack(side="top", fill="both", expand=True, pady=(0, 10))
        
        main_grid = ctk.CTkFrame(card, fg_color="transparent")
        main_grid.pack(fill="both", expand=True, padx=40, pady=40)
        main_grid.grid_columnconfigure(0, weight=1)
        
        col1 = ctk.CTkFrame(main_grid, fg_color="transparent")
        col1.grid(row=0, column=0, sticky="nsew")
        
        # Col1 Settings
        ctk.CTkLabel(col1, text="Configurações Globais", font=ctk.CTkFont(size=20, weight="bold"), text_color=("#111827", "#F9FAFB")).pack(anchor="w", pady=(0, 20))
        
        frame_startup = ctk.CTkFrame(col1, fg_color="transparent")
        frame_startup.pack(fill="x", pady=10)
        
        self.switch_startup_windows = ctk.CTkSwitch(frame_startup, text="Iniciar automaticamente com o Windows (Inicialização Oculta)", progress_color="#3B82F6", font=ctk.CTkFont(size=14), command=self.on_setting_changed)
        self.switch_startup_windows.pack(anchor="w", pady=5)
        if self.config_mgr.get("start_with_windows", True): self.switch_startup_windows.select()
        
        self.switch_startup_minimized = ctk.CTkSwitch(frame_startup, text="Iniciar Minimizado na Bandeja (System Tray)", progress_color="#3B82F6", font=ctk.CTkFont(size=14), command=self.on_setting_changed)
        self.switch_startup_minimized.pack(anchor="w", pady=5)
        if self.config_mgr.get("start_minimized", False): self.switch_startup_minimized.select()
        
        self.switch_autosave = ctk.CTkSwitch(frame_startup, text="Salvar alterações automaticamente ao alterar", progress_color="#3B82F6", font=ctk.CTkFont(size=14), command=self.on_setting_changed)
        self.switch_autosave.pack(anchor="w", pady=5)
        if self.config_mgr.get("autosave_settings", True): self.switch_autosave.select()

        frame_about = ctk.CTkFrame(col1, fg_color="transparent")
        frame_about.pack(fill="x", pady=(30, 0))
        ctk.CTkLabel(frame_about, text="Sobre e atualizacoes", font=ctk.CTkFont(size=16, weight="bold"), text_color=("#111827", "#F9FAFB")).pack(anchor="w", pady=(0, 8))
        ctk.CTkButton(
            frame_about,
            text="Sobre",
            width=130,
            height=36,
            fg_color="#09346E",
            hover_color="#0B4A96",
            command=self.open_about_dialog,
        ).pack(anchor="w")

    def on_setting_changed(self):
        cfg = self.config_mgr.current_config
        is_autosave = bool(self.switch_autosave.get())
        cfg["autosave_settings"] = is_autosave
        
        if is_autosave:
            cfg["start_with_windows"] = bool(self.switch_startup_windows.get())
            cfg["start_minimized"] = bool(self.switch_startup_minimized.get())
            self.config_mgr.save_config(cfg)
            
            # Atualiza diretrizes de Startup no Windows
            try:
                from src.core.startup import StartupManager
                StartupManager().install_startup_shortcut()
            except Exception as e:
                import logging
                logging.error(f"Erro ao atualizar atalho de inicialização: {e}")
        else:
            # Apenas salva a própria preferência do autosave desativado
            self.config_mgr.save_config(cfg)

    def _start_update_check(self, manual=False):
        if self._update_check_running:
            return
        self._update_check_running = True
        if manual and hasattr(self, "about_status_label"):
            self.about_status_label.configure(text="Verificando atualizacoes...", text_color="#3B82F6")
            self.about_check_btn.configure(state="disabled")

        def task():
            status = self.update_checker.check_for_updates(APP_VERSION)

            def finish():
                self._update_check_running = False
                self.update_status = status
                self._apply_update_status_to_about()

            self.after(0, finish)

        import threading
        threading.Thread(target=task, daemon=True, name="UpdateChecker").start()

    def open_about_dialog(self):
        if self.about_window is not None and self.about_window.winfo_exists():
            self.about_window.focus()
            self.about_window.lift()
            return

        win = ctk.CTkToplevel(self)
        self.about_window = win
        win.title("Sobre o Poneglyph Backup")
        win.geometry("620x520")
        win.transient(self)
        win.attributes("-topmost", True)
        win.after(300, lambda: win.attributes("-topmost", False))

        win.update_idletasks()
        x = self.winfo_x() + (self.winfo_width() // 2) - 310
        y = self.winfo_y() + (self.winfo_height() // 2) - 260
        win.geometry(f"620x520+{max(x, 0)}+{max(y, 0)}")

        container = ctk.CTkFrame(win, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=8)
        container.pack(fill="both", expand=True, padx=18, pady=18)

        header = ctk.CTkFrame(container, fg_color="transparent")
        header.pack(fill="x", padx=18, pady=(18, 8))
        ctk.CTkLabel(header, text="Poneglyph Backup", font=ctk.CTkFont(size=22, weight="bold"), text_color=("#111827", "#F9FAFB")).pack(anchor="w")
        ctk.CTkLabel(header, text=f"Versao instalada: {APP_VERSION}", font=ctk.CTkFont(size=13), text_color=("#6B7280", "#9CA3AF")).pack(anchor="w", pady=(4, 0))

        self.about_status_label = ctk.CTkLabel(container, text="", font=ctk.CTkFont(size=13, weight="bold"), anchor="w", justify="left", wraplength=540)
        self.about_status_label.pack(fill="x", padx=18, pady=(6, 10))

        actions = ctk.CTkFrame(container, fg_color="transparent")
        actions.pack(fill="x", padx=18, pady=(0, 12))
        self.about_check_btn = ctk.CTkButton(actions, text="Verificar atualizacao", width=170, command=lambda: self._start_update_check(manual=True))
        self.about_check_btn.pack(side="left")
        self.about_update_btn = ctk.CTkButton(actions, text="Atualizar", width=120, fg_color="#2ECC71", hover_color="#239B56", command=self._open_release_url)
        self.about_update_btn.pack(side="left", padx=(10, 0))

        ctk.CTkLabel(container, text="Changelog", font=ctk.CTkFont(size=15, weight="bold"), text_color=("#111827", "#F9FAFB")).pack(anchor="w", padx=18, pady=(4, 6))
        self.about_changelog_box = ctk.CTkTextbox(container, height=270, wrap="word", fg_color=("#F9FAFB", "#1F2937"), text_color=("#111827", "#F9FAFB"))
        self.about_changelog_box.pack(fill="both", expand=True, padx=18, pady=(0, 18))

        self._apply_update_status_to_about()

    def _apply_update_status_to_about(self):
        if self.about_window is None or not self.about_window.winfo_exists():
            return

        status = self.update_status
        color = "#2ECC71"
        if status.status == "update_available":
            color = "#F59E0B"
        elif status.status in ["check_failed", "offline", "manifest_invalid"]:
            color = "#E74C3C"

        source_label = {
            "remote": "GitHub",
            "cache": "cache local",
            "local": "changelog interno",
        }.get(status.source, status.source)

        self.about_status_label.configure(
            text=f"{status.message} Fonte: {source_label}.",
            text_color=color,
        )
        self.about_check_btn.configure(state="normal")
        self.about_update_btn.configure(state="normal" if status.update_available else "disabled")

        self.about_changelog_box.configure(state="normal")
        self.about_changelog_box.delete("1.0", "end")
        self.about_changelog_box.insert("1.0", self._format_changelog(status.manifest))
        self.about_changelog_box.configure(state="disabled")

    def _format_changelog(self, manifest):
        entries = manifest.get("changelog", [])
        if not entries:
            return "Nenhum changelog disponivel para esta versao."

        blocks = []
        for entry in entries[:8]:
            version = entry.get("version", "N/A")
            date = entry.get("date", "")
            title = entry.get("title", "")
            header = f"v{version}"
            if date:
                header += f" - {date}"
            if title:
                header += f"\n{title}"
            items = entry.get("items", [])
            body = "\n".join([f"  - {item}" for item in items]) if items else "  - Sem detalhes publicados."
            blocks.append(f"{header}\n{body}")
        return "\n\n".join(blocks)

    def _open_release_url(self):
        url = getattr(self.update_status, "release_url", "") or GITHUB_RELEASES_URL
        import webbrowser
        webbrowser.open(url)

    def _build_view_file_backup(self):
        """Constrói a interface para a nova aba de Backup e Restauração de Arquivos."""
        # Top-level action bar
        action_bar = ctk.CTkFrame(self.view_file_backup, fg_color="transparent")
        action_bar.pack(side="bottom", fill="x", pady=20)
        
        self.btn_save_file_settings = ctk.CTkButton(
            action_bar, text="Salvar Configurações", fg_color=("#3B82F6", "#3B82F6"),
            hover_color=("#2563EB", "#2563EB"), text_color="white",
            command=self.save_file_backup_settings, height=40, font=ctk.CTkFont(size=14, weight="bold")
        )
        self.btn_save_file_settings.pack(side="right", padx=(10, 0))
        
        self.btn_run_file_backup_inc = ctk.CTkButton(
            action_bar, text="Backup Incremental", fg_color=("#3B82F6", "#3B82F6"),
            hover_color=("#2563EB", "#2563EB"), text_color="white",
            command=lambda: self.action_run_file_backup("incremental"), height=40, font=ctk.CTkFont(size=14, weight="bold")
        )
        self.btn_run_file_backup_inc.pack(side="right", padx=(10, 0))
        
        self.btn_run_file_backup_full = ctk.CTkButton(
            action_bar, text="Backup Full", fg_color=("#10B981", "#10B981"),
            hover_color=("#059669", "#059669"), text_color="white",
            command=lambda: self.action_run_file_backup("full"), height=40, font=ctk.CTkFont(size=14, weight="bold")
        )
        self.btn_run_file_backup_full.pack(side="right", padx=(10, 0))
        
        self.btn_restore_files = ctk.CTkButton(
            action_bar, text="Restaurar Arquivos", fg_color="transparent",
            text_color=("#F59E0B", "#FCD34D"), border_color=("#F59E0B", "#FCD34D"),
            border_width=2, hover_color=("#FEF3C7", "#78350F"),
            command=self.action_restore_files_point, height=40, font=ctk.CTkFont(size=14, weight="bold")
        )
        self.btn_restore_files.pack(side="right")

        # Scrollable container card
        card = ctk.CTkScrollableFrame(self.view_file_backup, fg_color=("#FFFFFF", "#2B2B2B"), corner_radius=12, border_width=1, border_color=("#E5E7EB", "#374151"))
        card.pack(side="top", fill="both", expand=True, pady=(0, 10))
        
        main_grid = ctk.CTkFrame(card, fg_color="transparent")
        main_grid.pack(fill="x", expand=True, padx=20, pady=20)
        
        # 1. Habilitar Backup Switch
        self.switch_file_backup_enabled = ctk.CTkSwitch(main_grid, text="Habilitar Backup de Arquivos", progress_color="#2ECC71", font=ctk.CTkFont(size=14, weight="bold"))
        self.switch_file_backup_enabled.pack(anchor="w", pady=(0, 15))
        
        # 2. Diretórios de Origem
        self.file_sources_list = DynamicListFrame(
            main_grid, "Diretorio de Pastas ou Arquivos", [], add_text="+ Adicionar", is_path='any',
            title_font=ctk.CTkFont(size=14, weight="bold"), list_height=30
        )
        self.file_sources_list.pack(fill="x", pady=(0, 15))
        
        # 3. Destinos de Backup
        self.file_dest_list = DynamicListFrame(
            main_grid, "Salvar backups em:", [], add_text="+ Adicionar", is_path='dir',
            title_font=ctk.CTkFont(size=14, weight="bold"), list_height=20
        )
        self.file_dest_list.pack(fill="x", pady=(0, 15))
        
        # 4. Regra de Retenção Física Card
        ret_card = ctk.CTkFrame(main_grid, fg_color=("#F9FAFB", "#374151"), corner_radius=8, border_width=1, border_color=("#E5E7EB", "#4B5563"))
        ret_card.pack(fill="x", pady=(0, 20))
        
        ret_grid = ctk.CTkFrame(ret_card, fg_color="transparent")
        ret_grid.pack(fill="both", expand=True, padx=15, pady=15)
        
        ctk.CTkLabel(ret_grid, text="Regra de Retenção Física (ZSTD)", font=ctk.CTkFont(size=14, weight="bold"), text_color=("#111827", "#F9FAFB")).pack(anchor="w", pady=(0, 10))
        
        self.frame_file_full_qty = ctk.CTkFrame(ret_grid, fg_color="transparent")
        self.frame_file_full_qty.pack(fill="x", pady=5)
        
        ctk.CTkLabel(self.frame_file_full_qty, text="Manter os últimos", text_color=("#4B5563", "#9CA3AF")).pack(side="left")
        self.entry_file_full_qty = ctk.CTkEntry(self.frame_file_full_qty, width=60, justify="center")
        self.entry_file_full_qty.insert(0, "5")
        self.entry_file_full_qty.pack(side="left", padx=5)
        ctk.CTkLabel(self.frame_file_full_qty, text="backups FULL (e todos os incrementais vinculados a cada um).", text_color=("#4B5563", "#9CA3AF")).pack(side="left")
        
        # 5. Agendamentos Incrementais Card
        inc_card = ctk.CTkFrame(main_grid, fg_color=("#F9FAFB", "#374151"), corner_radius=8, border_width=1, border_color=("#E5E7EB", "#4B5563"))
        inc_card.pack(fill="x", pady=(0, 20))
        
        inc_inner = ctk.CTkFrame(inc_card, fg_color="transparent")
        inc_inner.pack(fill="both", expand=True, padx=15, pady=15)
        
        # Hourly presets bar for Incremental
        preset_bar = ctk.CTkFrame(inc_inner, fg_color="transparent")
        preset_bar.pack(fill="x", pady=(0, 8))
        
        ctk.CTkLabel(preset_bar, text="Presets:", font=ctk.CTkFont(size=12, weight="bold"), text_color=("#4B5563", "#9CA3AF")).pack(side="left", padx=(0, 5))
        for prs in [1, 2, 3, 4, 6, 8, 12]:
            btn = ctk.CTkButton(
                preset_bar, text=f"{prs}h", width=35, height=24, fg_color=("#3B82F6", "#3B82F6"),
                hover_color=("#2563EB", "#2563EB"), text_color="white", font=ctk.CTkFont(size=11),
                command=lambda p=prs: self._apply_file_inc_schedule_preset(p)
            )
            btn.pack(side="left", padx=2)
            
        self.file_inc_sched_list = DynamicListFrame(
            inc_inner, "Horários Backup Incremental", [], add_text="+ Adcionar", is_path=False,
            title_font=ctk.CTkFont(size=14, weight="bold")
        )
        self.file_inc_sched_list.pack(fill="x", pady=(0, 5))
        
        # 6. Dias Backup Full Card
        self.file_full_days_frame = ctk.CTkFrame(main_grid, fg_color=("#F9FAFB", "#374151"), corner_radius=8, border_width=1, border_color=("#E5E7EB", "#4B5563"))
        self.file_full_days_frame.pack(fill="x", pady=(0, 20))
        
        ctk.CTkLabel(self.file_full_days_frame, text="Dias Backup Full (Semanal)", font=ctk.CTkFont(size=14, weight="bold"), text_color=("#111827", "#F9FAFB")).pack(anchor="w", padx=15, pady=(10, 5))
        
        days_grid = ctk.CTkFrame(self.file_full_days_frame, fg_color="transparent")
        days_grid.pack(fill="x", padx=10, pady=(0, 10))
        
        self.full_days_vars = {} # { "Monday": (BooleanVar, CTkEntry) }
        
        weekdays = [
            ("Monday", "Segunda"),
            ("Tuesday", "Terça"),
            ("Wednesday", "Quarta"),
            ("Thursday", "Quinta"),
            ("Friday", "Sexta"),
            ("Saturday", "Sábado"),
            ("Sunday", "Domingo")
        ]
        
        for idx, (day_en, day_pt) in enumerate(weekdays):
            r = idx // 2
            c = idx % 2
            
            day_f = ctk.CTkFrame(days_grid, fg_color="transparent")
            day_f.grid(row=r, column=c, sticky="nsew", padx=5, pady=4)
            
            var = ctk.BooleanVar(value=False)
            chk = ctk.CTkCheckBox(day_f, text=day_pt, variable=var, font=ctk.CTkFont(size=12), width=100)
            chk.pack(side="left", padx=(0, 5))
            
            ent = ctk.CTkEntry(day_f, width=55, justify="center", placeholder_text="00:00", font=ctk.CTkFont(size=11))
            ent.insert(0, "22:00")
            ent.pack(side="right")
            ent.bind('<KeyRelease>', lambda e, w=ent: self._time_mask(e, w))
            
            self.full_days_vars[day_en] = (var, ent)
            
        days_grid.grid_columnconfigure(0, weight=1)
        days_grid.grid_columnconfigure(1, weight=1)
        
        # 7. Motor e Nível de Compressão Card
        motor_card = ctk.CTkFrame(main_grid, fg_color=("#F9FAFB", "#374151"), corner_radius=8, border_width=1, border_color=("#E5E7EB", "#4B5563"))
        motor_card.pack(fill="x", pady=(0, 15))
        
        motor_grid = ctk.CTkFrame(motor_card, fg_color="transparent")
        motor_grid.pack(fill="both", expand=True, padx=15, pady=15)
        
        ctk.CTkLabel(motor_grid, text="Nível de Compressão ZSTD:", font=ctk.CTkFont(size=14, weight="bold"), text_color=("#111827", "#F9FAFB")).pack(side="left", padx=(0, 15))
        self.entry_file_zstd_level = ctk.CTkOptionMenu(
            motor_grid, width=100, fg_color=("#F9FAFB", "#374151"), text_color=("#111827", "#F9FAFB"),
            button_color=("#E5E7EB", "#4B5563"), button_hover_color=("#D1D5DB", "#6B7280"),
            values=["15", "16", "17", "18", "19"]
        )
        self.entry_file_zstd_level.pack(side="left")
        self.entry_file_zstd_level.set("15")

    def show_gfs_info(self):
        msg = (
            "Esquema de Retenção GFS (Grandfather-Father-Son):\n\n"
            "• Diários (Son): Guarda os últimos X backups diários.\n"
            "• Semanais (Father): Mantém o primeiro backup de cada semana por X semanas.\n"
            "• Mensais (Grandfather): Preserva o primeiro backup de cada mês por X meses.\n\n"
            "Este método maximiza o histórico de restauração a longo prazo, otimizando drasticamente a ocupação do disco."
        )
        messagebox.showinfo("Esquema GFS", msg)

    def show_dbcc_info(self):
        msg = (
            "DBCC CHECKDB (Validação de Integridade):\n\n"
            "Quando ativado, o sistema executa testes de consistência física e lógica em todas as tabelas da base de dados antes do backup iniciar.\n\n"
            "Se o banco apresentar corrupção, o backup é abortado imediatamente e você recebe um alerta crítico, evitando herdar corrupção física nos backups históricos."
        )
        messagebox.showinfo("Validação DBCC", msg)

    def _on_retention_mode_change(self, mode):
        self.frame_qty.pack_forget()
        self.frame_age.pack_forget()
        self.frame_gfs.pack_forget()
        
        if mode == "Quantidade":
            self.frame_qty.pack(fill="x", pady=5)
        elif mode == "Dias":
            self.frame_age.pack(fill="x", pady=5)
        elif mode == "GFS":
            self.frame_gfs.pack(fill="x", pady=5)



    def _apply_file_inc_schedule_preset(self, interval_hours):
        times = []
        for h in range(0, 24, interval_hours):
            times.append(f"{h:02d}:00")
        self.file_inc_sched_list.set_items(times)

    def _apply_schedule_preset(self, interval_hours):
        times = []
        for h in range(0, 24, interval_hours):
            times.append(f"{h:02d}:00")
        self.sched_list.set_items(times)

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

    def save_file_backup_settings(self):
        conn = self._get_active_conn()
        if not conn:
            messagebox.showwarning("Nenhum Perfil Selecionado", "Por favor, selecione ou crie um perfil de conexão antes de salvar as configurações de arquivos.")
            return False
            
        sources = self.file_sources_list.get_items()
        if not sources:
            messagebox.showwarning("Campos Incompletos", "Por favor, adicione pelo menos uma Origem (Arquivo ou Pasta).")
            return False
            
        dests = self.file_dest_list.get_items()
        if not dests:
            messagebox.showwarning("Campos Incompletos", "Por favor, adicione pelo menos um Destino para o backup de arquivos.")
            return False
            
        # Lê e valida o cronograma de backup Full do grid semanal
        full_schedules = {}
        import re
        for day_en, (var, ent) in self.full_days_vars.items():
            if var.get():
                time_str = ent.get().strip()
                if not re.match(r"^\d{2}:\d{2}$", time_str):
                    messagebox.showerror("Erro de Horário", f"Formato de horário inválido para {day_en}: '{time_str}'. Use HH:MM (ex: 22:00).")
                    return False
                full_schedules[day_en] = time_str
                
        # Verifica colisões de horários entre Incremental e Full
        inc_times = self.file_inc_sched_list.get_items()
        for day_en, full_time in full_schedules.items():
            if full_time in inc_times:
                messagebox.showwarning(
                    "Colisão de Horários Detectada",
                    f"Atenção: O horário de backup Full na {day_en} ({full_time}) coincide com a sua lista de backups Incrementais.\n\n"
                    "Por segurança, o backup FULL terá prioridade automática e o Incremental correspondente será ignorado."
                )
                
        cfg = self.config_mgr.current_config
        conn_dict = cfg["connections"][self.active_conn_idx]
        
        conn_dict["file_backup"] = {
            "enabled": bool(self.switch_file_backup_enabled.get()),
            "sources": sources,
            "destinations": dests,
            "compression_level": int(self.entry_file_zstd_level.get()),
            "incremental_schedules": self.file_inc_sched_list.get_items(),
            "full_schedules": full_schedules,
            "retention_type": "QUANTITY",
            "retention_quantity": 10,
            "retention_age_days": 15,
            "gfs_daily": 7,
            "gfs_weekly": 4,
            "gfs_monthly": 12,
            "retention_full_qty": int(self.entry_file_full_qty.get() or 5)
        }
        self.config_mgr.save_config(cfg)
        messagebox.showinfo("Sucesso", "Configurações de Backup de Arquivos salvas no Perfil ativo!")
        return True

    def action_run_file_backup(self, backup_type="incremental"):
        if not self.save_file_backup_settings():
            return
            
        conn = self._get_active_conn()
        settings = conn["file_backup"]
        sources = settings["sources"]
        zstd_level = settings["compression_level"]
        profile_name = conn.get("name", "arquivos")
        
        dests = settings.get("destinations", [])
        if not dests:
            messagebox.showerror("Destino Requerido", "Por favor, cadastre pelo menos 1 Destino de backup nas Configurações de Arquivos.")
            return
            
        self.switch_view("backup")
        self.orchestrator.execute_file_backup(
            sources=sources,
            destinations=dests,
            backup_type=backup_type,
            profile_name=profile_name,
            compression_level=zstd_level,
            retention_config=settings,
            is_manual=True
        )

    def action_restore_files_point(self):
        packages_dir = filedialog.askdirectory(title="Selecione o diretório onde os pacotes .pgb-files estão armazenados")
        if not packages_dir:
            return
            
        packages_dir = packages_dir.replace("/", "\\")
        
        from src.drivers.file_backup import FileBackupEngine
        engine = FileBackupEngine()
        
        try:
            chains = engine.discover_restore_points(packages_dir)
        except Exception as e:
            messagebox.showerror("Erro de Leitura", f"Não foi possível ler a pasta selecionada: {e}")
            return
            
        if not chains:
            messagebox.showinfo("Discovery", "Nenhum backup autodescritivo (.pgb-files) foi localizado no diretório selecionado.")
            return
            
        options_map = {}
        dropdown_options = []
        
        for chain_id, pkgs in chains.items():
            for pkg in pkgs:
                date_obj = datetime.fromtimestamp(pkg["timestamp"])
                date_str = date_obj.strftime("%Y-%m-%d %H:%M:%S")
                opt_label = f"{date_str} - {pkg['backup_type'].upper()} (Cadeia: {chain_id[:8]}...)"
                dropdown_options.append(opt_label)
                options_map[opt_label] = pkg["package_path"]
                
        popup = ctk.CTkToplevel(self)
        popup.title("Disaster Recovery - Restaurar Arquivos")
        popup.geometry("520x400")
        popup.transient(self)
        popup.grab_set()
        
        popup.update_idletasks()
        x = (popup.winfo_screenwidth() // 2) - (520 // 2)
        y = (popup.winfo_screenheight() // 2) - (400 // 2)
        popup.geometry(f"+{x}+{y}")
        
        ctk.CTkLabel(popup, text="Restauração Stateless de Arquivos", font=ctk.CTkFont(size=16, weight="bold")).pack(pady=(20, 10))
        
        ctk.CTkLabel(popup, text="Ponto de Restauração:", text_color=("#4B5563", "#9CA3AF")).pack(anchor="w", padx=40, pady=(10, 2))
        restore_point_var = ctk.StringVar()
        combo_points = ctk.CTkOptionMenu(
            popup, variable=restore_point_var, values=dropdown_options, width=440,
            fg_color=("#F9FAFB", "#374151"), text_color=("#111827", "#F9FAFB"),
            button_color=("#E5E7EB", "#4B5563"), button_hover_color=("#D1D5DB", "#6B7280")
        )
        combo_points.pack(pady=5)
        if dropdown_options:
            restore_point_var.set(dropdown_options[-1])
            
        ctk.CTkLabel(popup, text="Restaurar para a Pasta Destino:", text_color=("#4B5563", "#9CA3AF")).pack(anchor="w", padx=40, pady=(10, 2))
        frame_dst = ctk.CTkFrame(popup, fg_color="transparent")
        frame_dst.pack(pady=5)
        
        entry_dest_dir = ctk.CTkEntry(frame_dst, width=380, fg_color=("#F9FAFB", "#374151"), border_width=1, border_color=("#D1D5DB", "#4B5563"))
        entry_dest_dir.pack(side="left")
        cfg_src = self.config_mgr.current_config.get("file_backup", {}).get("source_dir", "")
        entry_dest_dir.insert(0, cfg_src)
        
        def browse_dest():
            path = filedialog.askdirectory(title="Selecione a Pasta de Destino da Restauração")
            if path:
                entry_dest_dir.delete(0, 'end')
                entry_dest_dir.insert(0, path.replace("/", "\\"))
                
        btn_browse_dst = ctk.CTkButton(
            frame_dst, text="", image=self._load_icon("search.png", (16,16)), width=35,
            fg_color=("#E5E7EB", "#4B5563"), hover_color=("#D1D5DB", "#6B7280"),
            command=browse_dest
        )
        btn_browse_dst.pack(side="left", padx=(5, 0))
        
        lbl_warn = ctk.CTkLabel(
            popup, text="⚠️ Atenção: A restauração irá extrair recursivamente a cadeia\ncompleta sobrescrevendo arquivos na pasta selecionada.",
            font=ctk.CTkFont(size=12, weight="bold"), text_color="#E67E22", justify="center"
        )
        lbl_warn.pack(pady=15)
        
        def confirm_restore():
            selected_lbl = restore_point_var.get()
            selected_pkg = options_map.get(selected_lbl)
            target_dst = entry_dest_dir.get().strip()
            
            if not selected_pkg or not target_dst:
                messagebox.showwarning("Campos Requeridos", "Selecione o ponto de restauração e a pasta destino.")
                return
                
            popup.destroy()
            self.switch_view("backup")
            self.orchestrator.execute_file_restore(
                target_package_path=selected_pkg,
                packages_dir=packages_dir,
                destination_dir=target_dst
            )
            
        ctk.CTkButton(
            popup, text="Confirmar e Iniciar Restauração", command=confirm_restore,
            height=40, font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=("#E67E22", "#E67E22"), hover_color=("#D35400", "#D35400"), text_color="white"
        ).pack(pady=(10, 15), padx=40, fill="x")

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

    def _refresh_conn_dropdown_only(self):
        """Recarrega a lista de conexões do arquivo config.json sem sobrescrever os inputs em edição na UI."""
        self.config_mgr.current_config = self.config_mgr.load_config()
        conns = self._get_connections_list()
        names = [c.get("name", f"Conexao_{i}") for i, c in enumerate(conns)]
        if not names: names = ["Nenhuma Configurada"]
        self.combo_conns.configure(values=names)
        if conns:
            if self.active_conn_idx >= len(conns):
                self.active_conn_idx = 0
                self.conn_var.set(names[self.active_conn_idx])
                self._load_ui_from_active_conn()
            else:
                self.conn_var.set(names[self.active_conn_idx])
        else: self.conn_var.set(names[0])

    def _refresh_conn_dropdown(self):
        """Recarrega a lista de conexões e atualiza completamente a UI do perfil ativo."""
        self.config_mgr.current_config = self.config_mgr.load_config()
        conns = self._get_connections_list()
        names = [c.get("name", f"Conexao_{i}") for i, c in enumerate(conns)]
        if not names: names = ["Nenhuma Configurada"]
        self.combo_conns.configure(values=names)
        if conns:
            if self.active_conn_idx >= len(conns):
                self.active_conn_idx = 0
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
            "engine": "SQL Server", "host": "localhost", "port": 1433, "instance": "", "username": "sa", "password": "",
            "database": "DB", "destinations": [], "schedules": [],
            "retention_type": "Quantidade", "retention_quantity": 10, "retention_age_days": 15,
            "gfs_daily": 7, "gfs_weekly": 4, "gfs_monthly": 12, "timeout": 3600, "require_dbcc": True,
            "file_backup": {
                "enabled": False,
                "sources": [],
                "destinations": [],
                "compression_level": 15,
                "incremental_schedules": [],
                "full_schedules": {},
                "retention_type": "QUANTITY",
                "retention_quantity": 10,
                "retention_age_days": 15,
                "gfs_daily": 7,
                "gfs_weekly": 4,
                "gfs_monthly": 12,
                "retention_full_qty": 5
            }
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
                
                # Re-criptografa senhas portáveis com a chave Fernet desta máquina
                for c in conns_to_import:
                    if c.get("_plaintext_password"):
                        c["password"] = self.config_mgr.security.encrypt_data(c["_plaintext_password"])
                        del c["_plaintext_password"]
                    
                cfg = self.config_mgr.current_config
                cfg["connections"].extend(conns_to_import)
                self.config_mgr.save_config(cfg)
                self.active_conn_idx = len(cfg["connections"]) - 1
                self._refresh_conn_dropdown()
                messagebox.showinfo("Importação", f"{len(conns_to_import)} perfil(is) importado(s) com sucesso!\n\nAs senhas foram re-criptografadas com a chave desta máquina.")
            except Exception as e:
                messagebox.showerror("Erro", f"Falha na importação:\n{str(e)}")

    def action_export_conn(self):
        conn = self._get_active_conn()
        if not conn: return
        file_path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("Arquivos JSON", "*.json")], title="Exportar Configuração de Perfil", initialfile=f"{conn.get('name', 'perfil')}.json")
        if file_path:
            import json, copy
            try:
                export_data = copy.deepcopy(conn)
                # Descriptografa a senha para tornar o JSON portável entre máquinas
                if export_data.get("password"):
                    try:
                        plain_pwd = self.config_mgr.security.decrypt_data(export_data["password"])
                        export_data["_plaintext_password"] = plain_pwd
                        del export_data["password"]
                    except Exception:
                        # Se não conseguir descriptografar, remove o campo para evitar lixo
                        export_data.pop("password", None)
                
                with open(file_path, 'w', encoding='utf-8') as f:
                    json.dump(export_data, f, indent=4)
                messagebox.showinfo("Exportação", f"Perfil '{conn.get('name')}' exportado com sucesso!\n\nA senha foi incluída em texto plano no JSON para portabilidade. Apague o arquivo após a importação no cliente.")
            except Exception as e:
                messagebox.showerror("Erro", f"Falha na exportação:\n{str(e)}")

    def _load_ui_from_active_conn(self):
        conn = self._get_active_conn()
        if not conn: return
        
        if conn.get("db_backup_enabled", True): self.switch_db_backup_enabled.select()
        else: self.switch_db_backup_enabled.deselect()
        
        self.db_dest_list.set_items(conn.get("destinations", []))
        
        self.entry_name.delete(0, 'end'); self.entry_name.insert(0, conn.get("name", ""))
        self.entry_engine.set(conn.get("engine", "SQL Server"))
        self._on_engine_change(self.entry_engine.get())
        self.entry_host.delete(0, 'end'); self.entry_host.insert(0, conn.get("host", ""))
        self.entry_port.delete(0, 'end'); self.entry_port.insert(0, str(conn.get("port", "1433")))
        self.entry_instance.delete(0, 'end'); self.entry_instance.insert(0, conn.get("instance", ""))
        self.entry_db.delete("1.0", "end"); self.entry_db.insert("1.0", conn.get("database", "").replace(",", "\n"))
        self.entry_user.delete(0, 'end'); self.entry_user.insert(0, conn.get("username", ""))
        self.entry_pass.delete(0, 'end')
        # Carrega as configurações de backup de arquivos físicos
        file_cfg = conn.get("file_backup", {})
        if file_cfg.get("enabled", True): self.switch_file_backup_enabled.select()
        else: self.switch_file_backup_enabled.deselect()
        
        self.file_sources_list.set_items(file_cfg.get("sources", []))
        self.file_dest_list.set_items(file_cfg.get("destinations", []))
        self.file_inc_sched_list.set_items(file_cfg.get("incremental_schedules", []))
        # Carrega o cronograma Full do grid semanal
        full_sched = file_cfg.get("full_schedules", {})
        if isinstance(full_sched, list):
            full_sched = {day: "22:00" for day in full_sched}
            
        for day_en, (var, ent) in self.full_days_vars.items():
            ent.delete(0, 'end')
            if day_en in full_sched:
                var.set(True)
                ent.insert(0, str(full_sched[day_en]))
            else:
                var.set(False)
                ent.insert(0, "22:00")
                
        self.entry_file_zstd_level.set(str(file_cfg.get("compression_level", 15)))
        
        self.entry_file_full_qty.delete(0, 'end'); self.entry_file_full_qty.insert(0, str(file_cfg.get("retention_full_qty", 5)))
        
        self.sched_list.set_items(conn.get("schedules", []))
        
        rt = conn.get("retention_type", "Quantidade")
        if rt == "QUANTITY": rt = "Quantidade"
        elif rt == "AGE": rt = "Dias"
        self.retention_mode.set(rt)
        
        self.entry_qty.delete(0, 'end'); self.entry_qty.insert(0, str(conn.get("retention_quantity", 10)))
        self.entry_age.delete(0, 'end'); self.entry_age.insert(0, str(conn.get("retention_age_days", 15)))
        self.entry_daily.delete(0, 'end'); self.entry_daily.insert(0, str(conn.get("gfs_daily", 7)))
        self.entry_weekly.delete(0, 'end'); self.entry_weekly.insert(0, str(conn.get("gfs_weekly", 4)))
        self.entry_monthly.delete(0, 'end'); self.entry_monthly.insert(0, str(conn.get("gfs_monthly", 12)))
        
        if conn.get("require_dbcc", True): self.switch_dbcc.select()
        else: self.switch_dbcc.deselect()
        self.entry_timeout.delete(0, 'end'); self.entry_timeout.insert(0, str(conn.get("timeout", 3600)))
        self._on_retention_mode_change(self.retention_mode.get())
        
        # Atualiza os detalhes de Origem e Destino do Dashboard dinamicamente
        src_text = []
        if conn.get("db_backup_enabled", True):
            src_text.append(conn.get("engine", "SQL Server"))
        if conn.get("file_backup", {}).get("enabled", True):
            src_text.append("Arquivos")
        src_details = " + ".join(src_text) if src_text else "Nenhuma Origem Habilitada"
        if hasattr(self, 'lbl_src_details') and self.lbl_src_details:
            self.lbl_src_details.configure(text=src_details)
            
        dests = []
        if conn.get("db_backup_enabled", True):
            dests.extend(conn.get("destinations", []))
        if conn.get("file_backup", {}).get("enabled", True):
            dests.extend(conn.get("file_backup", {}).get("destinations", []))
            
        unique_dests = []
        for d in dests:
            if d not in unique_dests: unique_dests.append(d)
        dest_desc = ", ".join(unique_dests) if unique_dests else "Nenhum Destino Habilitado"
        if hasattr(self, 'lbl_dest_desc') and self.lbl_dest_desc:
            self.lbl_dest_desc.configure(text=dest_desc)
            
        # Atualiza a telemetria do Dashboard
        self._update_telemetry()

    def action_fetch_databases(self):
        self.btn_fetch_dbs.configure(state="disabled")
        self.update()
        
        host = self.entry_host.get()
        port = self.entry_port.get() or "1433"
        instance = self.entry_instance.get()
        user = self.entry_user.get()
        pwd = self.entry_pass.get()
        
        if not pwd:
            conn_cfg = self.config_mgr.current_config["connections"][self.active_conn_idx]
            if conn_cfg.get("password"): pwd = self.config_mgr.security.decrypt_data(conn_cfg.get("password"))
            
        if not host or not user:
            self.btn_fetch_dbs.configure(state="normal")
            messagebox.showwarning("Campos Incompletos", "Para buscar os bancos de dados, você precisa preencher o Host/IP e o Usuário.")
            return
        
        engine = self.entry_engine.get()
        
        try:
            import threading
            def fetch_task():
                try:
                    if engine == "MongoDB":
                        from src.drivers.mongo import MongoBackupEngine
                        driver = MongoBackupEngine(
                            host=host, port=port,
                            username=user, encrypted_password=self.config_mgr.security.encrypt_data(pwd) if pwd else "",
                            database="admin", timeout=10
                        )
                    else:
                        from src.drivers.sql_server import SQLServerBackupEngine
                        driver = SQLServerBackupEngine(
                            host=host, port=port, instance=instance,
                            username=user, encrypted_password=self.config_mgr.security.encrypt_data(pwd) if pwd else "",
                            database="master", timeout=10
                        )
                    driver.password = pwd
                    driver.connect()
                    dbs = driver.get_databases()
                    driver.disconnect()
                    
                    def safe_update():
                        self.btn_fetch_dbs.configure(state="normal")
                        if not dbs:
                            messagebox.showinfo("Auto-Discovery", "Nenhum banco de dados listado.")
                            return
                        
                        popup = ctk.CTkToplevel(self)
                        popup.title("Selecione os Bancos de Dados")
                        popup.geometry("350x450")
                        popup.transient(self)
                        popup.grab_set()
                        
                        # Centralizar popup
                        popup.update_idletasks()
                        x = (popup.winfo_screenwidth() // 2) - (350 // 2)
                        y = (popup.winfo_screenheight() // 2) - (450 // 2)
                        popup.geometry(f"+{x}+{y}")
                        
                        ctk.CTkLabel(popup, text="Selecione os bancos para backup:", font=ctk.CTkFont(size=14, weight="bold")).pack(pady=(15, 10))
                        
                        scroll = ctk.CTkScrollableFrame(popup, fg_color="transparent")
                        scroll.pack(fill="both", expand=True, padx=15, pady=5)
                        
                        cb_vars = {}
                        current_dbs = [d.strip() for d in self.entry_db.get("1.0", "end-1c").replace(",", "\n").split("\n") if d.strip()]
                        for db in dbs:
                            var = ctk.BooleanVar(value=(db in current_dbs))
                            cb = ctk.CTkCheckBox(scroll, text=db, variable=var, text_color=("#111827", "#F9FAFB"))
                            cb.pack(anchor="w", pady=5)
                            cb_vars[db] = var
                            
                        def on_confirm():
                            selected = [db for db, var in cb_vars.items() if var.get()]
                            self.entry_db.delete("1.0", "end")
                            self.entry_db.insert("1.0", "\n".join(selected))
                            popup.destroy()
                            
                        ctk.CTkButton(popup, text="Confirmar Seleção", command=on_confirm, height=40).pack(pady=15, padx=20, fill="x")

                    self.after(0, safe_update)
                except Exception as e:
                    def safe_err():
                        self.btn_fetch_dbs.configure(state="normal")
                        messagebox.showerror("Auto-Discovery Falhou", f"Não foi possível escanear o servidor.\n\nVerifique as credenciais de IP, Usuário e Senha.\nDetalhe técnico: {e}")
                    self.after(0, safe_err)

            threading.Thread(target=fetch_task, daemon=True).start()
        except Exception as err:
            self.btn_fetch_dbs.configure(state="normal")
            messagebox.showerror("Erro Crítico", str(err))

    def _test_connection_logic(self):
        """Testa a conexão com timeout absoluto de 20s para evitar hang em drivers bloqueantes."""
        import threading
        
        result_container = {"success": False, "msg": "Timeout de 20s excedido. O servidor não respondeu a tempo."}
        
        def _inner_test():
            engine = self.entry_engine.get()
            host = self.entry_host.get()
            port = self.entry_port.get() or "1433"
            instance = self.entry_instance.get()
            # Para teste de conexão, usamos o primeiro banco da lista, ou admin/master
            raw_db = self.entry_db.get("1.0", "end-1c").replace("\n", ",")
            dbs = [d.strip() for d in raw_db.split(",") if d.strip()]
            db = dbs[0] if dbs else ""
            user = self.entry_user.get()
            pwd = self.entry_pass.get()
            if not pwd:
                conn = self.config_mgr.current_config["connections"][self.active_conn_idx]
                if conn.get("password"): pwd = self.config_mgr.security.decrypt_data(conn.get("password"))
                    
            try:
                if engine == "MongoDB":
                    from src.drivers.mongo import MongoBackupEngine
                    driver = MongoBackupEngine(
                        host=host, port=port,
                        username=user, encrypted_password=self.config_mgr.security.encrypt_data(pwd) if pwd else "",
                        database=db or "admin", timeout=10
                    )
                else:
                    from src.drivers.sql_server import SQLServerBackupEngine
                    driver = SQLServerBackupEngine(
                        host=host, port=port, instance=instance,
                        username=user, encrypted_password=self.config_mgr.security.encrypt_data(pwd) if pwd else "",
                        database=db or "master", timeout=10
                    )
                driver.password = pwd
                driver.connect()
                driver.disconnect()
                result_container["success"] = True
                result_container["msg"] = "OK"
            except Exception as e:
                import traceback
                result_container["success"] = False
                result_container["msg"] = f"Motor: {engine} | Host: {host}:{port} | Erro: {type(e).__name__}: {str(e)}\n\nTraceback:\n{traceback.format_exc()}"
        
        worker = threading.Thread(target=_inner_test, daemon=True)
        worker.start()
        worker.join(timeout=20)
        
        if worker.is_alive():
            # A thread travou — registrar diagnóstico rico
            engine = self.entry_engine.get()
            host = self.entry_host.get()
            port = self.entry_port.get() or "?"
            result_container["msg"] = (
                f"TIMEOUT ABSOLUTO (20s): O driver '{engine}' travou ao tentar conectar em {host}:{port}. "
                f"Possíveis causas: firewall bloqueando a porta, servidor fora do ar, "
                f"handshake de autenticação pendente, ou versão do protocolo incompatível."
            )
        
        return result_container["success"], result_container["msg"]

    def action_test_connection(self):
        self.btn_test.configure(text="Testando...", state="disabled")
        self.update()
        
        def task():
            success, msg = self._test_connection_logic()
            def safe_update():
                self.btn_test.configure(text="Testar Conexão", state="normal")
                if success: 
                    messagebox.showinfo("Sucesso", "Conexão com o banco efetuada!")
                    self.orchestrator.db_manager.log_event(self.entry_name.get() or "Novo Perfil", "SUCESSO", 0, "TESTE CONEXÃO", "Conexão de teste bem sucedida.")
                else: 
                    messagebox.showerror("Falha", "Não foi possível conectar ao banco de dados. Verifique a aba de Atividades para detalhes técnicos.")
                    self.orchestrator.db_manager.log_event(self.entry_name.get() or "Novo Perfil", "FALHA CRÍTICA", 0, "TESTE CONEXÃO", msg)
                self.update_logs_grid()
            self.after(0, safe_update)
            
        import threading
        threading.Thread(target=task, daemon=True).start()

    def save_connections(self):
        self.btn_save_conn.configure(text="Validando...", state="disabled")
        self.update()
        
        db_enabled = bool(self.switch_db_backup_enabled.get())
        
        def task():
            if db_enabled:
                success, msg = self._test_connection_logic()
            else:
                success, msg = True, "OK"
                
            def safe_update():
                self.btn_save_conn.configure(text="Salvar Configuração", state="normal")
                if not success: 
                    messagebox.showerror("Validação Recusada", "As credenciais fornecidas não acessam o banco. A configuração NÃO foi salva. Detalhes em Atividades.")
                    self.orchestrator.db_manager.log_event(self.entry_name.get() or "Novo Perfil", "FALHA CRÍTICA", 0, "VALIDAÇÃO PERFIL", msg)
                    self.update_logs_grid()
                    return
                    
                cfg = self.config_mgr.current_config
                conn = cfg["connections"][self.active_conn_idx]
                
                conn["db_backup_enabled"] = db_enabled
                conn["name"] = self.entry_name.get()
                conn["engine"] = self.entry_engine.get()
                conn["host"] = self.entry_host.get()
                conn["port"] = int(self.entry_port.get() or 1433)
                conn["instance"] = self.entry_instance.get()
                conn["database"] = self.entry_db.get("1.0", "end-1c").replace("\n", ",").strip()
                conn["username"] = self.entry_user.get()
                
                pwd = self.entry_pass.get()
                if pwd: conn["password"] = self.config_mgr.security.encrypt_data(pwd)
                
                # Destinos específicos da conexão
                conn["destinations"] = self.db_dest_list.get_items()
                
                # Automação e Retenção específicas da conexão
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
                self._refresh_conn_dropdown()
                
                if db_enabled:
                    messagebox.showinfo("Blindagem Ativa", "Perfil validado e salvo com sucesso!")
                else:
                    messagebox.showinfo("Blindagem Ativa", "Configuração salva com sucesso! (Backup de Banco de Dados Desativado)")
                    
            self.after(0, safe_update)
            
        import threading
        threading.Thread(target=task, daemon=True).start()
            



    def hide_to_tray(self): self.withdraw()

    def on_state_change(self, state, message):
        self.tray.update_state(state, message)
        def safe_ui_update():
            color = "#2ECC71" if state == "STANDBY" else "dodgerblue" if state == "PROGRESS" else "#E74C3C"
            self.lbl_status.configure(text=f"[{state}] {message[:80]}", text_color=color)
            if state in ["STANDBY", "ERROR"]: self.update_logs_grid()
            
            # Bloqueia/Desbloqueia botões de ação do backup para evitar cliques duplos e operações paralelas perigosas
            btn_state = "disabled" if state == "PROGRESS" else "normal"
            for btn_attr in ['btn_run_main', 'btn_run_file_backup_inc', 'btn_run_file_backup_full', 'btn_restore', 'btn_restore_files', 'btn_gfs_manual']:
                if hasattr(self, btn_attr):
                    btn = getattr(self, btn_attr)
                    if btn:
                        btn.configure(state=btn_state)
                        
            # Atualiza o Status do Core no Dashboard
            if hasattr(self, 'lbl_kpi_health') and self.lbl_kpi_health:
                if state == "PROGRESS":
                    self.lbl_kpi_health.configure(text="EXECUTANDO", text_color="dodgerblue")
                elif state == "ERROR":
                    self.lbl_kpi_health.configure(text="ALERTA", text_color="#E74C3C")
                else:
                    self.lbl_kpi_health.configure(text="PROTEGIDO", text_color="#2ECC71")
                    
            # Atualiza o status do tubo de fluxo no Dashboard
            if hasattr(self, 'lbl_pipe_status') and self.lbl_pipe_status:
                if state == "PROGRESS":
                    self.lbl_pipe_status.configure(text="· · ·  TRANSFERINDO DADOS  · · ·", text_color="dodgerblue")
                else:
                    self.lbl_pipe_status.configure(text="· · ·  CORE ACTIVE  · · ·", text_color=("#3B82F6", "#60A5FA"))
                    
        self.after(0, safe_ui_update)

    def action_manual_backup(self):
        conn = self._get_active_conn()
        if not conn: return
        
        self.btn_run_main.configure(text="Testando Acesso...", state="disabled")
        self.update()
        
        def task():
            success, msg = self._test_connection_logic()
            def safe_update():
                if not success:
                    self.btn_run_main.configure(text="Executar Agora", state="normal")
                    messagebox.showerror("Falha de Comunicação", f"O banco de dados '{conn.get('database')}' não está acessível e o backup foi abortado.\n\nVerifique as credenciais ou se o servidor está online.")
                    return
                # Se passou no teste, restaura o rótulo original e delega o bloqueio ("disabled") ao on_state_change
                self.btn_run_main.configure(text="Executar Agora")
                self.orchestrator.execute_backup_batch([conn], is_manual=True)
            self.after(0, safe_update)
            
        import threading
        threading.Thread(target=task, daemon=True).start()

    def action_restore_backup(self):
        conn = self._get_active_conn()
        if not conn: return
        
        conn_name = conn.get("name", "Desconhecido")
        raw_db = conn.get("database", "Desconhecido")
        dbs = [d.strip() for d in raw_db.split(",") if d.strip()]
        dbs_str = ", ".join(dbs)
        
        dialog = ctk.CTkInputDialog(text=f"ALERTA VERMELHO: O Restore irá substituir TODOS OS DADOS atuais dos bancos vinculados ao perfil:\n{dbs_str}\n\nPara confirmar a restauração nestes destinos,\ndigite o nome exato do perfil de conexão:\n\n'{conn_name}'", title="Validação de Segurança - RESTORE")
        user_input = dialog.get_input()
        
        if user_input != conn_name:
            if user_input is not None:
                messagebox.showerror("Acesso Negado", "Nome do perfil incorreto. Operação de Restore abortada.")
            return
            
        file_path = filedialog.askopenfilename(filetypes=[("Poneglyph Package", "*.pgb"), ("Arquivos Bak", "*.bak")], title=f"Selecione o pacote para {conn_name}")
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
        connections = self._get_connections_list()
        for conn in connections:
            # DB schedules and destinations
            if conn.get("db_backup_enabled", True):
                all_schedules.extend(conn.get("schedules", []))
                for dest in conn.get("destinations", []):
                    if os.path.exists(dest):
                        for f in os.listdir(dest):
                            if f.endswith(".pgb"): total_bytes += os.path.getsize(os.path.join(dest, f))
            
            # File backups
            file_cfg = conn.get("file_backup", {})
            if file_cfg.get("enabled", True):
                all_schedules.extend(file_cfg.get("incremental_schedules", []))
                for dest in file_cfg.get("destinations", []):
                    if os.path.exists(dest):
                        for f in os.listdir(dest):
                            if f.endswith(".pgb-files"): total_bytes += os.path.getsize(os.path.join(dest, f))
                            
        storage_str = f"{total_bytes / (1024**3):.2f} GB" if total_bytes > 1024**3 else f"{total_bytes / (1024**2):.2f} MB"
        
        # Atualiza a KPI de Armazenamento
        if hasattr(self, 'lbl_kpi_storage') and self.lbl_kpi_storage:
            self.lbl_kpi_storage.configure(text=storage_str)
            
        # Atualiza a KPI de Perfis Cadastrados
        if hasattr(self, 'lbl_kpi_conns') and self.lbl_kpi_conns:
            self.lbl_kpi_conns.configure(text=f"{len(connections)} Perfis")
            
        # Calcula a Taxa de Sucesso baseada no histórico local
        try:
            logs = self.orchestrator.db_manager.get_logs()
            total_logs = len(logs)
            if total_logs > 0:
                successes = sum(1 for l in logs if l.get("status") in ["SUCESSO", "PASS (FILES)"])
                rate = (successes / total_logs) * 100
                rate_str = f"{rate:.1f}%"
            else:
                rate_str = "100%"
        except Exception:
            rate_str = "100%"
            
        if hasattr(self, 'lbl_kpi_success') and self.lbl_kpi_success:
            self.lbl_kpi_success.configure(text=rate_str)
            
        # Atualiza a listagem de últimos 3 eventos na UI do dashboard
        self._update_dashboard_recent_events()
            
        if not all_schedules:
            if hasattr(self, 'lbl_next_run') and self.lbl_next_run:
                self.lbl_next_run.configure(text="Próximo backup: Desativado")
        else:
            current_time = datetime.now().strftime("%H:%M")
            future = [s for s in all_schedules if s > current_time]
            next_run_str = f"Próximo backup global: {sorted(future)[0] if future else sorted(all_schedules)[0]}"
            if hasattr(self, 'lbl_next_run') and self.lbl_next_run:
                self.lbl_next_run.configure(text=next_run_str)

    def _update_dashboard_recent_events(self):
        if not hasattr(self, 'frame_events_list') or not self.frame_events_list:
            return
            
        # Limpa widgets anteriores do container
        for widget in self.frame_events_list.winfo_children():
            widget.destroy()
            
        try:
            logs = self.orchestrator.db_manager.get_logs()
            recent = logs[:3] # Pega os 3 mais recentes
        except Exception:
            recent = []
            
        if not recent:
            self.lbl_no_events = ctk.CTkLabel(self.frame_events_list, text="Sem atividades recentes gravadas.", font=ctk.CTkFont(size=12), text_color=("#6B7280", "#9CA3AF"))
            self.lbl_no_events.pack(pady=15)
            return
            
        for log in recent:
            row = ctk.CTkFrame(self.frame_events_list, fg_color="transparent")
            row.pack(fill="x", pady=2)
            
            status = log.get("status", "N/A")
            is_success = status in ["SUCESSO", "PASS (FILES)", "TESTE CONEXÃO", "EXPURGO"]
            badge_color = "#2ECC71" if is_success else "#E74C3C"
            
            lbl_badge = ctk.CTkLabel(row, text=f"[{status[:12]}]", font=ctk.CTkFont(size=10, weight="bold"), text_color=badge_color, width=90)
            lbl_badge.pack(side="left", padx=(0, 10))
            
            db_name = log.get("database_name", "N/A")
            lbl_name = ctk.CTkLabel(row, text=db_name[:25], font=ctk.CTkFont(size=11, weight="bold"), text_color=("#111827", "#F9FAFB"), anchor="w")
            lbl_name.pack(side="left", fill="x", expand=True)
            
            ts = log.get("timestamp", "")
            lbl_time = ctk.CTkLabel(row, text=ts[11:16] if len(ts) >= 16 else ts, font=ctk.CTkFont(size=11), text_color=("#6B7280", "#9CA3AF"))
            lbl_time.pack(side="right", padx=(10, 0))
