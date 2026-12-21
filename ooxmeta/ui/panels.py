from datetime import datetime
from html import escape as html_escape
import math
from pathlib import Path

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..core import DocumentMetadata, FieldPreview, MetadataPreview, SUPPORTED_EXTS
from ..i18n import format_file_size, format_volume, tr
from .controls import AnimatedSegmentedControl, PillButton, SurfaceCard, ToggleRow, lerp_color
from .icons import draw_vector_icon
from .theme import (
    ERROR,
    ERROR_SOFT,
    FORMAT_STYLES,
    SUCCESS,
    TEXT_DIM,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)


def format_parent_short(path: Path) -> str:
    parts = path.parent.parts
    if not parts:
        return ""
    if len(parts) <= 2:
        return str(path.parent)
    last = parts[-1]
    prev = parts[-2]
    if len(last) > 22:
        return f"\u2026\\{last[:21]}\u2026"
    combined = f"{prev}\\{last}"
    if len(combined) <= 26:
        return f"\u2026\\{combined}"
    return f"\u2026\\{last}"


# ==============================================================================
# 1. DropzoneCanvas — Calm at rest (0% CPU), silky 60fps fan-out on hover/drag
# ==============================================================================
class DropzoneCanvas(QWidget):
    clicked = Signal()
    files_dropped = Signal(list)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(180)

        self._title = ""
        self._subtitle = ""
        self._hovered = False
        self._drag_active = False
        self._blend = 0.0

        self._anim = QPropertyAnimation(self, b"blend", self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_blend(self) -> float:
        return self._blend

    def _set_blend(self, val: float) -> None:
        self._blend = val
        self.update()

    blend = Property(float, _get_blend, _set_blend)

    def _animate_to(self, target: float) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._blend)
        self._anim.setEndValue(target)
        self._anim.start()

    def set_texts(self, title: str, subtitle: str) -> None:
        self._title = title
        self._subtitle = subtitle
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        if not self._drag_active:
            self._animate_to(0.42)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        if not self._drag_active:
            self._animate_to(0.0)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
            if any(p.is_file() and p.suffix.lower() in SUPPORTED_EXTS for p in paths):
                self._drag_active = True
                self._animate_to(1.0)
                event.acceptProposedAction()
                return
        event.ignore()

    def dragLeaveEvent(self, _event) -> None:
        self._drag_active = False
        self._animate_to(0.42 if self._hovered else 0.0)

    def dropEvent(self, event) -> None:
        self._drag_active = False
        self._animate_to(0.0)
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        valid = [p for p in paths if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS]
        if valid:
            event.acceptProposedAction()
            self.files_dropped.emit(valid)

    def _draw_mini_card(
        self,
        painter: QPainter,
        cx: float,
        cy: float,
        angle: float,
        w: float,
        h: float,
        bg_col: QColor,
        border_col: QColor,
        accent_col: QColor,
        show_lines: bool = False,
    ) -> None:
        painter.save()
        painter.translate(cx, cy)
        painter.rotate(angle)
        rect = QRectF(-w / 2.0, -h / 2.0, w, h)
        painter.setBrush(bg_col)
        painter.setPen(QPen(border_col, 1.1))
        painter.drawRoundedRect(rect, 7.0, 7.0)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent_col)
        painter.drawRoundedRect(QRectF(-w * 0.30, -h * 0.28, w * 0.44, 4.0), 2.0, 2.0)

        if show_lines:
            painter.setBrush(QColor(255, 255, 255, 72))
            painter.drawRoundedRect(QRectF(-w * 0.30, -h * 0.06, w * 0.60, 3.0), 1.5, 1.5)
            painter.setBrush(QColor(255, 255, 255, 42))
            painter.drawRoundedRect(QRectF(-w * 0.30, h * 0.10, w * 0.48, 3.0), 1.5, 1.5)
            painter.drawRoundedRect(QRectF(-w * 0.30, h * 0.25, w * 0.34, 3.0), 1.5, 1.5)
        painter.restore()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        rect = QRectF(self.rect()).adjusted(2.0, 2.0, -2.0, -2.0)
        b = self._blend

        painter.setBrush(QColor(10, 12, 17, 195))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(rect, 11.0, 11.0)

        if b > 0.01:
            bloom = QRadialGradient(rect.center(), max(rect.width(), rect.height()) * 0.56)
            bloom.setColorAt(0.0, QColor(59, 130, 246, int(44 * b)))
            bloom.setColorAt(0.55, QColor(37, 99, 235, int(14 * b)))
            bloom.setColorAt(1.0, QColor(37, 99, 235, 0))
            painter.setBrush(bloom)
            painter.drawRoundedRect(rect, 11.0, 11.0)

        dash_col = lerp_color(QColor(255, 255, 255, 34), QColor(96, 165, 250, 215), b)
        pen = QPen(dash_col, 1.15 + 0.45 * b)
        pen.setDashPattern([5.0, 5.0])
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, 11.0, 11.0)

        cx = rect.center().x()
        stack_cy = rect.center().y() - 32.0 - b * 5.0
        spread = 22.0 + b * 11.0
        tilt = 11.0 + b * 6.5

        halo = QRadialGradient(QPointF(cx, stack_cy), 54.0)
        halo.setColorAt(0.0, QColor(59, 130, 246, int(30 + 48 * b)))
        halo.setColorAt(1.0, QColor(59, 130, 246, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(QPointF(cx, stack_cy), 54.0, 54.0)

        self._draw_mini_card(
            painter, cx - spread, stack_cy + 4.0, -tilt, 36.0, 46.0,
            QColor(18, 28, 27, 236), QColor(52, 211, 153, 98), QColor(52, 211, 153, 215),
        )
        self._draw_mini_card(
            painter, cx + spread, stack_cy + 4.0, tilt, 36.0, 46.0,
            QColor(30, 24, 18, 236), QColor(251, 191, 36, 98), QColor(251, 191, 36, 215),
        )
        self._draw_mini_card(
            painter, cx, stack_cy - 2.0, 0.0, 42.0, 54.0,
            QColor(21, 27, 42, 250), QColor(96, 165, 250, 165), QColor(96, 165, 250, 245),
            show_lines=True,
        )

        title_font = QFont(self.font())
        title_font.setPointSizeF(10.4)
        title_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title_font)
        painter.setPen(QColor("#F3F4F6"))
        painter.drawText(
            QRectF(rect.x() + 16, stack_cy + 36, rect.width() - 32, 24),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
            self._title,
        )

        sub_font = QFont(self.font())
        sub_font.setPointSizeF(8.7)
        painter.setFont(sub_font)
        painter.setPen(QColor("#7E889C"))
        painter.drawText(
            QRectF(rect.x() + 16, stack_cy + 58, rect.width() - 32, 20),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
            self._subtitle,
        )

        pill_font = QFont(self.font())
        pill_font.setPointSizeF(7.6)
        pill_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(pill_font)
        tags = [".docx", ".pptx", ".xlsx"]
        pill_w, pill_h, gap = 46.0, 19.0, 8.0
        total_w = len(tags) * pill_w + (len(tags) - 1) * gap
        sx = cx - total_w / 2.0
        py = stack_cy + 85.0
        for ext in tags:
            txt_c, bg_t, brd_t = FORMAT_STYLES[ext]
            pr = QRectF(sx, py, pill_w, pill_h)
            painter.setBrush(QColor(*bg_t))
            painter.setPen(QPen(QColor(*brd_t), 0.85))
            painter.drawRoundedRect(pr, 5.5, 5.5)
            painter.setPen(QColor(txt_c))
            painter.drawText(pr, Qt.AlignmentFlag.AlignCenter, ext.upper().lstrip("."))
            sx += pill_w + gap

        painter.end()


# ==============================================================================
# 2. FileRowCard — Queue card with badges, Reveal in Explorer, & emerald wave
# ==============================================================================
class FileRowCard(QWidget):
    clicked = Signal(object)  # source Path
    remove_clicked = Signal(object)  # source Path
    reveal_clicked = Signal(object)  # output Path

    def __init__(self, filepath: Path, parent: QWidget | None = None):
        super().__init__(parent)
        self.filepath = filepath
        self.output_path: Path | None = None
        self.ext = filepath.suffix.lower()
        self._selected = False
        self._hovered = False
        self._close_hovered = False
        self._reveal_hovered = False
        self._status = "idle"
        self._short_parent = format_parent_short(filepath)
        try:
            self._size_str = format_file_size(filepath.stat().st_size)
        except OSError:
            self._size_str = ""

        self._wave_pos = -1.0
        self._wave_anim = QPropertyAnimation(self, b"wavePos", self)
        self._wave_anim.setDuration(620)
        self._wave_anim.setStartValue(-0.2)
        self._wave_anim.setEndValue(1.3)
        self._wave_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self.setFixedHeight(52)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(str(filepath))

    def _get_wave_pos(self) -> float:
        return self._wave_pos

    def _set_wave_pos(self, val: float) -> None:
        self._wave_pos = val
        self.update()

    wavePos = Property(float, _get_wave_pos, _set_wave_pos)

    def set_selected(self, selected: bool) -> None:
        if self._selected != selected:
            self._selected = selected
            self.update()

    def set_status(self, status: str, output_path: Path | None = None) -> None:
        if output_path is not None:
            self.output_path = output_path
        elif status == "idle":
            self.output_path = None
        changed = self._status != status
        self._status = status
        if changed and status == "done":
            self._wave_anim.stop()
            self._wave_anim.start()
        self.update()

    def _close_rect(self) -> QRectF:
        return QRectF(self.width() - 30.0, (self.height() - 22.0) / 2.0, 22.0, 22.0)

    def _reveal_rect(self) -> QRectF:
        right_offset = 56.0 if self._hovered else 54.0
        return QRectF(self.width() - right_offset, (self.height() - 22.0) / 2.0, 22.0, 22.0)

    def _can_reveal(self) -> bool:
        return self._status == "done" and self.output_path is not None

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self._close_hovered = False
        self._reveal_hovered = False
        self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event) -> None:
        pt = event.position()
        ch = self._close_rect().contains(pt)
        rh = self._can_reveal() and self._reveal_rect().contains(pt)
        if ch != self._close_hovered or rh != self._reveal_hovered:
            self._close_hovered = ch
            self._reveal_hovered = rh
            self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pt = event.position()
            if self._hovered and self._close_rect().contains(pt):
                self.remove_clicked.emit(self.filepath)
            elif self._can_reveal() and self._reveal_rect().contains(pt):
                self.reveal_clicked.emit(self.output_path)
            else:
                self.clicked.emit(self.filepath)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)

        if self._selected:
            bg = QLinearGradient(rect.topLeft(), rect.topRight())
            bg.setColorAt(0.0, QColor(59, 130, 246, 36))
            bg.setColorAt(1.0, QColor(28, 38, 62, 100))
            painter.setBrush(bg)
            painter.setPen(QPen(QColor(96, 165, 250, 100), 1.0))
        elif self._hovered:
            painter.setBrush(QColor(255, 255, 255, 11))
            painter.setPen(QPen(QColor(255, 255, 255, 22), 1.0))
        else:
            painter.setBrush(QColor(11, 13, 19, 165))
            painter.setPen(QPen(QColor(255, 255, 255, 10), 1.0))
        painter.drawRoundedRect(rect, 9.0, 9.0)

        if -0.15 < self._wave_pos < 1.25:
            clip = QPainterPath()
            clip.addRoundedRect(rect, 9.0, 9.0)
            painter.save()
            painter.setClipPath(clip)
            wx = rect.x() + rect.width() * self._wave_pos
            wg = QLinearGradient(wx - 70.0, rect.y(), wx + 70.0, rect.y())
            wg.setColorAt(0.0, QColor(52, 211, 153, 0))
            wg.setColorAt(0.5, QColor(52, 211, 153, 52))
            wg.setColorAt(1.0, QColor(52, 211, 153, 0))
            painter.fillRect(rect, wg)
            painter.restore()

        if self._selected:
            rail = QRectF(rect.x() + 1.5, rect.y() + 9.0, 3.0, rect.height() - 18.0)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#60A5FA"))
            painter.drawRoundedRect(rail, 1.5, 1.5)

        txt_c, bg_t, brd_t = FORMAT_STYLES.get(self.ext, ("#9CA3AF", (148, 163, 184, 30), (148, 163, 184, 80)))
        badge_rect = QRectF(12.0, (self.height() - 23.0) / 2.0, 42.0, 23.0)
        painter.setBrush(QColor(*bg_t))
        painter.setPen(QPen(QColor(*brd_t), 0.9))
        painter.drawRoundedRect(badge_rect, 6.0, 6.0)

        b_font = QFont(self.font())
        b_font.setPointSizeF(7.5)
        b_font.setWeight(QFont.Weight.Bold)
        painter.setFont(b_font)
        painter.setPen(QColor(txt_c))
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, self.ext.upper().lstrip("."))

        if self._can_reveal():
            right_reserve = 86.0 if self._hovered else 62.0
        elif self._hovered or self._status != "idle":
            right_reserve = 56.0
        else:
            right_reserve = 18.0

        text_x = 64.0
        text_w = max(40.0, self.width() - text_x - right_reserve)

        name_font = QFont(self.font())
        name_font.setPointSizeF(9.3)
        name_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(name_font)
        fm_name = QFontMetrics(name_font)
        elided_name = fm_name.elidedText(self.filepath.name, Qt.TextElideMode.ElideMiddle, int(text_w))
        painter.setPen(QColor("#F3F4F6" if self._selected else "#E5E7EB"))
        painter.drawText(
            QRectF(text_x, 7.0, text_w, 19.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided_name,
        )

        sub_font = QFont(self.font())
        sub_font.setPointSizeF(8.0)
        painter.setFont(sub_font)
        sub_parts = [p for p in (self._short_parent, self._size_str) if p]
        sub_str = "  \u00b7  ".join(sub_parts)
        fm_sub = QFontMetrics(sub_font)
        elided_sub = fm_sub.elidedText(sub_str, Qt.TextElideMode.ElideRight, int(text_w))
        painter.setPen(QColor("#788397"))
        painter.drawText(
            QRectF(text_x, 27.0, text_w, 17.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided_sub,
        )

        if self._can_reveal():
            rr = self._reveal_rect()
            if self._reveal_hovered:
                painter.setBrush(QColor(59, 130, 246, 52))
                painter.setPen(QPen(QColor(96, 165, 250, 145), 0.9))
                ic = QColor("#BFDBFE")
            else:
                painter.setBrush(QColor(255, 255, 255, 11))
                painter.setPen(QPen(QColor(255, 255, 255, 22), 0.8))
                ic = QColor("#94A3B8")
            painter.drawRoundedRect(rr, 6.0, 6.0)
            draw_vector_icon(painter, "reveal", rr.adjusted(4.2, 4.2, -4.2, -4.2), ic, stroke=1.5)

        st_cy = self.height() / 2.0
        if self._can_reveal():
            st_x = self.width() - (80.0 if self._hovered else 28.0)
        else:
            st_x = self.width() - (54.0 if self._hovered else 28.0)

        if self._status == "done":
            sr = QRectF(st_x, st_cy - 9.0, 18.0, 18.0)
            painter.setBrush(QColor(52, 211, 153, 36))
            painter.setPen(QPen(QColor(52, 211, 153, 140), 1.0))
            painter.drawEllipse(sr)
            draw_vector_icon(painter, "check", sr.adjusted(3.5, 3.5, -3.5, -3.5), QColor(SUCCESS), stroke=1.8)
        elif self._status == "error":
            sr = QRectF(st_x, st_cy - 9.0, 18.0, 18.0)
            painter.setBrush(QColor(239, 68, 68, 38))
            painter.setPen(QPen(QColor(239, 68, 68, 150), 1.0))
            painter.drawEllipse(sr)
            draw_vector_icon(painter, "alert", sr.adjusted(3.0, 3.0, -3.0, -3.0), QColor(ERROR), stroke=1.8)
        elif self._status == "running":
            sr = QRectF(st_x, st_cy - 7.0, 14.0, 14.0)
            painter.setBrush(QColor(59, 130, 246, 55))
            painter.setPen(QPen(QColor("#60A5FA"), 1.5))
            painter.drawEllipse(sr)

        if self._hovered:
            cr = self._close_rect()
            if self._close_hovered:
                painter.setBrush(QColor(239, 68, 68, 46))
                painter.setPen(QPen(QColor(239, 68, 68, 120), 0.9))
                ic = QColor("#FCA5A5")
            else:
                painter.setBrush(QColor(255, 255, 255, 14))
                painter.setPen(Qt.PenStyle.NoPen)
                ic = QColor("#9CA3AF")
            painter.drawEllipse(cr)
            draw_vector_icon(painter, "close", cr.adjusted(5.5, 5.5, -5.5, -5.5), ic, stroke=1.5)

        painter.end()


# ==============================================================================
# 3. InspectorPanel — Live Preview (Sapphire) & Applied Diff (Emerald)
# ==============================================================================
class _MetaTile(QWidget):
    copied = Signal(str)

    def __init__(
        self,
        mono: bool = False,
        mono_font: str = "Consolas",
        wrap: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._mono = mono
        self._mono_font = mono_font
        self._copy_value = ""
        self._hovered = False
        self.setMouseTracking(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(2)

        self.lbl_key = QLabel("")
        self.lbl_key.setStyleSheet(
            f"color: {TEXT_MUTED}; font-size: 9.2px; font-weight: 700; letter-spacing: 0.45px;"
        )

        self.lbl_val = QLabel("\u2014")
        self.lbl_val.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_val.setWordWrap(wrap)

        lay.addWidget(self.lbl_key)
        lay.addWidget(self.lbl_val)

    def _font_css(self) -> str:
        return f'font-family: "{self._mono_font}"; font-size: 10.8px;' if self._mono else "font-size: 11.4px;"

    def set_field(
        self,
        key: str,
        old_val: str,
        new_val: str,
        changed: bool,
        mode: str = "preview",  # "preview" | "applied"
        removed: bool = False,
        warn_if_zero: bool = False,
    ) -> None:
        self.lbl_key.setText(key.upper())
        dash = "\u2014"
        old_clean = old_val.strip() if old_val else ""
        new_clean = new_val.strip() if new_val else ""
        base_css = self._font_css()

        self._copy_value = new_clean if (new_clean and new_clean != "-") else old_clean
        self.setCursor(Qt.CursorShape.PointingHandCursor if self._copy_value else Qt.CursorShape.ArrowCursor)

        if changed:
            old_disp = html_escape(old_clean or dash)
            new_disp = html_escape(new_clean or dash)
            if removed:
                accent = "#F87171"
            elif mode == "applied":
                accent = "#34D399"
            else:
                accent = "#60A5FA"
            html = (
                f'<span style="{base_css} color: #647084;">{old_disp}</span>'
                f'<span style="{base_css} color: #4B5563;"> \u2192 </span>'
                f'<span style="{base_css} color: {accent}; font-weight: 600;">{new_disp}</span>'
            )
            self.lbl_val.setText(html)
            self.setToolTip(f"{old_clean or dash} \u2192 {new_clean or dash}")
            return

        if not new_clean or new_clean == "-":
            self.lbl_val.setText(f'<span style="{base_css} color: {TEXT_DIM};">{dash}</span>')
            self.setToolTip("")
        else:
            col = "#FBBF24" if warn_if_zero else TEXT_PRIMARY
            wt = "600" if warn_if_zero else "500"
            self.lbl_val.setText(
                f'<span style="{base_css} color: {col}; font-weight: {wt};">{html_escape(new_clean)}</span>'
            )
            self.setToolTip(new_clean)

    def enterEvent(self, event) -> None:
        if self._copy_value:
            self._hovered = True
            self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if self._hovered:
            self._hovered = False
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._copy_value:
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(self._copy_value)
            self.copied.emit(self._copy_value)

    def paintEvent(self, _event) -> None:
        if self._hovered and self._copy_value:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setBrush(QColor(255, 255, 255, 11))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(QRectF(self.rect()), 6.0, 6.0)
            painter.end()


class _InspectorEmptyGraphic(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(44, 44)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(2, 2, 40, 40)
        painter.setBrush(QColor(255, 255, 255, 7))
        painter.setPen(QPen(QColor(255, 255, 255, 22), 1.0))
        painter.drawRoundedRect(r, 10.5, 10.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(96, 165, 250, 130))
        painter.drawRoundedRect(QRectF(12, 14, 13, 3.0), 1.5, 1.5)
        painter.setBrush(QColor(255, 255, 255, 65))
        painter.drawRoundedRect(QRectF(12, 20.5, 20, 2.8), 1.4, 1.4)
        painter.setBrush(QColor(255, 255, 255, 38))
        painter.drawRoundedRect(QRectF(12, 26.5, 16, 2.8), 1.4, 1.4)
        painter.end()


class InspectorPanel(SurfaceCard):
    value_copied = Signal(str)

    def __init__(self, mono_font: str, parent: QWidget | None = None):
        super().__init__(parent, radius=13)
        self._mono_font = mono_font
        self._lang = "en"
        self._accent_color: QColor | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 10)
        root.setSpacing(7)

        hdr = QHBoxLayout()
        hdr.setSpacing(7)
        self.lbl_hdr = QLabel("METADATA INSPECTOR")
        self.lbl_hdr.setStyleSheet(
            f"color: {TEXT_MUTED}; font-size: 10px; font-weight: 700; letter-spacing: 1.1px;"
        )
        hdr.addWidget(self.lbl_hdr)
        hdr.addStretch(1)

        self.pill_state = QLabel("")
        self.pill_state.setVisible(False)
        hdr.addWidget(self.pill_state)

        self.pill_volume = QLabel("")
        self.pill_volume.setVisible(False)
        self.pill_volume.setStyleSheet(
            "background-color: rgba(255, 255, 255, 0.055); color: #CBD5E1; "
            "border: 1px solid rgba(255, 255, 255, 0.09); border-radius: 5px; "
            "padding: 2px 8px; font-size: 10px; font-weight: 500;"
        )
        hdr.addWidget(self.pill_volume)

        self.pill_ext = QLabel("")
        self.pill_ext.setVisible(False)
        hdr.addWidget(self.pill_ext)
        root.addLayout(hdr)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        # Empty page
        empty_w = QWidget()
        e_lay = QVBoxLayout(empty_w)
        e_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        e_lay.setSpacing(7)
        e_lay.addWidget(_InspectorEmptyGraphic(), 0, Qt.AlignmentFlag.AlignHCenter)
        self.lbl_empty_title = QLabel("")
        self.lbl_empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_empty_title.setStyleSheet("color: #CBD5E1; font-size: 12.2px; font-weight: 600;")
        self.lbl_empty_sub = QLabel("")
        self.lbl_empty_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_empty_sub.setWordWrap(True)
        self.lbl_empty_sub.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")
        e_lay.addWidget(self.lbl_empty_title)
        e_lay.addWidget(self.lbl_empty_sub)
        self.stack.addWidget(empty_w)

        # Telemetry grid page
        grid_w = QWidget()
        g_lay = QGridLayout(grid_w)
        g_lay.setContentsMargins(0, 0, 0, 0)
        g_lay.setHorizontalSpacing(10)
        g_lay.setVerticalSpacing(1)
        g_lay.setColumnStretch(0, 1)
        g_lay.setColumnStretch(1, 1)

        self.t_creator = _MetaTile(mono=False, mono_font=mono_font, wrap=True)
        self.t_lmb = _MetaTile(mono=False, mono_font=mono_font, wrap=True)
        self.t_created = _MetaTile(mono=True, mono_font=mono_font, wrap=True)
        self.t_modified = _MetaTile(mono=True, mono_font=mono_font, wrap=True)
        self.t_time = _MetaTile(mono=True, mono_font=mono_font)
        self.t_rev = _MetaTile(mono=True, mono_font=mono_font)
        self.t_app = _MetaTile(mono=False, mono_font=mono_font, wrap=True)
        self.t_company = _MetaTile(mono=False, mono_font=mono_font, wrap=True)
        self.t_os = _MetaTile(mono=True, mono_font=mono_font, wrap=True)

        for tile in (
            self.t_creator, self.t_lmb, self.t_created, self.t_modified,
            self.t_time, self.t_rev, self.t_app, self.t_company, self.t_os,
        ):
            tile.copied.connect(self.value_copied.emit)

        def _sep() -> QFrame:
            line = QFrame()
            line.setFixedHeight(1)
            line.setStyleSheet("background-color: rgba(255, 255, 255, 0.055);")
            return line

        g_lay.addWidget(self.t_creator, 0, 0)
        g_lay.addWidget(self.t_lmb, 0, 1)
        g_lay.addWidget(_sep(), 1, 0, 1, 2)
        g_lay.addWidget(self.t_created, 2, 0)
        g_lay.addWidget(self.t_modified, 2, 1)
        g_lay.addWidget(_sep(), 3, 0, 1, 2)
        g_lay.addWidget(self.t_time, 4, 0)
        g_lay.addWidget(self.t_rev, 4, 1)
        g_lay.addWidget(_sep(), 5, 0, 1, 2)
        g_lay.addWidget(self.t_app, 6, 0)
        g_lay.addWidget(self.t_company, 6, 1)
        g_lay.addWidget(_sep(), 7, 0, 1, 2)
        g_lay.addWidget(self.t_os, 8, 0, 1, 2)
        g_lay.setRowStretch(9, 1)

        self.stack.addWidget(grid_w)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._accent_color is not None:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            grad = QLinearGradient(16.0, 0.0, float(self.width()) * 0.55, 0.0)
            c1 = QColor(self._accent_color)
            c1.setAlpha(150)
            c2 = QColor(self._accent_color)
            c2.setAlpha(0)
            grad.setColorAt(0.0, c1)
            grad.setColorAt(1.0, c2)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(grad)
            painter.drawRoundedRect(QRectF(16.0, 1.2, float(self.width()) * 0.48, 2.0), 1.0, 1.0)
            painter.end()

    def set_language(self, lang: str) -> None:
        self._lang = lang
        self.lbl_hdr.setText(tr(lang, "inspector_header"))
        self.lbl_empty_title.setText(tr(lang, "inspector_empty_title"))
        self.lbl_empty_sub.setText(tr(lang, "inspector_empty_sub"))

    def clear(self) -> None:
        self._accent_color = None
        self.pill_ext.setVisible(False)
        self.pill_volume.setVisible(False)
        self.pill_state.setVisible(False)
        self.stack.setCurrentIndex(0)
        self.update()

    def show_error(self, message: str) -> None:
        self._accent_color = None
        self.pill_ext.setVisible(False)
        self.pill_volume.setVisible(False)
        self.pill_state.setVisible(False)
        self.lbl_empty_title.setText("Metadata unreadable")
        self.lbl_empty_sub.setText(message)
        self.stack.setCurrentIndex(0)
        self.update()

    def _set_header_pills(self, meta: DocumentMetadata, badge_mode: str | None) -> None:
        lang = self._lang
        txt_c, bg_t, brd_t = FORMAT_STYLES.get(meta.ext, ("#CBD5E1", (148, 163, 184, 30), (148, 163, 184, 80)))
        self._accent_color = QColor(txt_c)
        self.pill_ext.setText(meta.ext.upper().lstrip("."))
        self.pill_ext.setStyleSheet(
            f"background-color: rgba({bg_t[0]}, {bg_t[1]}, {bg_t[2]}, {bg_t[3] / 255:.2f}); "
            f"color: {txt_c}; "
            f"border: 1px solid rgba({brd_t[0]}, {brd_t[1]}, {brd_t[2]}, {brd_t[3] / 255:.2f}); "
            "border-radius: 5px; padding: 2px 7px; font-size: 9.2px; font-weight: 700;"
        )
        self.pill_ext.setVisible(True)

        vol_text = format_volume(lang, meta.ext, meta.words, meta.slides, meta.sheets, meta.cells)
        self.pill_volume.setText(vol_text)
        self.pill_volume.setVisible(True)

        if badge_mode == "preview":
            self.pill_state.setText(tr(lang, "badge_preview"))
            self.pill_state.setStyleSheet(
                "background-color: rgba(59, 130, 246, 0.18); color: #93C5FD; "
                "border: 1px solid rgba(96, 165, 250, 0.42); border-radius: 5px; "
                "padding: 2px 7px; font-size: 9.0px; font-weight: 700; letter-spacing: 0.4px;"
            )
            self.pill_state.setVisible(True)
        elif badge_mode == "applied":
            self.pill_state.setText(tr(lang, "badge_diff"))
            self.pill_state.setStyleSheet(
                "background-color: rgba(52, 211, 153, 0.16); color: #34D399; "
                "border: 1px solid rgba(52, 211, 153, 0.40); border-radius: 5px; "
                "padding: 2px 7px; font-size: 9.0px; font-weight: 700; letter-spacing: 0.4px;"
            )
            self.pill_state.setVisible(True)
        else:
            self.pill_state.setVisible(False)

    def show_live_preview(self, meta: DocumentMetadata, preview: MetadataPreview) -> None:
        lang = self._lang
        self._set_header_pills(meta, "preview" if preview.has_changes else None)

        def _apply(tile: _MetaTile, key_id: str, fp: FieldPreview, warn_zero: bool = False):
            tile.set_field(
                tr(lang, key_id),
                fp.old_val,
                fp.new_val,
                changed=fp.changed,
                mode="preview",
                removed=fp.removed,
                warn_if_zero=warn_zero,
            )

        _apply(self.t_creator, "lbl_creator", preview.creator)
        _apply(self.t_lmb, "lbl_last_mod_by", preview.last_modified_by)
        _apply(self.t_created, "lbl_created", preview.created)
        _apply(self.t_modified, "lbl_modified", preview.modified)
        warn_t = (not preview.total_time.changed) and meta.total_time == "0" and meta.ext in (".docx", ".pptx")
        _apply(self.t_time, "lbl_total_time", preview.total_time, warn_zero=warn_t)
        _apply(self.t_rev, "lbl_revisions", preview.revision)
        _apply(self.t_app, "lbl_app", preview.application)
        _apply(self.t_company, "lbl_company", preview.company)
        _apply(self.t_os, "lbl_fs_times", preview.os_times)

        self.stack.setCurrentIndex(1)
        self.update()

    def show_applied_diff(self, after: DocumentMetadata, before: DocumentMetadata | None) -> None:
        lang = self._lang
        self._set_header_pills(after, "applied" if before is not None else None)
        b = before
        dash = "\u2014"

        def _set(tile: _MetaTile, key_id: str, old_s: str, new_s: str, warn_zero: bool = False):
            changed = b is not None and old_s.strip() != new_s.strip()
            removed = changed and not new_s.strip()
            tile.set_field(
                tr(lang, key_id),
                old_s,
                new_s,
                changed=changed,
                mode="applied",
                removed=removed,
                warn_if_zero=warn_zero,
            )

        _set(self.t_creator, "lbl_creator", b.creator if b else "", after.creator)
        _set(self.t_lmb, "lbl_last_mod_by", b.last_modified_by if b else "", after.last_modified_by)
        _set(self.t_created, "lbl_created", b.created if b else "", after.created)
        _set(self.t_modified, "lbl_modified", b.modified if b else "", after.modified)

        new_t = tr(lang, "unit_min", n=after.total_time) if after.total_time else ""
        old_t = (tr(lang, "unit_min", n=b.total_time) if b.total_time else "") if b else ""
        _set(self.t_time, "lbl_total_time", old_t, new_t)

        _set(self.t_rev, "lbl_revisions", b.revision if b else "", after.revision)
        _set(self.t_app, "lbl_app", b.application if b else "", after.application)

        new_c = " / ".join(x for x in (after.company, after.manager) if x)
        old_c = " / ".join(x for x in (b.company, b.manager) if x) if b else ""
        _set(self.t_company, "lbl_company", old_c, new_c)

        new_os = f"{after.fs_created or dash}  \u00b7  {after.fs_modified or dash}"
        old_os = f"{b.fs_created or dash}  \u00b7  {b.fs_modified or dash}" if b else ""
        _set(self.t_os, "lbl_fs_times", old_os, new_os)

        self.stack.setCurrentIndex(1)
        self.update()


# ==============================================================================
# 4. StripPreviewPanel
# ==============================================================================
class _ShieldBadge(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(42, 42)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(2, 2, 38, 38)
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor(59, 130, 246, 48))
        grad.setColorAt(1.0, QColor(16, 185, 129, 34))
        painter.setBrush(grad)
        painter.setPen(QPen(QColor(96, 165, 250, 95), 1.0))
        painter.drawRoundedRect(rect, 10.5, 10.5)
        draw_vector_icon(painter, "shield", rect.adjusted(8, 8, -8, -8), QColor("#93C5FD"), stroke=1.8)
        painter.end()


class StripPreviewPanel(SurfaceCard):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent, radius=13)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(15, 12, 15, 12)
        lay.setSpacing(10)

        self.lbl_sec = QLabel("METADATA SCRUB")
        self.lbl_sec.setStyleSheet(
            f"color: {TEXT_MUTED}; font-size: 10px; font-weight: 700; letter-spacing: 1.1px;"
        )
        lay.addWidget(self.lbl_sec)

        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(_ShieldBadge(), 0, Qt.AlignmentFlag.AlignTop)

        txt_col = QVBoxLayout()
        txt_col.setSpacing(3)
        self.lbl_title = QLabel("")
        self.lbl_title.setStyleSheet("color: #F3F4F6; font-size: 13px; font-weight: 600;")
        self.lbl_desc = QLabel("")
        self.lbl_desc.setWordWrap(True)
        self.lbl_desc.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11.2px;")
        txt_col.addWidget(self.lbl_title)
        txt_col.addWidget(self.lbl_desc)
        top.addLayout(txt_col, 1)
        lay.addLayout(top)

        self.lbl_fields_hdr = QLabel("FIELDS REMOVED / RESET")
        self.lbl_fields_hdr.setStyleSheet(
            f"color: {TEXT_MUTED}; font-size: 9.2px; font-weight: 700; letter-spacing: 0.9px;"
        )
        lay.addWidget(self.lbl_fields_hdr)

        chips_grid = QGridLayout()
        chips_grid.setSpacing(5)
        fields = [
            "Creator", "LastModifiedBy", "Title", "Subject",
            "Description", "Keywords", "Category", "LastPrinted",
            "Company", "Manager", "Template", "TotalTime \u2192 0",
        ]
        for idx, tag in enumerate(fields):
            chip = QLabel(tag)
            chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chip.setStyleSheet(
                "background-color: rgba(255, 255, 255, 0.045); color: #CBD5E1; "
                "border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 6px; "
                "padding: 4px 6px; font-size: 10.2px; font-weight: 500;"
            )
            chips_grid.addWidget(chip, idx // 4, idx % 4)
        lay.addLayout(chips_grid)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet("background-color: rgba(255, 255, 255, 0.06);")
        lay.addWidget(sep)

        self.toggle_reset_dates = ToggleRow("", checked=False)
        lay.addWidget(self.toggle_reset_dates)

    def set_language(self, lang: str) -> None:
        self.lbl_sec.setText(tr(lang, "sec_strip"))
        self.lbl_title.setText(tr(lang, "strip_title"))
        self.lbl_desc.setText(tr(lang, "strip_desc"))
        self.lbl_fields_hdr.setText(tr(lang, "strip_fields_hdr"))
        self.toggle_reset_dates.setText(tr(lang, "chk_strip_dates"))


# ==============================================================================
# 5. CollapsibleActivityBar
# ==============================================================================
class CollapsibleActivityBar(SurfaceCard):
    open_folder_clicked = Signal()

    COLLAPSED_H = 38
    EXPANDED_H = 148

    def __init__(self, mono_font: str, parent: QWidget | None = None):
        super().__init__(parent, radius=11)
        self._expanded = False
        self._mono_font = mono_font
        self.setFixedHeight(self.COLLAPSED_H)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 6, 10, 6)
        lay.setSpacing(6)

        bar = QHBoxLayout()
        bar.setSpacing(8)

        self._dot = QLabel("")
        self._dot.setFixedSize(7, 7)
        self._set_dot_color("#64748B")
        bar.addWidget(self._dot)

        self.lbl_status = QLabel("")
        self.lbl_status.setStyleSheet(f'font-family: "{mono_font}"; font-size: 11px; color: #9CA3AF;')
        self.lbl_status.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lbl_status.mousePressEvent = lambda _e: self.toggle_expanded()
        bar.addWidget(self.lbl_status, 1)

        self.btn_open_folder = PillButton("", icon_name="folder", variant="secondary", height=24)
        self.btn_open_folder.setEnabled(False)
        self.btn_open_folder.clicked.connect(self.open_folder_clicked.emit)
        bar.addWidget(self.btn_open_folder)

        self.btn_clear = PillButton("", variant="ghost", height=24)
        self.btn_clear.setVisible(False)
        self.btn_clear.clicked.connect(self.clear_log)
        bar.addWidget(self.btn_clear)

        self.btn_toggle = PillButton("", icon_name="chevron_up", variant="ghost", height=24)
        self.btn_toggle.clicked.connect(self.toggle_expanded)
        bar.addWidget(self.btn_toggle)

        lay.addLayout(bar)

        self.txt_log = QTextEdit()
        self.txt_log.setObjectName("ActivityLog")
        self.txt_log.setReadOnly(True)
        self.txt_log.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.txt_log.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.txt_log.setVisible(False)
        lay.addWidget(self.txt_log, 1)

    def _set_dot_color(self, color_hex: str) -> None:
        self._dot.setStyleSheet(f"background-color: {color_hex}; border-radius: 3px;")

    def set_language(self, lang: str) -> None:
        self.btn_open_folder.setText(tr(lang, "btn_open_folder"))
        self.btn_clear.setText(tr(lang, "btn_clear_log"))
        self.btn_toggle.setText(tr(lang, "log_header"))

    def set_folder_enabled(self, enabled: bool) -> None:
        self.btn_open_folder.setEnabled(enabled)

    def toggle_expanded(self) -> None:
        self._expanded = not self._expanded
        self.txt_log.setVisible(self._expanded)
        self.btn_clear.setVisible(self._expanded)
        self.btn_toggle.set_icon_name("chevron_down" if self._expanded else "chevron_up")
        self.setFixedHeight(self.EXPANDED_H if self._expanded else self.COLLAPSED_H)

    def append_entry(self, msg: str, level: str = "muted") -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        safe = html_escape(msg)
        if level == "ok":
            self._set_dot_color(SUCCESS)
            dot_text_color = "#CBD5E1"
        elif level == "err":
            self._set_dot_color(ERROR)
            dot_text_color = ERROR_SOFT
        else:
            self._set_dot_color("#64748B")
            dot_text_color = "#9CA3AF"

        compact = f"{ts}  {msg}"
        fm = QFontMetrics(self.lbl_status.font())
        avail = max(180, self.width() - 260)
        self.lbl_status.setText(fm.elidedText(compact, Qt.TextElideMode.ElideRight, avail))
        self.lbl_status.setStyleSheet(f'font-family: "{self._mono_font}"; font-size: 11px; color: {dot_text_color};')
        self.lbl_status.setToolTip(compact)

        if level in ("ok", "err") and msg.startswith("[") and "]" in msg:
            end_idx = msg.index("]") + 1
            tag = html_escape(msg[:end_idx])
            rest = html_escape(msg[end_idx:])
            if level == "ok":
                body = f'<span style="color:{SUCCESS}; font-weight:600;">{tag}</span><span style="color:#DCE2EC;">{rest}</span>'
            else:
                body = f'<span style="color:{ERROR}; font-weight:600;">{tag}</span><span style="color:{ERROR_SOFT};">{rest}</span>'
        elif level == "ok":
            body = f'<span style="color:{SUCCESS};">{safe}</span>'
        elif level == "err":
            body = f'<span style="color:{ERROR_SOFT};">{safe}</span>'
        else:
            body = f'<span style="color:{TEXT_MUTED};">{safe}</span>'

        self.txt_log.append(f'<span style="color:{TEXT_DIM};">{ts}</span>  {body}')
        self.txt_log.moveCursor(QTextCursor.MoveOperation.End)

    def clear_log(self) -> None:
        self.txt_log.clear()
        self.lbl_status.setText("")
        self._set_dot_color("#64748B")


# ==============================================================================
# 6. TitleBar & WindowControlButton
# ==============================================================================
class WindowControlButton(QAbstractButton):
    def __init__(self, kind: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._kind = kind
        self._hovered = False
        self.setFixedSize(34, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_kind(self, kind: str) -> None:
        self._kind = kind
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)

        if self._hovered:
            if self._kind == "close":
                painter.setBrush(QColor(239, 68, 68, 215))
                icon_col = QColor("#FFFFFF")
            else:
                painter.setBrush(QColor(255, 255, 255, 18))
                icon_col = QColor("#F3F4F6")
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(rect, 7.0, 7.0)
        else:
            icon_col = QColor("#8E97AA")

        ir = QRectF((self.width() - 12.0) / 2.0, (self.height() - 12.0) / 2.0, 12.0, 12.0)
        draw_vector_icon(painter, self._kind, ir, icon_col, stroke=1.45)
        painter.end()


class _TitleLogoMark(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(23, 23)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        draw_vector_icon(painter, "app_mark", QRectF(0, 0, 23, 23), QColor("#FFFFFF"))
        painter.end()


class _StatusDot(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(14, 14)
        self._state = "ready"
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)

    def set_state(self, state: str) -> None:
        if self._state == state:
            return
        self._state = state
        if state == "working":
            self._timer.start()
        else:
            self._timer.stop()
            self._phase = 0.0
        self.update()

    def _tick(self) -> None:
        self._phase += 0.18
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = self.width() / 2.0, self.height() / 2.0

        if self._state == "working":
            pulse = 0.5 + 0.5 * math.sin(self._phase)
            core = QColor("#60A5FA")
            glow = QColor(96, 165, 250, int(45 + 75 * pulse))
            rad = 5.4 + 1.3 * pulse
        elif self._state == "error":
            core = QColor(ERROR)
            glow = QColor(239, 68, 68, 82)
            rad = 5.5
        else:
            core = QColor(SUCCESS)
            glow = QColor(52, 211, 153, 55)
            rad = 5.0

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(cx, cy), rad, rad)
        painter.setBrush(core)
        painter.drawEllipse(QPointF(cx, cy), 2.7, 2.7)
        painter.end()


class TitleBar(QWidget):
    minimize_clicked = Signal()
    maximize_clicked = Signal()
    close_clicked = Signal()

    def __init__(self, app_name: str, version: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(50)
        self._drag_offset: QPoint | None = None

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 7, 12, 6)
        lay.setSpacing(10)

        lay.addWidget(_TitleLogoMark())

        lbl_name = QLabel(app_name)
        lbl_name.setStyleSheet(
            "color: #F3F4F6; font-size: 14px; font-weight: 700; letter-spacing: 0.2px;"
        )
        lay.addWidget(lbl_name)

        lbl_ver = QLabel(f"v{version}")
        lbl_ver.setStyleSheet(
            "background-color: rgba(255, 255, 255, 0.055); color: #8B95A8; "
            "border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 5px; "
            "padding: 1px 6px; font-size: 9.8px; font-weight: 600;"
        )
        lay.addWidget(lbl_ver)

        self.status_dot = _StatusDot()
        lay.addWidget(self.status_dot)

        lay.addStretch(1)

        self.seg_mode = AnimatedSegmentedControl(
            [("edit", "Edit"), ("strip", "Strip")],
            variant="accent",
            height=30,
            font_size=9.1,
        )
        self.seg_mode.setFixedWidth(186)
        lay.addWidget(self.seg_mode)

        lay.addStretch(1)

        self.seg_lang = AnimatedSegmentedControl(
            [("en", "EN"), ("ru", "RU")],
            variant="neutral",
            height=27,
            font_size=8.5,
        )
        self.seg_lang.setFixedWidth(80)
        lay.addWidget(self.seg_lang)

        sep = QFrame()
        sep.setFixedSize(1, 16)
        sep.setStyleSheet("background-color: rgba(255, 255, 255, 0.10);")
        lay.addWidget(sep)

        self.btn_min = WindowControlButton("min")
        self.btn_max = WindowControlButton("max")
        self.btn_close = WindowControlButton("close")
        self.btn_min.clicked.connect(self.minimize_clicked.emit)
        self.btn_max.clicked.connect(self.maximize_clicked.emit)
        self.btn_close.clicked.connect(self.close_clicked.emit)

        lay.addWidget(self.btn_min)
        lay.addWidget(self.btn_max)
        lay.addWidget(self.btn_close)

    def set_maximized(self, is_max: bool) -> None:
        self.btn_max.set_kind("restore" if is_max else "max")

    def set_status_state(self, state: str) -> None:
        self.status_dot.set_state(state)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if event.position().y() <= 5.0 and not self.window().isMaximized():
                event.ignore()
                return
            win = self.window()
            handle = win.windowHandle()
            if handle is not None and hasattr(handle, "startSystemMove"):
                handle.startSystemMove()
            else:
                self._drag_offset = event.globalPosition().toPoint() - win.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.window().move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.maximize_clicked.emit()
