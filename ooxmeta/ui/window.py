import ctypes
from datetime import datetime, timedelta
import os
from pathlib import Path
import subprocess
import sys

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QPoint,
    QPropertyAnimation,
    QRectF,
    Qt,
    QThread,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QIcon,
    QKeyEvent,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __app_name__, __version__
from ..config import AppConfig, BUILTIN_PRESETS, get_resource_path
from ..core import (
    DocumentMetadata,
    SUPPORTED_EXTS,
    inspect_file,
    parse_local_dt,
    preview_metadata_changes,
    process_file,
)
from ..i18n import format_short_date, tr
from .controls import (
    AnimatedSegmentedControl,
    DateLineEdit,
    InteractiveTimelineSlider,
    LuminousActionButton,
    PillButton,
    PresetBar,
    SavePresetDialog,
    SculptedComboBox,
    SculptedLineEdit,
    SurfaceCard,
    TimelineScaleBar,
    ToastOverlay,
    ToggleRow,
)
from .panels import (
    CollapsibleActivityBar,
    DropzoneCanvas,
    FileRowCard,
    InspectorPanel,
    StripPreviewPanel,
    TitleBar,
)
from .theme import (
    TEXT_MUTED,
    TEXT_SECONDARY,
    apply_windows_dwm,
    build_app_stylesheet,
    create_noise_pixmap,
    pick_mono_font,
    pick_ui_font,
    render_static_backdrop,
)


# ==============================================================================
# Background worker thread
# ==============================================================================
class ProcessWorker(QThread):
    file_started = Signal(int)
    file_succeeded = Signal(int, object, object, object)  # idx, ProcessResult, before_meta, after_meta
    file_failed = Signal(int, str)
    batch_finished = Signal(int, int)

    def __init__(self, paths: list[Path], cfg: AppConfig, parent: QWidget | None = None):
        super().__init__(parent)
        self._paths = list(paths)
        self._cfg = cfg

    def run(self) -> None:
        ok_count = 0
        err_count = 0
        for idx, path in enumerate(self._paths):
            self.file_started.emit(idx)
            try:
                try:
                    before_meta = inspect_file(path)
                except Exception:
                    before_meta = None
                res = process_file(path, self._cfg)
                try:
                    after_meta = inspect_file(res.output)
                except Exception:
                    after_meta = None
                ok_count += 1
                self.file_succeeded.emit(idx, res, before_meta, after_meta)
            except Exception as exc:
                err_count += 1
                self.file_failed.emit(idx, str(exc))
        self.batch_finished.emit(ok_count, err_count)


# ==============================================================================
# Drop overlay for non-empty queue
# ==============================================================================
class DropOverlay(QWidget):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._text = ""
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setVisible(False)

    def set_text(self, text: str) -> None:
        self._text = text
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(6, 6, -6, -6)
        painter.setBrush(QColor(11, 16, 28, 226))
        pen = QPen(QColor("#60A5FA"), 1.6)
        pen.setDashPattern([6.0, 5.0])
        painter.setPen(pen)
        painter.drawRoundedRect(rect, 12.0, 12.0)

        font = QFont(self.font())
        font.setPointSizeF(11.0)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor("#E0EEFF"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._text)
        painter.end()


