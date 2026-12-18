import ctypes
from datetime import datetime, timedelta
import os
from pathlib import Path
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog
import customtkinter as ctk

from . import __app_name__, __version__
from .config import AppConfig, get_resource_path
from .core import SUPPORTED_EXTS, inspect_file, parse_local_dt, process_file
from .i18n import tr

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    _HAS_DND_IMPORT = True
except Exception:
    DND_FILES = None
    TkinterDnD = None
    _HAS_DND_IMPORT = False


# Neutral dark slate palette
BG_MAIN = "#16161a"
BG_CARD = "#1f1f24"
BG_INPUT = "#26262c"
BORDER = "#2f2f38"
BORDER_ERROR = "#e05252"
LOG_OK = "#56b870"
LOG_ERR = "#e05252"
LOG_ERR_TEXT = "#e5a3a3"
TEXT_MAIN = "#e5e7eb"
TEXT_MUTED = "#9ca3af"
ACCENT = "#2f6feb"
ACCENT_HOVER = "#2559c2"
BTN_SEC = "#2b2b33"
BTN_SEC_HOVER = "#363640"

FONT_FAMILY = "Segoe UI"
FONT_MONO = "Consolas"


if _HAS_DND_IMPORT:

    class _BaseWindow(ctk.CTk, TkinterDnD.DnDWrapper):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.dnd_enabled = False
            try:
                self.TkdndVersion = TkinterDnD._require(self)
                self.dnd_enabled = True
            except Exception:
                self.dnd_enabled = False

else:

    class _BaseWindow(ctk.CTk):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.dnd_enabled = False