# ==============================================================================
# Main Studio Window (v1.2.0)
# ==============================================================================
class MainWindow(QWidget):
    RESIZE_MARGIN = 6

    def __init__(self, ui_font: str, mono_font: str, initial_files: list[Path] | None = None):
        super().__init__()
        self._ui_font = ui_font
        self._mono_font = mono_font
        self.cfg = AppConfig.load()

        self.files: list[Path] = []
        self.row_widgets: list[FileRowCard] = []
        # In-memory metadata cache for instant zero-I/O live preview
        self.source_meta_cache: dict[Path, DocumentMetadata] = {}
        # Maps resolved source Path -> (before_meta, after_meta, output_path)
        self.diff_cache: dict[Path, tuple[DocumentMetadata | None, DocumentMetadata | None, Path]] = {}
        self._showing_applied_diff = False

        self.selected_path: Path | None = None
        self.last_output_dir: Path | None = None
        self._worker: ProcessWorker | None = None
        self._dwm_applied = False
        self._fade_in_done = False
        self._syncing_dates = False
        self._more_fields_open = False

        self._noise_pm = create_noise_pixmap(192)
        self._backdrop_pm: QPixmap | None = None
        self._validated_inputs: list[SculptedLineEdit] = []
        self._mode_fade_anim: QPropertyAnimation | None = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Window
            | Qt.WindowType.WindowMinMaxButtonsHint
        )
        self.setWindowTitle(f"{__app_name__} {__version__}")
        self.resize(1140, 810)
        self.setMinimumSize(980, 710)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setWindowOpacity(0.0)

        self._build_ui()
        self._load_config_to_ui()
        self._apply_language()
        self._sync_visibility(animate_mode=False)
        self._sync_timeline_from_inputs()
        self._connect_live_preview_signals()

        if initial_files:
            self.add_files(initial_files)

        self.activity_bar.append_entry(self._t("log_ready"), level="muted")

        self._dot_reset_timer = QTimer(self)
        self._dot_reset_timer.setSingleShot(True)
        self._dot_reset_timer.timeout.connect(lambda: self.titlebar.set_status_state("ready"))

        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def _t(self, key: str, **kwargs) -> str:
        return tr(self.cfg.language, key, **kwargs)

    # ------------------------------------------------------------------
    # Window lifecycle, cached backdrop & frameless edge resize
    # ------------------------------------------------------------------
    def _rebuild_backdrop(self) -> None:
        dpr = float(self.devicePixelRatioF() or 1.0)
        self._backdrop_pm = render_static_backdrop(self.width(), self.height(), self._noise_pm, dpr=dpr)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._dwm_applied:
            self._dwm_applied = True
            try:
                apply_windows_dwm(int(self.winId()))
            except Exception:
                pass
        if self._backdrop_pm is None:
            self._rebuild_backdrop()
        if not self._fade_in_done:
            self._fade_in_done = True
            self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
            self._fade_anim.setDuration(190)
            self._fade_anim.setStartValue(0.0)
            self._fade_anim.setEndValue(1.0)
            self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._fade_anim.start()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._rebuild_backdrop()
        if hasattr(self, "drop_overlay") and hasattr(self, "queue_card"):
            self.drop_overlay.setGeometry(self.queue_card.rect())

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        if self._backdrop_pm is not None:
            painter.drawPixmap(0, 0, self._backdrop_pm)
        if not self.isMaximized():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(255, 255, 255, 22), 1.0))
            painter.drawRect(QRectF(0.5, 0.5, float(self.width()) - 1.0, float(self.height()) - 1.0))
        painter.end()

    def _detect_resize_edges(self, local_pos: QPoint) -> Qt.Edge | None:
        if self.isMaximized():
            return None
        m = self.RESIZE_MARGIN
        w, h = self.width(), self.height()
        edges: Qt.Edge | None = None
        if local_pos.x() <= m:
            edges = Qt.Edge.LeftEdge
        elif local_pos.x() >= w - m:
            edges = Qt.Edge.RightEdge
        if local_pos.y() <= m:
            edges = (edges | Qt.Edge.TopEdge) if edges is not None else Qt.Edge.TopEdge
        elif local_pos.y() >= h - m:
            edges = (edges | Qt.Edge.BottomEdge) if edges is not None else Qt.Edge.BottomEdge
        return edges

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.MouseMove and self.isVisible():
            if watched is self or (isinstance(watched, QWidget) and watched.window() is self):
                local = self.mapFromGlobal(QCursor.pos())
                edges = self._detect_resize_edges(local)
                if edges == (Qt.Edge.LeftEdge | Qt.Edge.TopEdge) or edges == (Qt.Edge.RightEdge | Qt.Edge.BottomEdge):
                    self.setCursor(Qt.CursorShape.SizeFDiagCursor)
                elif edges == (Qt.Edge.RightEdge | Qt.Edge.TopEdge) or edges == (Qt.Edge.LeftEdge | Qt.Edge.BottomEdge):
                    self.setCursor(Qt.CursorShape.SizeBDiagCursor)
                elif edges in (Qt.Edge.LeftEdge, Qt.Edge.RightEdge):
                    self.setCursor(Qt.CursorShape.SizeHorCursor)
                elif edges in (Qt.Edge.TopEdge, Qt.Edge.BottomEdge):
                    self.setCursor(Qt.CursorShape.SizeVerCursor)
                else:
                    if self.cursor().shape() in (
                        Qt.CursorShape.SizeFDiagCursor,
                        Qt.CursorShape.SizeBDiagCursor,
                        Qt.CursorShape.SizeHorCursor,
                        Qt.CursorShape.SizeVerCursor,
                    ):
                        self.unsetCursor()
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            edges = self._detect_resize_edges(event.position().toPoint())
            if edges is not None:
                handle = self.windowHandle()
                if handle is not None and hasattr(handle, "startSystemResize"):
                    handle.startSystemResize(edges)
                    event.accept()
                    return
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Delete and self.selected_path is not None:
            focus_w = QApplication.focusWidget()
            if not isinstance(focus_w, SculptedLineEdit):
                self._remove_file(self.selected_path)
                event.accept()
                return
        elif event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down) and self.files:
            focus_w = QApplication.focusWidget()
            if not isinstance(focus_w, (SculptedLineEdit, SculptedComboBox)):
                idx = self.files.index(self.selected_path) if self.selected_path in self.files else 0
                delta = -1 if event.key() == Qt.Key.Key_Up else 1
                new_idx = max(0, min(len(self.files) - 1, idx + delta))
                self._select_file(self.files[new_idx])
                event.accept()
                return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------
    # Window-wide drag-and-drop
    # ------------------------------------------------------------------
    def _extract_valid_drop_paths(self, event) -> list[Path]:
        if not event.mimeData().hasUrls():
            return []
        out = []
        for u in event.mimeData().urls():
            if u.isLocalFile():
                p = Path(u.toLocalFile())
                if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS:
                    out.append(p)
        return out

    def dragEnterEvent(self, event) -> None:
        if self._extract_valid_drop_paths(event):
            event.acceptProposedAction()
            if self.files:
                self.drop_overlay.setGeometry(self.queue_card.rect())
                self.drop_overlay.raise_()
                self.drop_overlay.setVisible(True)
        else:
            event.ignore()

    def dragLeaveEvent(self, _event) -> None:
        self.drop_overlay.setVisible(False)

    def dropEvent(self, event) -> None:
        self.drop_overlay.setVisible(False)
        valid = self._extract_valid_drop_paths(event)
        if valid:
            event.acceptProposedAction()
            self.add_files(valid)

    # ------------------------------------------------------------------
    # Build UI architecture
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.titlebar = TitleBar(__app_name__, __version__, self)
        self.titlebar.minimize_clicked.connect(self.showMinimized)
        self.titlebar.maximize_clicked.connect(self._toggle_maximize)
        self.titlebar.close_clicked.connect(self.close)
        self.titlebar.seg_mode.changed.connect(self._on_mode_change)
        self.titlebar.seg_lang.changed.connect(self._on_lang_change)
        outer.addWidget(self.titlebar)

        body = QWidget()
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(16, 10, 16, 12)
        body_lay.setSpacing(10)
        outer.addWidget(body, 1)

        workspace = QHBoxLayout()
        workspace.setSpacing(14)
        body_lay.addLayout(workspace, 1)

        left_col = self._build_left_column()
        right_col = self._build_right_column()
        workspace.addLayout(left_col, 46)
        workspace.addLayout(right_col, 54)

        self.activity_bar = CollapsibleActivityBar(self._mono_font)
        self.activity_bar.open_folder_clicked.connect(self._on_open_folder)
        body_lay.addWidget(self.activity_bar, 0)

        self.toast = ToastOverlay(self)

    def _build_left_column(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(10)

        # 1. File Queue Card
        self.queue_card = SurfaceCard(radius=13)
        q_lay = QVBoxLayout(self.queue_card)
        q_lay.setContentsMargins(14, 11, 14, 12)
        q_lay.setSpacing(9)

        q_hdr = QHBoxLayout()
        q_hdr.setSpacing(8)
        self.lbl_files_hdr = QLabel("FILES")
        self.lbl_files_hdr.setStyleSheet(
            f"color: {TEXT_MUTED}; font-size: 10px; font-weight: 700; letter-spacing: 1.1px;"
        )
        q_hdr.addWidget(self.lbl_files_hdr)

        self.lbl_count_pill = QLabel("0")
        self.lbl_count_pill.setStyleSheet(
            "background-color: rgba(255, 255, 255, 0.06); color: #9CA3AF; "
            "border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 5px; "
            "padding: 1px 6px; font-size: 10px; font-weight: 700;"
        )
        q_hdr.addWidget(self.lbl_count_pill)
        q_hdr.addStretch(1)

        self.btn_add = PillButton("", icon_name="plus", variant="accent_soft", height=26)
        self.btn_add.clicked.connect(self._on_add_files)
        q_hdr.addWidget(self.btn_add)

        self.btn_clear = PillButton("", icon_name="trash", variant="ghost", height=26)
        self.btn_clear.clicked.connect(self._on_clear_files)
        self.btn_clear.setEnabled(False)
        q_hdr.addWidget(self.btn_clear)
        q_lay.addLayout(q_hdr)

        self.queue_stack = QStackedWidget()
        q_lay.addWidget(self.queue_stack, 1)

        self.dropzone = DropzoneCanvas()
        self.dropzone.clicked.connect(self._on_add_files)
        self.dropzone.files_dropped.connect(self.add_files)
        self.queue_stack.addWidget(self.dropzone)

        self.queue_scroll = QScrollArea()
        self.queue_scroll.setWidgetResizable(True)
        self.queue_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.queue_list_host = QWidget()
        self.queue_list_layout = QVBoxLayout(self.queue_list_host)
        self.queue_list_layout.setContentsMargins(0, 0, 4, 0)
        self.queue_list_layout.setSpacing(6)
        self.queue_list_layout.addStretch(1)
        self.queue_scroll.setWidget(self.queue_list_host)
        self.queue_stack.addWidget(self.queue_scroll)

        self.drop_overlay = DropOverlay(self.queue_card)
        col.addWidget(self.queue_card, 48)

        # 2. Metadata Inspector Panel (Real-Time Live Preview + Applied Diff)
        self.inspector = InspectorPanel(self._mono_font)
        self.inspector.value_copied.connect(self._on_value_copied)
        col.addWidget(self.inspector, 52)

        return col

    def _make_section_header(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(
            f"color: {TEXT_MUTED}; font-size: 9.6px; font-weight: 700; letter-spacing: 1.1px;"
        )
        return lbl

    def _make_field_label(self, text: str = "") -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 10.6px; font-weight: 500;")
        return lbl

    def _make_validated_input(self, mono: bool = False, height: int = 28) -> SculptedLineEdit:
        inp = SculptedLineEdit(mono=mono, height=height)
        self._validated_inputs.append(inp)
        return inp

    def _build_right_column(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(8)

        # Presets Bar
        self.preset_bar = PresetBar()
        self.preset_bar.preset_selected.connect(self._on_preset_selected)
        self.preset_bar.preset_save_requested.connect(self._on_preset_save_requested)
        self.preset_bar.preset_delete_requested.connect(self._on_preset_delete_requested)
        col.addWidget(self.preset_bar, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        host = QWidget()
        h_lay = QVBoxLayout(host)
        h_lay.setContentsMargins(0, 0, 2, 0)
        h_lay.setSpacing(8)

        self.mode_stack = QStackedWidget()
        self.mode_stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        h_lay.addWidget(self.mode_stack)

        # ---- PAGE 0: EDIT MODE ----
        edit_page = QWidget()
        e_lay = QVBoxLayout(edit_page)
        e_lay.setContentsMargins(0, 0, 0, 0)
        e_lay.setSpacing(8)

        # Card 1: Identity + Collapsible More Fields
        card_id = SurfaceCard(radius=13)
        id_lay = QVBoxLayout(card_id)
        id_lay.setContentsMargins(14, 9, 14, 8)
        id_lay.setSpacing(4)

        id_hdr = QHBoxLayout()
        self.lbl_sec_id = self._make_section_header("IDENTITY")
        id_hdr.addWidget(self.lbl_sec_id)
        id_hdr.addStretch(1)
        self.btn_more_fields = PillButton("", icon_name="chevron_down", variant="ghost", height=21)
        self.btn_more_fields.clicked.connect(self._toggle_more_fields)
        id_hdr.addWidget(self.btn_more_fields)
        id_lay.addLayout(id_hdr)

        self.lbl_author = self._make_field_label()
        self.ent_author = SculptedLineEdit(height=28)
        id_lay.addWidget(self.lbl_author)
        id_lay.addWidget(self.ent_author)

        self.toggle_same_lmb = ToggleRow("", checked=True)
        self.toggle_same_lmb.toggled.connect(lambda _v: self._on_ui_setting_changed(sync_vis=True))
        id_lay.addWidget(self.toggle_same_lmb)

        self.box_lmb = QWidget()
        lmb_lay = QVBoxLayout(self.box_lmb)
        lmb_lay.setContentsMargins(0, 1, 0, 0)
        lmb_lay.setSpacing(2)
        self.lbl_lmb = self._make_field_label()
        self.ent_lmb = SculptedLineEdit(height=28)
        lmb_lay.addWidget(self.lbl_lmb)
        lmb_lay.addWidget(self.ent_lmb)
        id_lay.addWidget(self.box_lmb)

        # Expandable "More fields"
        self.box_more_fields = QWidget()
        mf_lay = QVBoxLayout(self.box_more_fields)
        mf_lay.setContentsMargins(0, 3, 0, 0)
        mf_lay.setSpacing(4)

        mf_sep = QFrame()
        mf_sep.setFixedHeight(1)
        mf_sep.setStyleSheet("background-color: rgba(255, 255, 255, 0.06);")
        mf_lay.addWidget(mf_sep)

        mf_grid = QGridLayout()
        mf_grid.setContentsMargins(0, 2, 0, 0)
        mf_grid.setHorizontalSpacing(10)
        mf_grid.setVerticalSpacing(2)
        mf_grid.setColumnStretch(0, 1)
        mf_grid.setColumnStretch(1, 1)
        self.lbl_title = self._make_field_label()
        self.lbl_company_in = self._make_field_label()
        self.ent_title = SculptedLineEdit(height=27)
        self.ent_company = SculptedLineEdit(height=27)
        mf_grid.addWidget(self.lbl_title, 0, 0)
        mf_grid.addWidget(self.lbl_company_in, 0, 1)
        mf_grid.addWidget(self.ent_title, 1, 0)
        mf_grid.addWidget(self.ent_company, 1, 1)
        mf_lay.addLayout(mf_grid)

        self.toggle_clear_printed = ToggleRow("", checked=True)
        mf_lay.addWidget(self.toggle_clear_printed)
        self.box_more_fields.setVisible(False)
        id_lay.addWidget(self.box_more_fields)

        e_lay.addWidget(card_id)

        # Card 2: Timestamps (Random / Manual / Keep + Keep Original Created + Multi-Scale Slider)
        card_dates = SurfaceCard(radius=13)
        d_lay = QVBoxLayout(card_dates)
        d_lay.setContentsMargins(14, 9, 14, 9)
        d_lay.setSpacing(6)

        d_hdr = QHBoxLayout()
        self.lbl_sec_dates = self._make_section_header("TIMESTAMPS")
        d_hdr.addWidget(self.lbl_sec_dates)
        d_hdr.addStretch(1)
        self.seg_date_mode = AnimatedSegmentedControl(
            [("random", "Random"), ("manual", "Manual"), ("keep", "Keep")],
            variant="accent",
            height=25,
            font_size=8.3,
        )
        self.seg_date_mode.setFixedWidth(232)
        self.seg_date_mode.changed.connect(self._on_date_mode_change)
        d_hdr.addWidget(self.seg_date_mode)
        d_lay.addLayout(d_hdr)

        # Keep-all-dates info banner
        self.lbl_date_keep_desc = QLabel("")
        self.lbl_date_keep_desc.setWordWrap(True)
        self.lbl_date_keep_desc.setStyleSheet(
            "background-color: rgba(255, 255, 255, 0.035); color: #9CA3AF; "
            "border: 1px solid rgba(255, 255, 255, 0.07); border-radius: 8px; "
            "padding: 8px 10px; font-size: 11.2px;"
        )
        d_lay.addWidget(self.lbl_date_keep_desc)

        # Toggle: Keep original Created date (works in Random and Manual modes!)
        self.toggle_keep_created = ToggleRow("", checked=False)
        self.toggle_keep_created.toggled.connect(self._on_keep_created_toggled)
        d_lay.addWidget(self.toggle_keep_created)

        # Random sub-panel
        self.box_date_rand = QWidget()
        dr_lay = QVBoxLayout(self.box_date_rand)
        dr_lay.setContentsMargins(0, 0, 0, 0)
        dr_lay.setSpacing(5)

        dr_grid = QGridLayout()
        dr_grid.setContentsMargins(0, 0, 0, 0)
        dr_grid.setHorizontalSpacing(12)
        dr_grid.setVerticalSpacing(2)
        dr_grid.setColumnStretch(0, 1)
        dr_grid.setColumnStretch(1, 1)

        self.lbl_days_ago = self._make_field_label()
        self.lbl_hours = self._make_field_label()
        dr_grid.addWidget(self.lbl_days_ago, 0, 0)
        dr_grid.addWidget(self.lbl_hours, 0, 1)

        days_pair = QHBoxLayout()
        days_pair.setSpacing(5)
        self.ent_days_min = self._make_validated_input(mono=True, height=27)
        self.ent_days_max = self._make_validated_input(mono=True, height=27)
        dash1 = QLabel("\u2013")
        dash1.setStyleSheet(f"color: {TEXT_MUTED}; font-weight: 600;")
        days_pair.addWidget(self.ent_days_min)
        days_pair.addWidget(dash1)
        days_pair.addWidget(self.ent_days_max)
        dr_grid.addLayout(days_pair, 1, 0)

        hours_pair = QHBoxLayout()
        hours_pair.setSpacing(5)
        self.ent_hour_start = self._make_validated_input(mono=True, height=27)
        self.ent_hour_end = self._make_validated_input(mono=True, height=27)
        dash2 = QLabel("\u2013")
        dash2.setStyleSheet(f"color: {TEXT_MUTED}; font-weight: 600;")
        hours_pair.addWidget(self.ent_hour_start)
        hours_pair.addWidget(dash2)
        hours_pair.addWidget(self.ent_hour_end)
        dr_grid.addLayout(hours_pair, 1, 1)

        dr_lay.addLayout(dr_grid)
        self.toggle_near_now = ToggleRow("", checked=True)
        dr_lay.addWidget(self.toggle_near_now)
        d_lay.addWidget(self.box_date_rand)

        # Manual sub-panel with mini-calendar popups
        self.box_date_man = QWidget()
        dm_grid = QGridLayout(self.box_date_man)
        dm_grid.setContentsMargins(0, 0, 0, 0)
        dm_grid.setHorizontalSpacing(10)
        dm_grid.setVerticalSpacing(2)
        dm_grid.setColumnStretch(0, 1)
        dm_grid.setColumnStretch(1, 1)

        self.lbl_man_created = self._make_field_label()
        self.lbl_man_modified = self._make_field_label()
        self.ent_man_created = DateLineEdit(height=28)
        self.ent_man_modified = DateLineEdit(height=28)
        self._validated_inputs.extend([self.ent_man_created, self.ent_man_modified])
        dm_grid.addWidget(self.lbl_man_created, 0, 0)
        dm_grid.addWidget(self.lbl_man_modified, 0, 1)
        dm_grid.addWidget(self.ent_man_created, 1, 0)
        dm_grid.addWidget(self.ent_man_modified, 1, 1)
        d_lay.addWidget(self.box_date_man)

        # Multi-scale timeline container (Scale bar 7d/30d/1y/5y + Draggable Slider)
        self.box_timeline = QWidget()
        tl_lay = QVBoxLayout(self.box_timeline)
        tl_lay.setContentsMargins(0, 2, 0, 0)
        tl_lay.setSpacing(4)

        self.scale_bar = TimelineScaleBar()
        self.scale_bar.scale_changed.connect(self._on_scale_changed)
        tl_lay.addWidget(self.scale_bar)

        self.timeline_slider = InteractiveTimelineSlider(self._mono_font)
        self.timeline_slider.random_range_changed.connect(self._on_slider_random_changed)
        self.timeline_slider.manual_dates_changed.connect(self._on_slider_manual_changed)
        self.timeline_slider.scale_auto_changed.connect(self.scale_bar.set_scale)
        tl_lay.addWidget(self.timeline_slider)
        d_lay.addWidget(self.box_timeline)

        e_lay.addWidget(card_dates)

        # Card 3: Edit History
        card_effort = SurfaceCard(radius=13)
        ef_lay = QVBoxLayout(card_effort)
        ef_lay.setContentsMargins(14, 9, 14, 8)
        ef_lay.setSpacing(4)

        ef_hdr = QHBoxLayout()
        self.lbl_sec_effort = self._make_section_header("EDIT HISTORY")
        ef_hdr.addWidget(self.lbl_sec_effort)
        ef_hdr.addStretch(1)
        self.seg_time_mode = AnimatedSegmentedControl(
            [("auto", "Auto"), ("manual", "Manual")],
            variant="accent",
            height=25,
            font_size=8.4,
        )
        self.seg_time_mode.setFixedWidth(160)
        self.seg_time_mode.changed.connect(self._on_time_mode_change)
        ef_hdr.addWidget(self.seg_time_mode)
        ef_lay.addLayout(ef_hdr)

        self.box_time_man = QWidget()
        tm_grid = QGridLayout(self.box_time_man)
        tm_grid.setContentsMargins(0, 1, 0, 1)
        tm_grid.setHorizontalSpacing(10)
        tm_grid.setVerticalSpacing(2)
        tm_grid.setColumnStretch(0, 1)
        tm_grid.setColumnStretch(1, 1)

        self.lbl_minutes = self._make_field_label()
        self.lbl_revisions = self._make_field_label()
        self.ent_man_minutes = self._make_validated_input(mono=True, height=27)
        self.ent_man_revisions = self._make_validated_input(mono=True, height=27)
        tm_grid.addWidget(self.lbl_minutes, 0, 0)
        tm_grid.addWidget(self.lbl_revisions, 0, 1)
        tm_grid.addWidget(self.ent_man_minutes, 1, 0)
        tm_grid.addWidget(self.ent_man_revisions, 1, 1)
        ef_lay.addWidget(self.box_time_man)

        self.toggle_rsid = ToggleRow("", checked=True)
        self.toggle_app_tag = ToggleRow("", checked=True)
        ef_lay.addWidget(self.toggle_rsid)
        ef_lay.addWidget(self.toggle_app_tag)

        e_lay.addWidget(card_effort)
        self.mode_stack.addWidget(edit_page)

        # ---- PAGE 1: STRIP MODE ----
        self.strip_panel = StripPreviewPanel()
        self.mode_stack.addWidget(self.strip_panel)

        # ---- CARD 4: OUTPUT (ALWAYS VISIBLE) ----
        card_out = SurfaceCard(radius=13)
        o_lay = QVBoxLayout(card_out)
        o_lay.setContentsMargins(14, 9, 14, 8)
        o_lay.setSpacing(5)

        o_hdr = QHBoxLayout()
        self.lbl_sec_out = self._make_section_header("OUTPUT")
        o_hdr.addWidget(self.lbl_sec_out)
        o_hdr.addStretch(1)
        self.lbl_dest = self._make_field_label()
        o_hdr.addWidget(self.lbl_dest)
        o_lay.addLayout(o_hdr)

        self.cmb_output = SculptedComboBox(height=28)
        self.cmb_output.currentIndexChanged.connect(self._on_output_mode_change)
        o_lay.addWidget(self.cmb_output)

        self.box_custom_dir = QWidget()
        cd_lay = QHBoxLayout(self.box_custom_dir)
        cd_lay.setContentsMargins(0, 0, 0, 0)
        cd_lay.setSpacing(7)
        self.ent_custom_dir = self._make_validated_input(mono=False, height=27)
        self.btn_browse = PillButton("", icon_name="folder", variant="secondary", height=27)
        self.btn_browse.clicked.connect(self._on_browse_dir)
        cd_lay.addWidget(self.ent_custom_dir, 1)
        cd_lay.addWidget(self.btn_browse, 0)
        o_lay.addWidget(self.box_custom_dir)

        self.toggle_sync_fs = ToggleRow("", checked=True)
        o_lay.addWidget(self.toggle_sync_fs)

        h_lay.addWidget(card_out)
        h_lay.addStretch(1)

        scroll.setWidget(host)
        col.addWidget(scroll, 1)

        self.btn_process = LuminousActionButton("")
        self.btn_process.setEnabled(False)
        self.btn_process.clicked.connect(self._on_process)
        col.addWidget(self.btn_process, 0)

        return col

    def _connect_live_preview_signals(self) -> None:
        # Every input & toggle drives real-time live preview in InspectorPanel
        for inp in (
            self.ent_author,
            self.ent_lmb,
            self.ent_title,
            self.ent_company,
            self.ent_man_minutes,
            self.ent_man_revisions,
        ):
            inp.textChanged.connect(lambda _t: self._on_ui_setting_changed())

        for date_inp in (
            self.ent_days_min,
            self.ent_days_max,
            self.ent_hour_start,
            self.ent_hour_end,
            self.ent_man_created,
            self.ent_man_modified,
        ):
            date_inp.textChanged.connect(lambda _t: self._on_date_input_changed())

        for tgl in (
            self.toggle_near_now,
            self.toggle_rsid,
            self.toggle_app_tag,
            self.toggle_clear_printed,
            self.toggle_sync_fs,
            self.strip_panel.toggle_reset_dates,
        ):
            tgl.toggled.connect(lambda _v: self._on_ui_setting_changed())

    def _on_ui_setting_changed(self, sync_vis: bool = False) -> None:
        if self._syncing_dates:
            return
        self._showing_applied_diff = False
        self._mark_custom_modified()
        if sync_vis:
            self._sync_visibility(animate_mode=False)
        else:
            self._sync_timeline_from_inputs()
        self._refresh_inspector()

    def _on_date_input_changed(self) -> None:
        if self._syncing_dates:
            return
        self._showing_applied_diff = False
        self._mark_custom_modified()
        self._sync_timeline_from_inputs()
        self._refresh_inspector()

    # ------------------------------------------------------------------
    # State loading, i18n & live preview snapshot
    # ------------------------------------------------------------------
    def _load_config_to_ui(self) -> None:
        self._syncing_dates = True
        try:
            now = datetime.now()
            default_created = self.cfg.manual_created or (now - timedelta(days=3)).strftime("%Y-%m-%d 15:20")
            default_modified = self.cfg.manual_modified or (now - timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M")

            self.titlebar.seg_mode.set_current_key(self.cfg.mode, animate=False)
            self.titlebar.seg_lang.set_current_key(self.cfg.language, animate=False)

            self.ent_author.setText(self.cfg.author)
            self.toggle_same_lmb.setChecked(self.cfg.sync_last_modified_by)
            self.ent_lmb.setText(self.cfg.last_modified_by)
            self.ent_title.setText(self.cfg.title)
            self.ent_company.setText(self.cfg.company)
            self.toggle_clear_printed.setChecked(self.cfg.clear_last_printed)

            self.seg_date_mode.set_current_key(self.cfg.date_mode, animate=False)
            self.toggle_keep_created.setChecked(self.cfg.keep_original_created)
            self.ent_days_min.setText(str(self.cfg.days_ago_min))
            self.ent_days_max.setText(str(self.cfg.days_ago_max))
            self.ent_hour_start.setText(str(self.cfg.hour_start))
            self.ent_hour_end.setText(str(self.cfg.hour_end))
            self.toggle_near_now.setChecked(self.cfg.modified_near_now)
            self.ent_man_created.setText(default_created)
            self.ent_man_modified.setText(default_modified)

            self.seg_time_mode.set_current_key(self.cfg.time_mode, animate=False)
            self.ent_man_minutes.setText(str(self.cfg.manual_minutes))
            self.ent_man_revisions.setText(str(self.cfg.manual_revisions))
            self.toggle_rsid.setChecked(self.cfg.patch_word_rsids)
            self.toggle_app_tag.setChecked(self.cfg.normalize_app_tag)

            self.strip_panel.toggle_reset_dates.setChecked(self.cfg.strip_reset_dates)

            self.ent_custom_dir.setText(self.cfg.custom_output_dir)
            self.toggle_sync_fs.setChecked(self.cfg.sync_fs_timestamps)

            keys = self._output_keys()
            idx = keys.index(self.cfg.output_mode) if self.cfg.output_mode in keys else 0
            self.cmb_output.blockSignals(True)
            if self.cmb_output.count() > idx:
                self.cmb_output.setCurrentIndex(idx)
            self.cmb_output.blockSignals(False)
        finally:
            self._syncing_dates = False

    def _build_preview_config(self) -> AppConfig:
        """Build a non-throwing AppConfig snapshot from live UI controls for real-time preview."""
        d_min = self._parse_int(self.ent_days_min.text())
        d_max = self._parse_int(self.ent_days_max.text())
        h_s = self._parse_int(self.ent_hour_start.text())
        h_e = self._parse_int(self.ent_hour_end.text())
        mins = self._parse_int(self.ent_man_minutes.text())
        revs = self._parse_int(self.ent_man_revisions.text())

        return AppConfig(
            language=self.cfg.language,
            mode=self.cfg.mode,
            author=self.ent_author.text().strip(),
            sync_last_modified_by=self.toggle_same_lmb.isChecked(),
            last_modified_by=self.ent_lmb.text().strip(),
            title=self.ent_title.text().strip(),
            company=self.ent_company.text().strip(),
            clear_last_printed=self.toggle_clear_printed.isChecked(),
            date_mode=self.cfg.date_mode,
            keep_original_created=self.toggle_keep_created.isChecked(),
            days_ago_min=max(0, d_min) if d_min is not None else self.cfg.days_ago_min,
            days_ago_max=max(0, d_max) if d_max is not None else self.cfg.days_ago_max,
            hour_start=max(0, min(23, h_s)) if h_s is not None else self.cfg.hour_start,
            hour_end=max(0, min(23, h_e)) if h_e is not None else self.cfg.hour_end,
            modified_near_now=self.toggle_near_now.isChecked(),
            manual_created=self.ent_man_created.text().strip(),
            manual_modified=self.ent_man_modified.text().strip(),
            time_mode=self.cfg.time_mode,
            manual_minutes=max(0, mins) if mins is not None else self.cfg.manual_minutes,
            manual_revisions=max(1, revs) if revs is not None else self.cfg.manual_revisions,
            patch_word_rsids=self.toggle_rsid.isChecked(),
            normalize_app_tag=self.toggle_app_tag.isChecked(),
            strip_reset_dates=self.strip_panel.toggle_reset_dates.isChecked(),
            output_mode=self.cfg.output_mode,
            custom_output_dir=self.ent_custom_dir.text().strip(),
            sync_fs_timestamps=self.toggle_sync_fs.isChecked(),
        )

    def _output_keys(self) -> list[str]:
        return ["desktop", "alongside", "custom", "overwrite"]

    def _apply_language(self) -> None:
        lang = self.cfg.language
        self.titlebar.seg_mode.set_labels([self._t("mode_edit"), self._t("mode_strip")])

        self.lbl_files_hdr.setText(self._t("files_header"))
        self.btn_add.setText(self._t("btn_add"))
        self.btn_clear.setText(self._t("btn_clear"))
        self.dropzone.set_texts(self._t("drop_title"), self._t("drop_subtitle"))
        self.drop_overlay.set_text(self._t("drop_overlay"))

        self.inspector.set_language(lang)
        self.strip_panel.set_language(lang)
        self.activity_bar.set_language(lang)
        self.scale_bar.set_language(lang)
        self.timeline_slider.set_language(lang)
        self.ent_man_created.set_language(lang)
        self.ent_man_modified.set_language(lang)
        self.preset_bar.rebuild(lang, list(self.cfg.custom_presets.keys()), self.cfg.active_preset)

        self.lbl_sec_id.setText(self._t("sec_identity"))
        self.btn_more_fields.setText(self._t("btn_more_fields"))
        self.lbl_author.setText(self._t("lbl_author"))
        self.ent_author.setPlaceholderText(self._t("ph_author"))
        self.toggle_same_lmb.setText(self._t("chk_same_lmb"))
        self.lbl_lmb.setText(self._t("lbl_lmb_input"))
        self.lbl_title.setText(self._t("lbl_title"))
        self.ent_title.setPlaceholderText(self._t("ph_title"))
        self.lbl_company_in.setText(self._t("lbl_company_in"))
        self.ent_company.setPlaceholderText(self._t("ph_company"))
        self.toggle_clear_printed.setText(self._t("chk_clear_printed"))

        self.lbl_sec_dates.setText(self._t("sec_dates"))
        self.seg_date_mode.set_labels([self._t("date_random"), self._t("date_manual"), self._t("date_keep")])
        self.lbl_date_keep_desc.setText(self._t("date_keep_desc"))
        self.toggle_keep_created.setText(self._t("chk_keep_created"))
        self.lbl_days_ago.setText(self._t("lbl_days_ago"))
        self.lbl_hours.setText(self._t("lbl_hours"))
        self.toggle_near_now.setText(self._t("chk_near_now"))
        self.lbl_man_created.setText(self._t("lbl_man_created"))
        self.lbl_man_modified.setText(self._t("lbl_man_modified"))
        self.ent_man_created.setPlaceholderText(self._t("ph_original_kept"))

        self.lbl_sec_effort.setText(self._t("sec_effort"))
        self.seg_time_mode.set_labels([self._t("time_auto"), self._t("time_manual")])
        self.lbl_minutes.setText(self._t("lbl_minutes"))
        self.lbl_revisions.setText(self._t("lbl_rev_count"))
        self.toggle_rsid.setText(self._t("chk_rsid"))
        self.toggle_app_tag.setText(self._t("chk_app_tag"))

        self.lbl_sec_out.setText(self._t("sec_output"))
        self.lbl_dest.setText(self._t("lbl_destination"))
        self.cmb_output.blockSignals(True)
        self.cmb_output.clear()
        out_map = [
            ("desktop", self._t("out_desktop")),
            ("alongside", self._t("out_alongside")),
            ("custom", self._t("out_custom")),
            ("overwrite", self._t("out_overwrite")),
        ]
        for key, label in out_map:
            self.cmb_output.addItem(label, key)
        idx = self._output_keys().index(self.cfg.output_mode) if self.cfg.output_mode in self._output_keys() else 0
        self.cmb_output.setCurrentIndex(idx)
        self.cmb_output.blockSignals(False)

        self.ent_custom_dir.setPlaceholderText(self._t("ph_custom_dir"))
        self.btn_browse.setText(self._t("btn_browse"))
        self.toggle_sync_fs.setText(self._t("chk_sync_fs"))

        self._update_process_btn()
        self._sync_timeline_from_inputs()
        self._refresh_inspector()

    def _selected_original_created_dt(self) -> datetime | None:
        if self.selected_path is None:
            return None
        meta = self.source_meta_cache.get(self.selected_path.resolve())
        return meta.created_dt if meta else None

    def _sync_timeline_from_inputs(self) -> None:
        if self._syncing_dates or self.cfg.date_mode == "keep":
            return
        keep_c = self.toggle_keep_created.isChecked()
        lang = self.cfg.language

        if self.cfg.date_mode == "random":
            d_min = self._parse_int(self.ent_days_min.text())
            d_max = self._parse_int(self.ent_days_max.text())
            h_s = self._parse_int(self.ent_hour_start.text())
            h_e = self._parse_int(self.ent_hour_end.text())
            self.timeline_slider.set_random_state(
                d_min, d_max, h_s, h_e, self.toggle_near_now.isChecked(), keep_created=keep_c
            )
            if keep_c:
                self.scale_bar.set_summary(
                    f"{self._t('tl_kept')} \u2192 {self._t('tl_near_now') if self.toggle_near_now.isChecked() else self._t('tl_between')}"
                )
            elif d_min is not None and d_max is not None and 0 <= d_min <= d_max <= 3650:
                now = datetime.now().astimezone()
                show_yr = d_max > 180
                dt_old = now - timedelta(days=d_max)
                dt_new = now - timedelta(days=d_min)
                if d_min == d_max:
                    s_txt = format_short_date(dt_old, lang, include_year=show_yr)
                else:
                    s_txt = f"{format_short_date(dt_old, lang, include_year=show_yr)} \u2013 {format_short_date(dt_new, lang, include_year=show_yr)}"
                self.scale_bar.set_summary(s_txt)
            else:
                self.scale_bar.set_summary(self._t("tl_invalid"))
        else:
            c_dt = self._selected_original_created_dt() if keep_c else None
            if not keep_c:
                try:
                    c_dt = parse_local_dt(self.ent_man_created.text())
                except ValueError:
                    c_dt = None
            m_dt = None
            try:
                m_dt = parse_local_dt(self.ent_man_modified.text())
            except ValueError:
                pass
            self.timeline_slider.set_manual_state(c_dt, m_dt, keep_created=keep_c)
            if m_dt is not None and (keep_c or c_dt is not None):
                if c_dt is not None and m_dt >= c_dt:
                    delta = m_dt - c_dt
                    days = delta.days
                    hrs = delta.seconds // 3600
                    span = (
                        f"\u0394 {days}\u0434 {hrs}\u0447" if lang == "ru" else f"\u0394 {days}d {hrs}h"
                    )
                    self.scale_bar.set_summary(span)
                else:
                    self.scale_bar.set_summary(format_short_date(m_dt, lang, include_time=True))
            else:
                self.scale_bar.set_summary(self._t("tl_invalid"))

    def _on_scale_changed(self, scale_key: str) -> None:
        self.timeline_slider.set_scale(scale_key)

    def _on_slider_random_changed(self, d_min: int, d_max: int) -> None:
        self._syncing_dates = True
        try:
            self.ent_days_min.setText(str(d_min))
            self.ent_days_max.setText(str(d_max))
            self.ent_days_min.set_invalid(False)
            self.ent_days_max.set_invalid(False)
        finally:
            self._syncing_dates = False
        self._showing_applied_diff = False
        self._mark_custom_modified()
        self._sync_timeline_from_inputs()
        self._refresh_inspector()

    def _on_slider_manual_changed(self, created_dt: datetime, modified_dt: datetime) -> None:
        self._syncing_dates = True
        try:
            if not self.toggle_keep_created.isChecked():
                self.ent_man_created.setText(created_dt.strftime("%Y-%m-%d %H:%M"))
                self.ent_man_created.set_invalid(False)
            self.ent_man_modified.setText(modified_dt.strftime("%Y-%m-%d %H:%M"))
            self.ent_man_modified.set_invalid(False)
        finally:
            self._syncing_dates = False
        self._showing_applied_diff = False
        self._mark_custom_modified()
        self._sync_timeline_from_inputs()
        self._refresh_inspector()

    def _on_keep_created_toggled(self, checked: bool) -> None:
        self.cfg.keep_original_created = checked
        self._showing_applied_diff = False
        self._mark_custom_modified()
        self._sync_visibility(animate_mode=False)
        self._refresh_inspector()

    def _mark_custom_modified(self) -> None:
        if self.cfg.active_preset:
            self.cfg.active_preset = ""
            self.preset_bar.set_active("")

    def _on_preset_selected(self, key: str) -> None:
        if key in BUILTIN_PRESETS:
            self.cfg.apply_preset_dict(BUILTIN_PRESETS[key])
            display_name = self._t(f"preset_{key}")
        elif key.startswith("custom:"):
            cname = key[len("custom:") :]
            data = self.cfg.custom_presets.get(cname)
            if not data:
                return
            self.cfg.apply_preset_dict(data)
            display_name = cname
        else:
            return

        self.cfg.active_preset = key
        self._showing_applied_diff = False
        self._load_config_to_ui()
        self._sync_visibility(animate_mode=True)
        self._sync_timeline_from_inputs()
        self.preset_bar.set_active(key)
        self.cfg.save()
        self._refresh_inspector()
        self.toast.show_message(self._t("toast_preset_applied", name=display_name))

    def _on_preset_save_requested(self) -> None:
        dlg = SavePresetDialog(lang=self.cfg.language, parent=self)
        if dlg.exec() == SavePresetDialog.DialogCode.Accepted:
            name = dlg.preset_name()
            self._save_config_safe()
            self.cfg.custom_presets[name] = self.cfg.to_preset_dict()
            self.cfg.active_preset = f"custom:{name}"
            self.cfg.save()
            self.preset_bar.rebuild(self.cfg.language, list(self.cfg.custom_presets.keys()), self.cfg.active_preset)
            self.toast.show_message(self._t("toast_preset_saved", name=name))

    def _on_preset_delete_requested(self, key: str) -> None:
        if not key.startswith("custom:"):
            return
        name = key[len("custom:") :]
        if name in self.cfg.custom_presets:
            del self.cfg.custom_presets[name]
            if self.cfg.active_preset == key:
                self.cfg.active_preset = ""
            self.cfg.save()
            self.preset_bar.rebuild(self.cfg.language, list(self.cfg.custom_presets.keys()), self.cfg.active_preset)
            self.toast.show_message(self._t("toast_preset_deleted", name=name))

    def _toggle_more_fields(self) -> None:
        self._more_fields_open = not self._more_fields_open
        self.box_more_fields.setVisible(self._more_fields_open)
        self.btn_more_fields.set_icon_name("chevron_up" if self._more_fields_open else "chevron_down")

    def _animate_mode_fade(self) -> None:
        if self._mode_fade_anim is not None:
            self._mode_fade_anim.stop()
        effect = QGraphicsOpacityEffect(self.mode_stack)
        effect.setOpacity(0.18)
        self.mode_stack.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(170)
        anim.setStartValue(0.18)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda: self.mode_stack.setGraphicsEffect(None))
        self._mode_fade_anim = anim
        anim.start()

    def _sync_visibility(self, animate_mode: bool = False) -> None:
        self._clear_validation()
        target_idx = 0 if self.cfg.mode == "edit" else 1
        mode_changed = self.mode_stack.currentIndex() != target_idx
        self.mode_stack.setCurrentIndex(target_idx)
        if animate_mode and mode_changed:
            self._animate_mode_fade()

        self.box_lmb.setVisible(not self.toggle_same_lmb.isChecked())

        is_keep_all = self.cfg.date_mode == "keep"
        is_random = self.cfg.date_mode == "random"
        is_manual = self.cfg.date_mode == "manual"
        keep_c = self.toggle_keep_created.isChecked()

        self.lbl_date_keep_desc.setVisible(is_keep_all)
        self.toggle_keep_created.setVisible(not is_keep_all)
        self.box_date_rand.setVisible(is_random)
        self.box_date_man.setVisible(is_manual)
        # Hide slider only when Keep-all OR (Random + Keep Created where no range needs dragging)
        self.box_timeline.setVisible((is_random and not keep_c) or is_manual)

        self.ent_days_min.setEnabled(not keep_c)
        self.ent_days_max.setEnabled(not keep_c)
        self.ent_man_created.setEnabled(not keep_c)

        self.box_time_man.setVisible(self.cfg.time_mode == "manual")
        self.box_custom_dir.setVisible(self.cfg.output_mode == "custom")
        self._sync_timeline_from_inputs()

    def _clear_validation(self) -> None:
        for inp in self._validated_inputs:
            inp.set_invalid(False)

    def _update_process_btn(self) -> None:
        n = len(self.files)
        self.lbl_count_pill.setText(str(n))
        self.btn_clear.setEnabled(n > 0 and self._worker is None)
        if self._worker is not None:
            self.btn_process.setEnabled(False)
            return
        self.btn_process.setEnabled(n > 0)
        if n == 0:
            self.btn_process.setText(self._t("btn_process"))
        elif n == 1:
            self.btn_process.setText(self._t("btn_process_1"))
        else:
            self.btn_process.setText(self._t("btn_process_n", n=n))

    # ------------------------------------------------------------------
    # Control handlers
    # ------------------------------------------------------------------
    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
            self.titlebar.set_maximized(False)
        else:
            self.showMaximized()
            self.titlebar.set_maximized(True)

    def _on_mode_change(self, mode_key: str) -> None:
        self.cfg.mode = mode_key
        self._showing_applied_diff = False
        self._sync_visibility(animate_mode=True)
        self._mark_custom_modified()
        self._save_config_safe()
        self._refresh_inspector()

    def _on_lang_change(self, lang_key: str) -> None:
        self.cfg.language = lang_key
        self._apply_language()
        self._save_config_safe()

    def _on_date_mode_change(self, key: str) -> None:
        self.cfg.date_mode = key
        self._showing_applied_diff = False
        self._sync_visibility(animate_mode=False)
        self._mark_custom_modified()
        self._refresh_inspector()

    def _on_time_mode_change(self, key: str) -> None:
        self.cfg.time_mode = key
        self._showing_applied_diff = False
        self._sync_visibility(animate_mode=False)
        self._mark_custom_modified()
        self._refresh_inspector()

    def _on_output_mode_change(self, index: int) -> None:
        keys = self._output_keys()
        if 0 <= index < len(keys):
            self.cfg.output_mode = keys[index]
            self._sync_visibility(animate_mode=False)
            self._mark_custom_modified()

    def _on_browse_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, self._t("dlg_select_dir"))
        if chosen:
            self.ent_custom_dir.setText(chosen)
            self.ent_custom_dir.set_invalid(False)

    def _on_add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            self._t("dlg_select_files"),
            "",
            self._t("file_filter"),
        )
        if paths:
            self.add_files([Path(p) for p in paths])

    def add_files(self, paths: list[Path]) -> None:
        existing = {p.resolve() for p in self.files}
        first_added: Path | None = None
        for p in paths:
            if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS:
                rp = p.resolve()
                if rp not in existing:
                    self.files.append(p)
                    existing.add(rp)
                    row = FileRowCard(p)
                    row.clicked.connect(self._select_file)
                    row.remove_clicked.connect(self._remove_file)
                    row.reveal_clicked.connect(self._on_reveal_file)
                    self.queue_list_layout.insertWidget(self.queue_list_layout.count() - 1, row)
                    self.row_widgets.append(row)
                    if first_added is None:
                        first_added = p

        self.queue_stack.setCurrentIndex(1 if self.files else 0)
        if self.selected_path is None and first_added is not None:
            self._select_file(first_added)
        self._update_process_btn()
        if first_added is not None:
            self.btn_process.trigger_shimmer()

    def _select_file(self, path: Path) -> None:
        self.selected_path = path
        for row in self.row_widgets:
            row.set_selected(row.filepath == path)
        self._refresh_inspector()
        self._sync_timeline_from_inputs()

    def _remove_file(self, path: Path) -> None:
        if self._worker is not None:
            return
        idx = next((i for i, p in enumerate(self.files) if p == path), -1)
        if idx == -1:
            return
        self.files.pop(idx)
        rp = path.resolve()
        self.diff_cache.pop(rp, None)
        self.source_meta_cache.pop(rp, None)
        row = self.row_widgets.pop(idx)
        self.queue_list_layout.removeWidget(row)
        row.deleteLater()

        if self.selected_path == path:
            if self.files:
                next_idx = min(idx, len(self.files) - 1)
                self._select_file(self.files[next_idx])
            else:
                self.selected_path = None
                self.inspector.clear()

        self.queue_stack.setCurrentIndex(1 if self.files else 0)
        self._update_process_btn()

    def _on_clear_files(self) -> None:
        if self._worker is not None:
            return
        self.files.clear()
        self.diff_cache.clear()
        self.source_meta_cache.clear()
        self._showing_applied_diff = False
        for row in self.row_widgets:
            self.queue_list_layout.removeWidget(row)
            row.deleteLater()
        self.row_widgets.clear()
        self.selected_path = None
        self.inspector.clear()
        self.queue_stack.setCurrentIndex(0)
        self._update_process_btn()

    def _refresh_inspector(self) -> None:
        if self.selected_path is None or not self.selected_path.is_file():
            self.inspector.clear()
            return

        rp = self.selected_path.resolve()

        # If just processed and settings haven't changed since, show exact realized Applied Diff
        if self._showing_applied_diff and rp in self.diff_cache:
            before_meta, after_meta, _out_path = self.diff_cache[rp]
            if after_meta is not None:
                self.inspector.show_applied_diff(after_meta, before_meta)
                return

        # Otherwise show instant real-time Live Preview using cached source metadata
        meta = self.source_meta_cache.get(rp)
        if meta is None:
            try:
                meta = inspect_file(self.selected_path)
                self.source_meta_cache[rp] = meta
            except Exception as exc:
                self.inspector.show_error(str(exc))
                return

        preview_cfg = self._build_preview_config()
        preview = preview_metadata_changes(meta, preview_cfg, lang=self.cfg.language)
        self.inspector.show_live_preview(meta, preview)

    def _on_value_copied(self, val: str) -> None:
        short = val if len(val) <= 34 else val[:33] + "\u2026"
        self.toast.show_message(self._t("toast_copied", val=short))

    def _on_reveal_file(self, output_path: Path) -> None:
        if not output_path or not output_path.exists():
            return
        try:
            if os.name == "nt":
                subprocess.Popen(["explorer", f"/select,{os.path.normpath(str(output_path))}"])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(output_path)])
            else:
                subprocess.Popen(["xdg-open", str(output_path.parent)])
        except Exception as exc:
            self.activity_bar.append_entry(f"[ERROR] {exc}", level="err")

    def _on_open_folder(self) -> None:
        if not self.last_output_dir or not self.last_output_dir.exists():
            return
        try:
            if os.name == "nt":
                os.startfile(str(self.last_output_dir))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(self.last_output_dir)])
            else:
                subprocess.Popen(["xdg-open", str(self.last_output_dir)])
        except Exception as exc:
            self.activity_bar.append_entry(f"[ERROR] {exc}", level="err")

    # ------------------------------------------------------------------
    # Validation & Config persistence
    # ------------------------------------------------------------------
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
        self._clear_validation()
        errors: list[str] = []

        days_min = self.cfg.days_ago_min
        days_max = self.cfg.days_ago_max
        hour_start = self.cfg.hour_start
        hour_end = self.cfg.hour_end
        man_minutes = self.cfg.manual_minutes
        man_revisions = self.cfg.manual_revisions
        man_created = self.ent_man_created.text().strip()
        man_modified = self.ent_man_modified.text().strip()
        custom_dir = self.ent_custom_dir.text().strip()
        keep_c = self.toggle_keep_created.isChecked()

        if self.cfg.mode == "edit":
            if self.cfg.date_mode == "random":
                if not keep_c:
                    d_min = self._parse_int(self.ent_days_min.text())
                    d_max = self._parse_int(self.ent_days_max.text())
                    days_ok = True
                    if d_min is None or not (0 <= d_min <= 3650):
                        self.ent_days_min.set_invalid(True, shake=True)
                        days_ok = False
                    if d_max is None or not (0 <= d_max <= 3650):
                        self.ent_days_max.set_invalid(True, shake=True)
                        days_ok = False
                    if not days_ok:
                        errors.append(self._t("err_days_int"))
                    elif d_min > d_max:
                        self.ent_days_min.set_invalid(True, shake=True)
                        self.ent_days_max.set_invalid(True, shake=True)
                        errors.append(self._t("err_days_order"))
                    else:
                        days_min, days_max = d_min, d_max

                h_s = self._parse_int(self.ent_hour_start.text())
                h_e = self._parse_int(self.ent_hour_end.text())
                hours_ok = True
                if h_s is None or not (0 <= h_s <= 23):
                    self.ent_hour_start.set_invalid(True, shake=True)
                    hours_ok = False
                if h_e is None or not (0 <= h_e <= 23):
                    self.ent_hour_end.set_invalid(True, shake=True)
                    hours_ok = False
                if not hours_ok:
                    errors.append(self._t("err_hours_range"))
                elif h_s > h_e:
                    self.ent_hour_start.set_invalid(True, shake=True)
                    self.ent_hour_end.set_invalid(True, shake=True)
                    errors.append(self._t("err_hours_order"))
                else:
                    hour_start, hour_end = h_s, h_e

            elif self.cfg.date_mode == "manual":
                c_dt = None
                m_dt = None
                if not keep_c:
                    try:
                        c_dt = parse_local_dt(man_created)
                    except ValueError as exc:
                        self.ent_man_created.set_invalid(True, shake=True)
                        msg = self._t("err_year_range") if "1980-2099" in str(exc) else self._t("err_created_fmt")
                        if msg not in errors:
                            errors.append(msg)
                try:
                    m_dt = parse_local_dt(man_modified)
                except ValueError as exc:
                    self.ent_man_modified.set_invalid(True, shake=True)
                    msg = self._t("err_year_range") if "1980-2099" in str(exc) else self._t("err_modified_fmt")
                    if msg not in errors:
                        errors.append(msg)
                if not keep_c and c_dt is not None and m_dt is not None and m_dt < c_dt:
                    self.ent_man_created.set_invalid(True, shake=True)
                    self.ent_man_modified.set_invalid(True, shake=True)
                    errors.append(self._t("err_dates_order"))

            if self.cfg.time_mode == "manual":
                mins = self._parse_int(self.ent_man_minutes.text())
                revs = self._parse_int(self.ent_man_revisions.text())
                if mins is None or mins < 0:
                    self.ent_man_minutes.set_invalid(True, shake=True)
                    errors.append(self._t("err_minutes"))
                else:
                    man_minutes = mins
                if revs is None or revs < 1:
                    self.ent_man_revisions.set_invalid(True, shake=True)
                    errors.append(self._t("err_revisions"))
                else:
                    man_revisions = revs

        if self.cfg.output_mode == "custom" and not custom_dir:
            self.ent_custom_dir.set_invalid(True, shake=True)
            errors.append(self._t("err_custom_dir"))

        if errors:
            return None, errors

        self.cfg.author = self.ent_author.text().strip()
        self.cfg.sync_last_modified_by = self.toggle_same_lmb.isChecked()
        self.cfg.last_modified_by = self.ent_lmb.text().strip()
        self.cfg.title = self.ent_title.text().strip()
        self.cfg.company = self.ent_company.text().strip()
        self.cfg.clear_last_printed = self.toggle_clear_printed.isChecked()
        self.cfg.keep_original_created = keep_c
        self.cfg.days_ago_min = days_min
        self.cfg.days_ago_max = days_max
        self.cfg.hour_start = hour_start
        self.cfg.hour_end = hour_end
        self.cfg.modified_near_now = self.toggle_near_now.isChecked()
        self.cfg.manual_created = man_created
        self.cfg.manual_modified = man_modified
        self.cfg.manual_minutes = man_minutes
        self.cfg.manual_revisions = man_revisions
        self.cfg.patch_word_rsids = self.toggle_rsid.isChecked()
        self.cfg.normalize_app_tag = self.toggle_app_tag.isChecked()
        self.cfg.strip_reset_dates = self.strip_panel.toggle_reset_dates.isChecked()
        self.cfg.custom_output_dir = custom_dir
        self.cfg.sync_fs_timestamps = self.toggle_sync_fs.isChecked()
        return self.cfg, []

    def _save_config_safe(self) -> None:
        self.cfg.author = self.ent_author.text().strip()
        self.cfg.sync_last_modified_by = self.toggle_same_lmb.isChecked()
        self.cfg.last_modified_by = self.ent_lmb.text().strip()
        self.cfg.title = self.ent_title.text().strip()
        self.cfg.company = self.ent_company.text().strip()
        self.cfg.clear_last_printed = self.toggle_clear_printed.isChecked()
        self.cfg.keep_original_created = self.toggle_keep_created.isChecked()
        self.cfg.modified_near_now = self.toggle_near_now.isChecked()
        self.cfg.patch_word_rsids = self.toggle_rsid.isChecked()
        self.cfg.normalize_app_tag = self.toggle_app_tag.isChecked()
        self.cfg.strip_reset_dates = self.strip_panel.toggle_reset_dates.isChecked()
        self.cfg.custom_output_dir = self.ent_custom_dir.text().strip()
        self.cfg.sync_fs_timestamps = self.toggle_sync_fs.isChecked()

        d_min = self._parse_int(self.ent_days_min.text())
        d_max = self._parse_int(self.ent_days_max.text())
        if d_min is not None and d_max is not None and 0 <= d_min <= d_max <= 3650:
            self.cfg.days_ago_min = d_min
            self.cfg.days_ago_max = d_max

        h_s = self._parse_int(self.ent_hour_start.text())
        h_e = self._parse_int(self.ent_hour_end.text())
        if h_s is not None and h_e is not None and 0 <= h_s <= h_e <= 23:
            self.cfg.hour_start = h_s
            self.cfg.hour_end = h_e

        mins = self._parse_int(self.ent_man_minutes.text())
        if mins is not None and mins >= 0:
            self.cfg.manual_minutes = mins

        revs = self._parse_int(self.ent_man_revisions.text())
        if revs is not None and revs >= 1:
            self.cfg.manual_revisions = revs

        self.cfg.save()

    # ------------------------------------------------------------------
    # Batch processing (threaded)
    # ------------------------------------------------------------------
    def _on_process(self) -> None:
        if self._worker is not None:
            return
        cfg, errors = self._validate_and_collect()
        if errors:
            self.titlebar.set_status_state("error")
            self._dot_reset_timer.start(2200)
            for err in errors:
                self.activity_bar.append_entry(self._t("log_val_err", msg=err), level="err")
            return
        if not self.files:
            self.activity_bar.append_entry(self._t("log_no_files"), level="muted")
            return

        cfg.save()
        for row in self.row_widgets:
            row.set_status("idle")

        total = len(self.files)
        self.titlebar.set_status_state("working")
        self.btn_process.setEnabled(False)
        self.btn_clear.setEnabled(False)
        self.btn_process.set_progress(0.05, self._t("btn_processing", done=0, total=total))

        self._worker = ProcessWorker(self.files, cfg, self)
        self._worker.file_started.connect(self._on_worker_file_started)
        self._worker.file_succeeded.connect(self._on_worker_file_ok)
        self._worker.file_failed.connect(self._on_worker_file_err)
        self._worker.batch_finished.connect(self._on_worker_done)
        self._worker.start()

    def _on_worker_file_started(self, idx: int) -> None:
        if 0 <= idx < len(self.row_widgets):
            self.row_widgets[idx].set_status("running")

    def _on_worker_file_ok(self, idx: int, res, before_meta, after_meta) -> None:
        if 0 <= idx < len(self.row_widgets):
            row = self.row_widgets[idx]
            row.set_status("done", output_path=res.output)
            rp = row.filepath.resolve()
            self.diff_cache[rp] = (before_meta, after_meta, res.output)
            # If overwritten in place, update cached source metadata too
            if res.output.resolve() == rp and after_meta is not None:
                self.source_meta_cache[rp] = after_meta
        self.last_output_dir = res.output.parent
        self.activity_bar.set_folder_enabled(True)

        total = max(1, len(self.files))
        self.btn_process.set_progress((idx + 1) / total, self._t("btn_processing", done=idx + 1, total=total))

        if res.mode == "strip":
            self.activity_bar.append_entry(self._t("log_stripped", name=res.source.name, out=res.output), level="ok")
        else:
            t_part = f"  |  {res.total_minutes} min" if res.total_minutes is not None else ""
            self.activity_bar.append_entry(
                self._t(
                    "log_done",
                    name=res.source.name,
                    out=res.output,
                    c=res.created_local,
                    m=res.modified_local,
                    r=res.revisions,
                    t=t_part,
                ),
                level="ok",
            )

    def _on_worker_file_err(self, idx: int, err: str) -> None:
        name = self.files[idx].name if 0 <= idx < len(self.files) else "?"
        if 0 <= idx < len(self.row_widgets):
            self.row_widgets[idx].set_status("error")
        self.activity_bar.append_entry(self._t("log_err", name=name, err=err), level="err")

    def _on_worker_done(self, ok_count: int, err_count: int) -> None:
        self._worker = None
        self._showing_applied_diff = ok_count > 0
        self.activity_bar.append_entry(self._t("log_summary", ok=ok_count, err=err_count), level="muted")
        self.btn_process.set_progress(None)
        self._update_process_btn()
        if err_count > 0:
            self.titlebar.set_status_state("error")
            self._dot_reset_timer.start(2600)
        else:
            self.titlebar.set_status_state("ready")
            if ok_count > 0:
                self.btn_process.flash_done(self._t("btn_done", n=ok_count))
        self._refresh_inspector()

    def closeEvent(self, event) -> None:
        self._save_config_safe()
        super().closeEvent(event)


def launch_app(initial_files: list[Path] | None = None) -> None:
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("llorne.ooxmeta.12")
        except Exception:
            pass

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)

    ui_font = pick_ui_font()
    mono_font = pick_mono_font()
    app.setFont(QFont(ui_font, 10))
    app.setStyleSheet(build_app_stylesheet(ui_font, mono_font))

    ico_path = get_resource_path("assets/icon.ico")
    png_path = get_resource_path("assets/icon.png")
    if ico_path.is_file():
        app.setWindowIcon(QIcon(str(ico_path)))
    elif png_path.is_file():
        app.setWindowIcon(QIcon(str(png_path)))

    win = MainWindow(ui_font=ui_font, mono_font=mono_font, initial_files=initial_files)
    if ico_path.is_file():
        win.setWindowIcon(QIcon(str(ico_path)))
    win.show()
    sys.exit(app.exec())