class OoxMetaApp(_BaseWindow):
    def __init__(self, initial_files: list[Path] | None = None):
        if os.name == "nt":
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("llorne.ooxmeta")
            except Exception:
                pass

        ctk.set_appearance_mode("dark")
        super().__init__()

        self.cfg = AppConfig.load()
        self.files: list[Path] = []
        self.selected_index: int | None = None
        self.last_output_dir: Path | None = None
        self._validated_entries: list[ctk.CTkEntry] = []

        self.title(f"{__app_name__} {__version__}")
        self.geometry("980x760")
        self.minsize(880, 660)
        self.configure(fg_color=BG_MAIN)
        self._apply_window_icon()

        self._init_vars()
        self._build_layout()
        self._apply_language()
        self._sync_visibility()

        if initial_files:
            self.add_files(initial_files)

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _apply_window_icon(self):
        icon_path = get_resource_path("assets/icon.ico")
        if os.name == "nt" and icon_path.is_file():
            def _set_ico():
                try:
                    self.iconbitmap(str(icon_path))
                except Exception:
                    pass

            _set_ico()
            # CustomTkinter overrides iconbitmap ~200ms after init; re-apply once after it finishes
            self.after(250, _set_ico)

    def _t(self, key: str, **kwargs) -> str:
        return tr(self.cfg.language, key, **kwargs)

    def _init_vars(self):
        now = datetime.now()
        default_created = self.cfg.manual_created or (now - timedelta(days=3)).strftime("%Y-%m-%d 15:20")
        default_modified = self.cfg.manual_modified or (now - timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M")

        self.var_author = tk.StringVar(value=self.cfg.author)
        self.var_same_lmb = tk.BooleanVar(value=self.cfg.sync_last_modified_by)
        self.var_lmb = tk.StringVar(value=self.cfg.last_modified_by)

        self.var_days_min = tk.StringVar(value=str(self.cfg.days_ago_min))
        self.var_days_max = tk.StringVar(value=str(self.cfg.days_ago_max))
        self.var_hour_start = tk.StringVar(value=str(self.cfg.hour_start))
        self.var_hour_end = tk.StringVar(value=str(self.cfg.hour_end))
        self.var_near_now = tk.BooleanVar(value=self.cfg.modified_near_now)

        self.var_man_created = tk.StringVar(value=default_created)
        self.var_man_modified = tk.StringVar(value=default_modified)

        self.var_man_minutes = tk.StringVar(value=str(self.cfg.manual_minutes))
        self.var_man_revisions = tk.StringVar(value=str(self.cfg.manual_revisions))
        self.var_rsid = tk.BooleanVar(value=self.cfg.patch_word_rsids)
        self.var_app_tag = tk.BooleanVar(value=self.cfg.normalize_app_tag)

        self.var_strip_dates = tk.BooleanVar(value=self.cfg.strip_reset_dates)
        self.var_custom_dir = tk.StringVar(value=self.cfg.custom_output_dir)
        self.var_sync_fs = tk.BooleanVar(value=self.cfg.sync_fs_timestamps)

    def _make_entry(self, parent, textvariable: tk.StringVar, height: int = 28, validated: bool = True) -> ctk.CTkEntry:
        entry = ctk.CTkEntry(
            parent,
            textvariable=textvariable,
            fg_color=BG_INPUT,
            border_color=BORDER,
            border_width=1,
            height=height,
        )
        if validated:
            self._validated_entries.append(entry)
            entry.bind("<KeyRelease>", lambda _e, w=entry: w.configure(border_color=BORDER))
        return entry

    def _clear_validation_highlights(self):
        for w in self._validated_entries:
            w.configure(border_color=BORDER)

    def _mark_invalid(self, *widgets: ctk.CTkEntry):
        for w in widgets:
            w.configure(border_color=BORDER_ERROR)

    def _build_layout(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Top header bar
        top = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=0, height=52, border_width=0)
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)

        title_box = ctk.CTkFrame(top, fg_color="transparent")
        title_box.grid(row=0, column=0, padx=18, pady=10, sticky="w")
        ctk.CTkLabel(
            title_box,
            text=__app_name__,
            font=(FONT_FAMILY, 17, "bold"),
            text_color=TEXT_MAIN,
        ).pack(side="left")
        ctk.CTkLabel(
            title_box,
            text=f"  v{__version__}",
            font=(FONT_MONO, 11),
            text_color=TEXT_MUTED,
        ).pack(side="left", pady=(2, 0))

        controls = ctk.CTkFrame(top, fg_color="transparent")
        controls.grid(row=0, column=2, padx=18, pady=10, sticky="e")

        self.seg_mode = ctk.CTkSegmentedButton(
            controls,
            values=["Edit", "Strip"],
            command=self._on_mode_change,
            fg_color=BG_INPUT,
            selected_color=ACCENT,
            selected_hover_color=ACCENT_HOVER,
            unselected_color=BG_INPUT,
            unselected_hover_color=BTN_SEC_HOVER,
            font=(FONT_FAMILY, 12),
            height=30,
        )
        self.seg_mode.pack(side="left", padx=(0, 12))

        self.seg_lang = ctk.CTkSegmentedButton(
            controls,
            values=["EN", "RU"],
            command=self._on_lang_change,
            fg_color=BG_INPUT,
            selected_color=BTN_SEC_HOVER,
            selected_hover_color=BTN_SEC_HOVER,
            unselected_color=BG_INPUT,
            unselected_hover_color=BTN_SEC,
            font=(FONT_FAMILY, 12),
            height=30,
            width=84,
        )
        self.seg_lang.set(self.cfg.language.upper())
        self.seg_lang.pack(side="left")

        # Main two-column workspace
        main = ctk.CTkFrame(self, fg_color="transparent")
        main.grid(row=1, column=0, sticky="nsew", padx=16, pady=(12, 8))
        main.grid_columnconfigure(0, weight=5, uniform="col")
        main.grid_columnconfigure(1, weight=6, uniform="col")
        main.grid_rowconfigure(0, weight=1)

        self._build_left_column(main)
        self._build_right_column(main)

        # Bottom log panel
        log_card = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=8, border_width=1, border_color=BORDER)
        log_card.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 12))
        log_card.grid_columnconfigure(0, weight=1)

        log_hdr_row = ctk.CTkFrame(log_card, fg_color="transparent")
        log_hdr_row.grid(row=0, column=0, sticky="ew", padx=12, pady=(6, 3))
        log_hdr_row.grid_columnconfigure(0, weight=1)

        self.lbl_log_hdr = ctk.CTkLabel(log_hdr_row, text="", font=(FONT_FAMILY, 11, "bold"), text_color=TEXT_MUTED)
        self.lbl_log_hdr.grid(row=0, column=0, sticky="w")

        self.btn_open_folder = ctk.CTkButton(
            log_hdr_row,
            text="",
            width=96,
            height=22,
            fg_color=BTN_SEC,
            hover_color=BTN_SEC_HOVER,
            text_color=TEXT_MUTED,
            font=(FONT_FAMILY, 11),
            corner_radius=5,
            state="disabled",
            command=self._on_open_folder,
        )
        self.btn_open_folder.grid(row=0, column=1, sticky="e")

        self.txt_log = ctk.CTkTextbox(
            log_card,
            height=80,
            fg_color=BG_INPUT,
            text_color=TEXT_MAIN,
            font=(FONT_MONO, 11),
            border_width=0,
            corner_radius=6,
            state="disabled",
        )
        self.txt_log.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 10))
        self.txt_log._textbox.tag_config("ok", foreground=LOG_OK)
        self.txt_log._textbox.tag_config("err", foreground=LOG_ERR)
        self.txt_log._textbox.tag_config("err_text", foreground=LOG_ERR_TEXT)
        self.txt_log._textbox.tag_config("muted", foreground=TEXT_MUTED)

    def _build_left_column(self, parent):
        left = ctk.CTkFrame(parent, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(0, weight=5)
        left.grid_rowconfigure(1, weight=5)

        # File Queue Card
        files_card = ctk.CTkFrame(left, fg_color=BG_CARD, corner_radius=8, border_width=1, border_color=BORDER)
        files_card.grid(row=0, column=0, sticky="nsew", pady=(0, 10))
        files_card.grid_columnconfigure(0, weight=1)
        files_card.grid_rowconfigure(2, weight=1)

        hdr = ctk.CTkFrame(files_card, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 6))
        hdr.grid_columnconfigure(0, weight=1)

        self.lbl_files_hdr = ctk.CTkLabel(hdr, text="", font=(FONT_FAMILY, 13, "bold"), text_color=TEXT_MAIN)
        self.lbl_files_hdr.grid(row=0, column=0, sticky="w")

        btn_row = ctk.CTkFrame(hdr, fg_color="transparent")
        btn_row.grid(row=0, column=1, sticky="e")

        self.btn_add = ctk.CTkButton(
            btn_row, text="", width=82, height=28, fg_color=ACCENT, hover_color=ACCENT_HOVER,
            font=(FONT_FAMILY, 12), command=self._on_add_files,
        )
        self.btn_add.pack(side="left", padx=(0, 6))

        self.btn_remove = ctk.CTkButton(
            btn_row, text="", width=72, height=28, fg_color=BTN_SEC, hover_color=BTN_SEC_HOVER,
            font=(FONT_FAMILY, 12), command=self._on_remove_selected,
        )
        self.btn_remove.pack(side="left", padx=(0, 6))

        self.btn_clear = ctk.CTkButton(
            btn_row, text="", width=68, height=28, fg_color=BTN_SEC, hover_color=BTN_SEC_HOVER,
            font=(FONT_FAMILY, 12), command=self._on_clear_files,
        )
        self.btn_clear.pack(side="left")

        self.lbl_drop_hint = ctk.CTkLabel(
            files_card, text="", font=(FONT_FAMILY, 11), text_color=TEXT_MUTED, anchor="w"
        )
        self.lbl_drop_hint.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 6))

        list_wrap = ctk.CTkFrame(files_card, fg_color=BG_INPUT, corner_radius=6)
        list_wrap.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 12))
        list_wrap.grid_columnconfigure(0, weight=1)
        list_wrap.grid_rowconfigure(0, weight=1)

        self.listbox = tk.Listbox(
            list_wrap,
            bg=BG_INPUT,
            fg=TEXT_MAIN,
            selectbackground=ACCENT,
            selectforeground="#ffffff",
            activestyle="none",
            borderwidth=0,
            highlightthickness=0,
            font=(FONT_FAMILY, 10),
        )
        self.listbox.grid(row=0, column=0, sticky="nsew", padx=6, pady=6)
        self.listbox.bind("<<ListboxSelect>>", self._on_file_select)
        self.listbox.bind("<Delete>", lambda _e: self._on_remove_selected())

        if self.dnd_enabled and DND_FILES is not None:
            for widget in (files_card, list_wrap, self.listbox):
                widget.drop_target_register(DND_FILES)
                widget.dnd_bind("<<Drop>>", self._on_drop)

        # Inspector Card
        insp_card = ctk.CTkFrame(left, fg_color=BG_CARD, corner_radius=8, border_width=1, border_color=BORDER)
        insp_card.grid(row=1, column=0, sticky="nsew")
        insp_card.grid_columnconfigure(0, weight=1)
        insp_card.grid_rowconfigure(1, weight=1)

        self.lbl_insp_hdr = ctk.CTkLabel(insp_card, text="", font=(FONT_FAMILY, 13, "bold"), text_color=TEXT_MAIN)
        self.lbl_insp_hdr.grid(row=0, column=0, sticky="w", padx=12, pady=(10, 6))

        self.txt_inspector = ctk.CTkTextbox(
            insp_card,
            fg_color=BG_INPUT,
            text_color=TEXT_MAIN,
            font=(FONT_MONO, 11),
            border_width=0,
            corner_radius=6,
            state="disabled",
        )
        self.txt_inspector.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))

    def _build_right_column(self, parent):
        right = ctk.CTkFrame(parent, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(0, weight=1)

        self.scroll_settings = ctk.CTkScrollableFrame(
            right,
            fg_color=BG_CARD,
            corner_radius=8,
            border_width=1,
            border_color=BORDER,
        )
        self.scroll_settings.grid(row=0, column=0, sticky="nsew", pady=(0, 10))
        self.scroll_settings.grid_columnconfigure(0, weight=1)

        # --- EDIT MODE CONTAINER ---
        self.frame_edit = ctk.CTkFrame(self.scroll_settings, fg_color="transparent")
        self.frame_edit.grid_columnconfigure(0, weight=1)

        # Identity
        self.lbl_sec_id = self._section_label(self.frame_edit)
        self.lbl_sec_id.grid(row=0, column=0, sticky="w", padx=10, pady=(4, 2))

        self.lbl_author = self._field_label(self.frame_edit)
        self.lbl_author.grid(row=1, column=0, sticky="w", padx=10)
        self.ent_author = self._make_entry(self.frame_edit, self.var_author, height=28, validated=False)
        self.ent_author.grid(row=2, column=0, sticky="ew", padx=10, pady=(1, 4))

        self.chk_same_lmb = ctk.CTkCheckBox(
            self.frame_edit,
            text="",
            variable=self.var_same_lmb,
            command=self._sync_visibility,
            font=(FONT_FAMILY, 12),
            checkbox_width=18,
            checkbox_height=18,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
        )
        self.chk_same_lmb.grid(row=3, column=0, sticky="w", padx=10, pady=(0, 2))

        self.frame_lmb = ctk.CTkFrame(self.frame_edit, fg_color="transparent")
        self.frame_lmb.grid_columnconfigure(0, weight=1)
        self.lbl_lmb_input = self._field_label(self.frame_lmb)
        self.lbl_lmb_input.grid(row=0, column=0, sticky="w")
        self.ent_lmb = self._make_entry(self.frame_lmb, self.var_lmb, height=30, validated=False)
        self.ent_lmb.grid(row=1, column=0, sticky="ew", pady=(2, 4))

        # Dates
        self.lbl_sec_dates = self._section_label(self.frame_edit)
        self.lbl_sec_dates.grid(row=5, column=0, sticky="w", padx=10, pady=(8, 2))

        self.seg_date_mode = ctk.CTkSegmentedButton(
            self.frame_edit,
            values=["Random offset", "Manual"],
            command=self._on_date_mode_change,
            fg_color=BG_INPUT,
            selected_color=ACCENT,
            selected_hover_color=ACCENT_HOVER,
            unselected_color=BG_INPUT,
            font=(FONT_FAMILY, 12),
            height=26,
        )
        self.seg_date_mode.grid(row=6, column=0, sticky="ew", padx=10, pady=(0, 5))

        # Random dates sub-panel
        self.frame_date_rand = ctk.CTkFrame(self.frame_edit, fg_color="transparent")
        self.frame_date_rand.grid_columnconfigure((0, 1), weight=1)

        self.lbl_days_ago = self._field_label(self.frame_date_rand)
        self.lbl_days_ago.grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.lbl_hours = self._field_label(self.frame_date_rand)
        self.lbl_hours.grid(row=0, column=1, sticky="w", padx=(6, 0))

        days_row = ctk.CTkFrame(self.frame_date_rand, fg_color="transparent")
        days_row.grid(row=1, column=0, sticky="ew", padx=(0, 6), pady=(2, 6))
        days_row.grid_columnconfigure((0, 2), weight=1)
        self.ent_days_min = self._make_entry(days_row, self.var_days_min, height=28)
        self.ent_days_min.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(days_row, text=" - ", text_color=TEXT_MUTED).grid(row=0, column=1)
        self.ent_days_max = self._make_entry(days_row, self.var_days_max, height=28)
        self.ent_days_max.grid(row=0, column=2, sticky="ew")

        hours_row = ctk.CTkFrame(self.frame_date_rand, fg_color="transparent")
        hours_row.grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=(2, 6))
        hours_row.grid_columnconfigure((0, 2), weight=1)
        self.ent_hour_start = self._make_entry(hours_row, self.var_hour_start, height=28)
        self.ent_hour_start.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(hours_row, text=" - ", text_color=TEXT_MUTED).grid(row=0, column=1)
        self.ent_hour_end = self._make_entry(hours_row, self.var_hour_end, height=28)
        self.ent_hour_end.grid(row=0, column=2, sticky="ew")

        self.chk_near_now = ctk.CTkCheckBox(
            self.frame_date_rand,
            text="",
            variable=self.var_near_now,
            font=(FONT_FAMILY, 12),
            checkbox_width=18,
            checkbox_height=18,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
        )
        self.chk_near_now.grid(row=2, column=0, columnspan=2, sticky="w", pady=(2, 4))

        # Manual dates sub-panel
        self.frame_date_man = ctk.CTkFrame(self.frame_edit, fg_color="transparent")
        self.frame_date_man.grid_columnconfigure((0, 1), weight=1)

        self.lbl_man_created = self._field_label(self.frame_date_man)
        self.lbl_man_created.grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.lbl_man_modified = self._field_label(self.frame_date_man)
        self.lbl_man_modified.grid(row=0, column=1, sticky="w", padx=(6, 0))

        self.ent_man_created = self._make_entry(self.frame_date_man, self.var_man_created, height=28)
        self.ent_man_created.grid(row=1, column=0, sticky="ew", padx=(0, 6), pady=(2, 4))
        self.ent_man_modified = self._make_entry(self.frame_date_man, self.var_man_modified, height=28)
        self.ent_man_modified.grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=(2, 4))

        # Effort / Edit History
        self.lbl_sec_effort = self._section_label(self.frame_edit)
        self.lbl_sec_effort.grid(row=8, column=0, sticky="w", padx=10, pady=(8, 2))

        self.seg_time_mode = ctk.CTkSegmentedButton(
            self.frame_edit,
            values=["Auto (by volume)", "Manual"],
            command=self._on_time_mode_change,
            fg_color=BG_INPUT,
            selected_color=ACCENT,
            selected_hover_color=ACCENT_HOVER,
            unselected_color=BG_INPUT,
            font=(FONT_FAMILY, 12),
            height=26,
        )
        self.seg_time_mode.grid(row=9, column=0, sticky="ew", padx=10, pady=(0, 5))

        self.frame_time_man = ctk.CTkFrame(self.frame_edit, fg_color="transparent")
        self.frame_time_man.grid_columnconfigure((0, 1), weight=1)
        self.lbl_minutes = self._field_label(self.frame_time_man)
        self.lbl_minutes.grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.lbl_rev_count = self._field_label(self.frame_time_man)
        self.lbl_rev_count.grid(row=0, column=1, sticky="w", padx=(6, 0))
        self.ent_man_minutes = self._make_entry(self.frame_time_man, self.var_man_minutes, height=28)
        self.ent_man_minutes.grid(row=1, column=0, sticky="ew", padx=(0, 6), pady=(2, 6))
        self.ent_man_revisions = self._make_entry(self.frame_time_man, self.var_man_revisions, height=28)
        self.ent_man_revisions.grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=(2, 6))

        self.chk_rsid = ctk.CTkCheckBox(
            self.frame_edit, text="", variable=self.var_rsid, font=(FONT_FAMILY, 12),
            checkbox_width=18, checkbox_height=18, fg_color=ACCENT, hover_color=ACCENT_HOVER,
        )
        self.chk_rsid.grid(row=11, column=0, sticky="w", padx=10, pady=(2, 4))

        self.chk_app_tag = ctk.CTkCheckBox(
            self.frame_edit, text="", variable=self.var_app_tag, font=(FONT_FAMILY, 12),
            checkbox_width=18, checkbox_height=18, fg_color=ACCENT, hover_color=ACCENT_HOVER,
        )
        self.chk_app_tag.grid(row=12, column=0, sticky="w", padx=10, pady=(0, 4))

        # --- STRIP MODE CONTAINER ---
        self.frame_strip = ctk.CTkFrame(self.scroll_settings, fg_color="transparent")
        self.frame_strip.grid_columnconfigure(0, weight=1)

        self.lbl_sec_strip = self._section_label(self.frame_strip)
        self.lbl_sec_strip.grid(row=0, column=0, sticky="w", padx=10, pady=(6, 6))

        self.lbl_strip_desc = ctk.CTkLabel(
            self.frame_strip,
            text="",
            justify="left",
            wraplength=430,
            font=(FONT_FAMILY, 12),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        self.lbl_strip_desc.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 10))

        self.chk_strip_dates = ctk.CTkCheckBox(
            self.frame_strip, text="", variable=self.var_strip_dates, font=(FONT_FAMILY, 12),
            checkbox_width=18, checkbox_height=18, fg_color=ACCENT, hover_color=ACCENT_HOVER,
        )
        self.chk_strip_dates.grid(row=2, column=0, sticky="w", padx=10, pady=(0, 8))

        # --- OUTPUT SECTION (ALWAYS VISIBLE) ---
        self.frame_output = ctk.CTkFrame(self.scroll_settings, fg_color="transparent")
        self.frame_output.grid(row=2, column=0, sticky="ew", pady=(6, 4))
        self.frame_output.grid_columnconfigure(0, weight=1)

        self.lbl_sec_out = self._section_label(self.frame_output)
        self.lbl_sec_out.grid(row=0, column=0, sticky="w", padx=10, pady=(2, 2))

        self.lbl_dest = self._field_label(self.frame_output)
        self.lbl_dest.grid(row=1, column=0, sticky="w", padx=10)

        self.cmb_output = ctk.CTkOptionMenu(
            self.frame_output,
            values=["Desktop", "Alongside source", "Custom folder", "Overwrite source"],
            command=self._on_output_mode_change,
            fg_color=BG_INPUT,
            button_color=BTN_SEC,
            button_hover_color=BTN_SEC_HOVER,
            dropdown_fg_color=BG_CARD,
            font=(FONT_FAMILY, 12),
            height=28,
        )
        self.cmb_output.grid(row=2, column=0, sticky="ew", padx=10, pady=(1, 4))

        self.frame_custom_dir = ctk.CTkFrame(self.frame_output, fg_color="transparent")
        self.frame_custom_dir.grid_columnconfigure(0, weight=1)
        self.ent_custom_dir = self._make_entry(self.frame_custom_dir, self.var_custom_dir, height=28)
        self.ent_custom_dir.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.btn_browse = ctk.CTkButton(
            self.frame_custom_dir, text="", width=80, height=28, fg_color=BTN_SEC, hover_color=BTN_SEC_HOVER,
            font=(FONT_FAMILY, 12), command=self._on_browse_dir,
        )
        self.btn_browse.grid(row=0, column=1)

        self.chk_sync_fs = ctk.CTkCheckBox(
            self.frame_output, text="", variable=self.var_sync_fs, font=(FONT_FAMILY, 12),
            checkbox_width=18, checkbox_height=18, fg_color=ACCENT, hover_color=ACCENT_HOVER,
        )
        self.chk_sync_fs.grid(row=4, column=0, sticky="w", padx=10, pady=(4, 6))

        # Primary action button
        self.btn_process = ctk.CTkButton(
            right,
            text="",
            height=40,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            font=(FONT_FAMILY, 13, "bold"),
            corner_radius=8,
            command=self._on_process,
        )
        self.btn_process.grid(row=1, column=0, sticky="ew")

    def _section_label(self, parent):
        return ctk.CTkLabel(parent, text="", font=(FONT_FAMILY, 13, "bold"), text_color=TEXT_MAIN)

    def _field_label(self, parent):
        return ctk.CTkLabel(parent, text="", font=(FONT_FAMILY, 11), text_color=TEXT_MUTED)

    def _output_options(self) -> list[tuple[str, str]]:
        return [
            ("desktop", self._t("out_desktop")),
            ("alongside", self._t("out_alongside")),
            ("custom", self._t("out_custom")),
            ("overwrite", self._t("out_overwrite")),
        ]

    def _apply_language(self):
        self.lbl_files_hdr.configure(text=self._t("files_header"))
        self.btn_add.configure(text=self._t("btn_add"))
        self.btn_remove.configure(text=self._t("btn_remove"))
        self.btn_clear.configure(text=self._t("btn_clear"))
        self.lbl_drop_hint.configure(
            text=self._t("drop_hint_dnd") if self.dnd_enabled else self._t("drop_hint_nodnd")
        )
        self.lbl_insp_hdr.configure(text=self._t("inspector_header"))
        self.lbl_log_hdr.configure(text=self._t("log_header"))
        self.btn_open_folder.configure(text=self._t("btn_open_folder"))

        mode_vals = [self._t("mode_edit"), self._t("mode_strip")]
        self.seg_mode.configure(values=mode_vals)
        self.seg_mode.set(mode_vals[0] if self.cfg.mode == "edit" else mode_vals[1])

        self.lbl_sec_id.configure(text=self._t("sec_identity"))
        self.lbl_author.configure(text=self._t("lbl_author"))
        self.chk_same_lmb.configure(text=self._t("chk_same_lmb"))
        self.lbl_lmb_input.configure(text=self._t("lbl_lmb_input"))

        self.lbl_sec_dates.configure(text=self._t("sec_dates"))
        date_vals = [self._t("date_random"), self._t("date_manual")]
        self.seg_date_mode.configure(values=date_vals)
        self.seg_date_mode.set(date_vals[0] if self.cfg.date_mode == "random" else date_vals[1])

        self.lbl_days_ago.configure(text=self._t("lbl_days_ago"))
        self.lbl_hours.configure(text=self._t("lbl_hours"))
        self.chk_near_now.configure(text=self._t("chk_near_now"))
        self.lbl_man_created.configure(text=self._t("lbl_man_created"))
        self.lbl_man_modified.configure(text=self._t("lbl_man_modified"))

        self.lbl_sec_effort.configure(text=self._t("sec_effort"))
        time_vals = [self._t("time_auto"), self._t("time_manual")]
        self.seg_time_mode.configure(values=time_vals)
        self.seg_time_mode.set(time_vals[0] if self.cfg.time_mode == "auto" else time_vals[1])
        self.lbl_minutes.configure(text=self._t("lbl_minutes"))
        self.lbl_rev_count.configure(text=self._t("lbl_rev_count"))
        self.chk_rsid.configure(text=self._t("chk_rsid"))
        self.chk_app_tag.configure(text=self._t("chk_app_tag"))

        self.lbl_sec_strip.configure(text=self._t("sec_strip"))
        self.lbl_strip_desc.configure(text=self._t("strip_desc"))
        self.chk_strip_dates.configure(text=self._t("chk_strip_dates"))

        self.lbl_sec_out.configure(text=self._t("sec_output"))
        self.lbl_dest.configure(text=self._t("lbl_destination"))
        opts = self._output_options()
        self.cmb_output.configure(values=[label for _, label in opts])
        current_label = dict(opts).get(self.cfg.output_mode, opts[0][1])
        self.cmb_output.set(current_label)
        self.btn_browse.configure(text=self._t("btn_browse"))
        self.chk_sync_fs.configure(text=self._t("chk_sync_fs"))

        self._update_process_btn()
        self._refresh_inspector()

    def _sync_visibility(self):
        self._clear_validation_highlights()
        if self.cfg.mode == "edit":
            self.frame_strip.grid_forget()
            self.frame_edit.grid(row=0, column=0, sticky="ew")
        else:
            self.frame_edit.grid_forget()
            self.frame_strip.grid(row=0, column=0, sticky="ew")

        if self.var_same_lmb.get():
            self.frame_lmb.grid_forget()
        else:
            self.frame_lmb.grid(row=4, column=0, sticky="ew", padx=10, pady=(0, 4))

        if self.cfg.date_mode == "random":
            self.frame_date_man.grid_forget()
            self.frame_date_rand.grid(row=7, column=0, sticky="ew", padx=10)
        else:
            self.frame_date_rand.grid_forget()
            self.frame_date_man.grid(row=7, column=0, sticky="ew", padx=10)

        if self.cfg.time_mode == "manual":
            self.frame_time_man.grid(row=10, column=0, sticky="ew", padx=10)
        else:
            self.frame_time_man.grid_forget()

        if self.cfg.output_mode == "custom":
            self.frame_custom_dir.grid(row=3, column=0, sticky="ew", padx=10, pady=(0, 4))
        else:
            self.frame_custom_dir.grid_forget()

    def _update_process_btn(self):
        n = len(self.files)
        if n > 0:
            self.btn_process.configure(
                text=self._t("btn_process_n", n=n),
                state="normal",
                fg_color=ACCENT,
                text_color="#ffffff",
            )
        else:
            self.btn_process.configure(
                text=self._t("btn_process"),
                state="disabled",
                fg_color=BTN_SEC,
                text_color=TEXT_MUTED,
            )

    def _on_lang_change(self, val: str):
        self.cfg.language = val.lower()
        self._apply_language()
        self._save_config_safe()

    def _on_mode_change(self, val: str):
        self.cfg.mode = "edit" if val == self._t("mode_edit") else "strip"
        self._sync_visibility()
        self._save_config_safe()

    def _on_date_mode_change(self, val: str):
        self.cfg.date_mode = "random" if val == self._t("date_random") else "manual"
        self._sync_visibility()

    def _on_time_mode_change(self, val: str):
        self.cfg.time_mode = "auto" if val == self._t("time_auto") else "manual"
        self._sync_visibility()

    def _on_output_mode_change(self, val: str):
        rev = {label: key for key, label in self._output_options()}
        self.cfg.output_mode = rev.get(val, "desktop")
        self._sync_visibility()

    def _on_browse_dir(self):
        chosen = filedialog.askdirectory(title=self._t("dlg_select_dir"))
        if chosen:
            self.var_custom_dir.set(chosen)
            self.ent_custom_dir.configure(border_color=BORDER)

    def _on_add_files(self):
        paths = filedialog.askopenfilenames(
            title=self._t("dlg_select_files"),
            filetypes=[(self._t("file_filter"), "*.docx *.pptx *.xlsx")],
        )
        if paths:
            self.add_files([Path(p) for p in paths])

    def _on_drop(self, event):
        try:
            raw_paths = self.tk.splitlist(event.data)
            self.add_files([Path(p) for p in raw_paths])
        except Exception as e:
            self._log(f"[ERROR] Drop failed: {e}")

    def add_files(self, paths: list[Path]):
        existing = {p.resolve() for p in self.files}
        added = 0
        for p in paths:
            if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS:
                rp = p.resolve()
                if rp not in existing:
                    self.files.append(p)
                    existing.add(rp)
                    self.listbox.insert(tk.END, f"{p.name}  ({p.parent})")
                    added += 1
        if added and self.selected_index is None and self.files:
            self.listbox.selection_set(0)
            self.selected_index = 0
            self._refresh_inspector()
        self._update_process_btn()

    def _on_remove_selected(self):
        sel = list(self.listbox.curselection())
        for idx in reversed(sel):
            self.listbox.delete(idx)
            del self.files[idx]
        self.selected_index = None
        if self.files:
            self.listbox.selection_set(0)
            self.selected_index = 0
        self._refresh_inspector()
        self._update_process_btn()

    def _on_clear_files(self):
        self.files.clear()
        self.listbox.delete(0, tk.END)
        self.selected_index = None
        self._refresh_inspector()
        self._update_process_btn()

    def _on_file_select(self, _event=None):
        sel = self.listbox.curselection()
        self.selected_index = sel[0] if sel else None
        self._refresh_inspector()

    def _refresh_inspector(self):
        self.txt_inspector.configure(state="normal")
        self.txt_inspector.delete("1.0", tk.END)

        if self.selected_index is None or self.selected_index >= len(self.files):
            self.txt_inspector.insert(tk.END, self._t("inspector_empty"))
            self.txt_inspector.configure(state="disabled")
            return

        path = self.files[self.selected_index]
        try:
            meta = inspect_file(path)
            if meta.ext == ".docx":
                vol = f"{meta.words} words"
            elif meta.ext == ".pptx":
                vol = f"{meta.slides} slides, {meta.words} words"
            else:
                vol = f"{meta.sheets} sheets, {meta.cells} cells"

            comp_mgr = " / ".join(x for x in (meta.company, meta.manager) if x) or "-"
            rows = [
                (self._t("lbl_type"), meta.ext.upper().lstrip(".")),
                (self._t("lbl_volume"), vol),
                (self._t("lbl_creator"), meta.creator or "-"),
                (self._t("lbl_last_mod_by"), meta.last_modified_by or "-"),
                (self._t("lbl_created"), meta.created or "-"),
                (self._t("lbl_modified"), meta.modified or "-"),
                (self._t("lbl_total_time"), meta.total_time or "-"),
                (self._t("lbl_revisions"), meta.revision or "-"),
                (self._t("lbl_app"), meta.application or "-"),
                (self._t("lbl_company"), comp_mgr),
                (self._t("lbl_fs_times"), f"{meta.fs_created or '-'}  |  {meta.fs_modified or '-'}"),
            ]
            pad = max(len(label) for label, _ in rows) + 2
            lines = [f"{label:<{pad}}{val}" for label, val in rows]
            self.txt_inspector.insert(tk.END, "\n".join(lines))
        except Exception as e:
            self.txt_inspector.insert(tk.END, f"Failed to read metadata: {e}")

        self.txt_inspector.configure(state="disabled")

    @staticmethod
    def _parse_int(raw: str) -> int | None:
        s = raw.strip()
        if not s:
            return None
        try:
            return int(s)
        except ValueError:
            return None

    def _validate_and_collect(self) -> tuple[AppConfig | None, list[str]]:
        self._clear_validation_highlights()
        errors: list[str] = []

        days_min = self.cfg.days_ago_min
        days_max = self.cfg.days_ago_max
        hour_start = self.cfg.hour_start
        hour_end = self.cfg.hour_end
        man_minutes = self.cfg.manual_minutes
        man_revisions = self.cfg.manual_revisions
        man_created = self.var_man_created.get().strip()
        man_modified = self.var_man_modified.get().strip()
        custom_dir = self.var_custom_dir.get().strip()

        if self.cfg.mode == "edit":
            if self.cfg.date_mode == "random":
                d_min = self._parse_int(self.var_days_min.get())
                d_max = self._parse_int(self.var_days_max.get())
                days_ok = True
                if d_min is None or not (0 <= d_min <= 3650):
                    self._mark_invalid(self.ent_days_min)
                    days_ok = False
                if d_max is None or not (0 <= d_max <= 3650):
                    self._mark_invalid(self.ent_days_max)
                    days_ok = False
                if not days_ok:
                    errors.append(self._t("err_days_int"))
                elif d_min > d_max:
                    self._mark_invalid(self.ent_days_min, self.ent_days_max)
                    errors.append(self._t("err_days_order"))
                else:
                    days_min, days_max = d_min, d_max

                h_s = self._parse_int(self.var_hour_start.get())
                h_e = self._parse_int(self.var_hour_end.get())
                hours_ok = True
                if h_s is None or not (0 <= h_s <= 23):
                    self._mark_invalid(self.ent_hour_start)
                    hours_ok = False
                if h_e is None or not (0 <= h_e <= 23):
                    self._mark_invalid(self.ent_hour_end)
                    hours_ok = False
                if not hours_ok:
                    errors.append(self._t("err_hours_range"))
                elif h_s > h_e:
                    self._mark_invalid(self.ent_hour_start, self.ent_hour_end)
                    errors.append(self._t("err_hours_order"))
                else:
                    hour_start, hour_end = h_s, h_e
            else:
                c_dt = None
                m_dt = None
                try:
                    c_dt = parse_local_dt(man_created)
                except ValueError as e:
                    self._mark_invalid(self.ent_man_created)
                    msg = self._t("err_year_range") if "1980-2099" in str(e) else self._t("err_created_fmt")
                    if msg not in errors:
                        errors.append(msg)
                try:
                    m_dt = parse_local_dt(man_modified)
                except ValueError as e:
                    self._mark_invalid(self.ent_man_modified)
                    msg = self._t("err_year_range") if "1980-2099" in str(e) else self._t("err_modified_fmt")
                    if msg not in errors:
                        errors.append(msg)
                if c_dt is not None and m_dt is not None and m_dt < c_dt:
                    self._mark_invalid(self.ent_man_created, self.ent_man_modified)
                    errors.append(self._t("err_dates_order"))

            if self.cfg.time_mode == "manual":
                mins = self._parse_int(self.var_man_minutes.get())
                revs = self._parse_int(self.var_man_revisions.get())
                if mins is None or mins < 0:
                    self._mark_invalid(self.ent_man_minutes)
                    errors.append(self._t("err_minutes"))
                else:
                    man_minutes = mins
                if revs is None or revs < 1:
                    self._mark_invalid(self.ent_man_revisions)
                    errors.append(self._t("err_revisions"))
                else:
                    man_revisions = revs

        if self.cfg.output_mode == "custom" and not custom_dir:
            self._mark_invalid(self.ent_custom_dir)
            errors.append(self._t("err_custom_dir"))

        if errors:
            return None, errors

        self.cfg.author = self.var_author.get().strip()
        self.cfg.sync_last_modified_by = self.var_same_lmb.get()
        self.cfg.last_modified_by = self.var_lmb.get().strip()
        self.cfg.days_ago_min = days_min
        self.cfg.days_ago_max = days_max
        self.cfg.hour_start = hour_start
        self.cfg.hour_end = hour_end
        self.cfg.modified_near_now = self.var_near_now.get()
        self.cfg.manual_created = man_created
        self.cfg.manual_modified = man_modified
        self.cfg.manual_minutes = man_minutes
        self.cfg.manual_revisions = man_revisions
        self.cfg.patch_word_rsids = self.var_rsid.get()
        self.cfg.normalize_app_tag = self.var_app_tag.get()
        self.cfg.strip_reset_dates = self.var_strip_dates.get()
        self.cfg.custom_output_dir = custom_dir
        self.cfg.sync_fs_timestamps = self.var_sync_fs.get()
        return self.cfg, []

    def _save_config_safe(self):
        """Persist only valid current values without failing on half-typed fields."""
        self.cfg.author = self.var_author.get().strip()
        self.cfg.sync_last_modified_by = self.var_same_lmb.get()
        self.cfg.last_modified_by = self.var_lmb.get().strip()
        self.cfg.modified_near_now = self.var_near_now.get()
        self.cfg.patch_word_rsids = self.var_rsid.get()
        self.cfg.normalize_app_tag = self.var_app_tag.get()
        self.cfg.strip_reset_dates = self.var_strip_dates.get()
        self.cfg.custom_output_dir = self.var_custom_dir.get().strip()
        self.cfg.sync_fs_timestamps = self.var_sync_fs.get()

        d_min = self._parse_int(self.var_days_min.get())
        d_max = self._parse_int(self.var_days_max.get())
        if d_min is not None and d_max is not None and 0 <= d_min <= d_max <= 3650:
            self.cfg.days_ago_min = d_min
            self.cfg.days_ago_max = d_max

        h_s = self._parse_int(self.var_hour_start.get())
        h_e = self._parse_int(self.var_hour_end.get())
        if h_s is not None and h_e is not None and 0 <= h_s <= h_e <= 23:
            self.cfg.hour_start = h_s
            self.cfg.hour_end = h_e

        mins = self._parse_int(self.var_man_minutes.get())
        if mins is not None and mins >= 0:
            self.cfg.manual_minutes = mins

        revs = self._parse_int(self.var_man_revisions.get())
        if revs is not None and revs >= 1:
            self.cfg.manual_revisions = revs

        self.cfg.save()

    def _log(self, msg: str, level: str | None = None):
        self.txt_log.configure(state="normal")
        tb = self.txt_log._textbox
        if level is None:
            if msg.startswith(("[OK]", "[ОК]", "[STRIPPED]", "[ОЧИЩЕНО]")):
                level = "ok"
            elif msg.startswith(("[ERROR]", "[ОШИБКА]", "[VALIDATION]", "[ПРОВЕРКА]")):
                level = "err"

        if level in ("ok", "err") and msg.startswith("[") and "]" in msg:
            end_idx = msg.index("]") + 1
            tb.insert(tk.END, msg[:end_idx], (level,))
            rest_tags = ("err_text",) if level == "err" else ()
            tb.insert(tk.END, msg[end_idx:] + "\n", rest_tags)
        elif level == "muted":
            tb.insert(tk.END, msg + "\n", ("muted",))
        else:
            tb.insert(tk.END, msg + "\n")

        self.txt_log.see(tk.END)
        self.txt_log.configure(state="disabled")

    def _on_open_folder(self):
        if not self.last_output_dir or not self.last_output_dir.exists():
            return
        try:
            if os.name == "nt":
                os.startfile(str(self.last_output_dir))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(self.last_output_dir)])
            else:
                subprocess.Popen(["xdg-open", str(self.last_output_dir)])
        except Exception as e:
            self._log(f"[ERROR] {e}", level="err")

    def _on_process(self):
        cfg, errors = self._validate_and_collect()
        if errors:
            for err in errors:
                self._log(self._t("log_val_err", msg=err), level="err")
            return

        if not self.files:
            self._log(self._t("log_no_files"), level="muted")
            return

        cfg.save()

        ok_count = 0
        err_count = 0
        for p in self.files:
            try:
                res = process_file(p, cfg)
                ok_count += 1
                self.last_output_dir = res.output.parent
                self.btn_open_folder.configure(state="normal", text_color=TEXT_MAIN)
                if res.mode == "strip":
                    self._log(self._t("log_stripped", name=p.name, out=res.output), level="ok")
                else:
                    t_part = f" | {res.total_minutes} min" if res.total_minutes is not None else ""
                    self._log(
                        self._t(
                            "log_done",
                            name=p.name,
                            out=res.output,
                            c=res.created_local,
                            m=res.modified_local,
                            r=res.revisions,
                            t=t_part,
                        ),
                        level="ok",
                    )
            except Exception as e:
                err_count += 1
                self._log(self._t("log_err", name=p.name, err=e), level="err")

        self._log(self._t("log_summary", ok=ok_count, err=err_count), level="muted")
        self._refresh_inspector()

    def _on_close(self):
        self._save_config_safe()
        self.destroy()


def run_gui(initial_files: list[Path] | None = None):
    app = OoxMetaApp(initial_files=initial_files)
    app.mainloop()
