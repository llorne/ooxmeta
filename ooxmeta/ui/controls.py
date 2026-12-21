from datetime import datetime, timedelta
import math
from PySide6.QtCore import (
    Property,
    QDate,
    QEasingCurve,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QCalendarWidget,
    QComboBox,
    QDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..i18n import format_short_date, tr
from .icons import draw_vector_icon, render_icon
from .theme import (
    ACCENT_BOT,
    ACCENT_TOP,
    BG_CARD_BOT,
    BG_CARD_TOP,
    BORDER_OUTER,
    ERROR,
    SUCCESS,
    SUCCESS_DARK,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)


def lerp_color(c1: QColor, c2: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        int(c1.red() + (c2.red() - c1.red()) * t),
        int(c1.green() + (c2.green() - c1.green()) * t),
        int(c1.blue() + (c2.blue() - c1.blue()) * t),
        int(c1.alpha() + (c2.alpha() - c1.alpha()) * t),
    )


# ==============================================================================
# 1. SurfaceCard — Dual-border matte obsidian card (0% idle repaints)
# ==============================================================================
class SurfaceCard(QFrame):
    def __init__(self, parent: QWidget | None = None, radius: int = 13):
        super().__init__(parent)
        self._radius = radius
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFrameShape(QFrame.Shape.NoFrame)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        r = float(self._radius)

        bg = QLinearGradient(outer.topLeft(), outer.bottomLeft())
        c_top = QColor(BG_CARD_TOP)
        c_top.setAlpha(242)
        c_bot = QColor(BG_CARD_BOT)
        c_bot.setAlpha(248)
        bg.setColorAt(0.0, c_top)
        bg.setColorAt(1.0, c_bot)

        path = QPainterPath()
        path.addRoundedRect(outer, r, r)
        painter.fillPath(path, bg)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(BORDER_OUTER), 1.0))
        painter.drawPath(path)

        inner = outer.adjusted(1.0, 1.0, -1.0, -1.0)
        inner_path = QPainterPath()
        inner_path.addRoundedRect(inner, max(1.0, r - 1.0), max(1.0, r - 1.0))

        rim = QLinearGradient(inner.topLeft(), inner.bottomLeft())
        rim.setColorAt(0.0, QColor(255, 255, 255, 30))
        rim.setColorAt(0.22, QColor(255, 255, 255, 13))
        rim.setColorAt(1.0, QColor(255, 255, 255, 6))
        painter.setPen(QPen(QBrush(rim), 1.0))
        painter.drawPath(inner_path)

        painter.end()


# ==============================================================================
# 2. AnimatedSegmentedControl — Smooth gliding capsule selector
# ==============================================================================
class AnimatedSegmentedControl(QWidget):
    changed = Signal(str)

    def __init__(
        self,
        items: list[tuple[str, str]],
        parent: QWidget | None = None,
        variant: str = "accent",
        height: int = 30,
        font_size: float = 9.0,
    ):
        super().__init__(parent)
        self._items = list(items)
        self._variant = variant
        self._index = 0
        self._hover_index = -1
        self._pill_x = 3.0
        self._font_size = font_size

        self.setFixedHeight(height)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._anim = QPropertyAnimation(self, b"pillX", self)
        self._anim.setDuration(200)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_pill_x(self) -> float:
        return self._pill_x

    def _set_pill_x(self, val: float) -> None:
        self._pill_x = val
        self.update()

    pillX = Property(float, _get_pill_x, _set_pill_x)

    def _seg_width(self) -> float:
        n = max(1, len(self._items))
        return max(1.0, (self.width() - 6.0) / n)

    def _target_x(self, idx: int) -> float:
        return 3.0 + idx * self._seg_width()

    def set_labels(self, labels: list[str]) -> None:
        for i, lbl in enumerate(labels):
            if i < len(self._items):
                self._items[i] = (self._items[i][0], lbl)
        self.update()

    def set_current_key(self, key: str, animate: bool = False) -> None:
        for i, (k, _) in enumerate(self._items):
            if k == key:
                self._set_index(i, animate=animate, emit_signal=False)
                return

    def current_key(self) -> str:
        return self._items[self._index][0] if self._items else ""

    def _set_index(self, idx: int, animate: bool = True, emit_signal: bool = True) -> None:
        if idx < 0 or idx >= len(self._items):
            return
        changed = idx != self._index
        self._index = idx
        target = self._target_x(idx)
        if animate and self.width() > 20:
            self._anim.stop()
            self._anim.setStartValue(self._pill_x)
            self._anim.setEndValue(target)
            self._anim.start()
        else:
            self._anim.stop()
            self._pill_x = target
            self.update()
        if changed and emit_signal:
            self.changed.emit(self._items[idx][0])

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._anim.state() != QPropertyAnimation.State.Running:
            self._pill_x = self._target_x(self._index)

    def mouseMoveEvent(self, event) -> None:
        sw = self._seg_width()
        idx = int((event.position().x() - 3.0) / sw)
        idx = max(0, min(len(self._items) - 1, idx))
        if idx != self._hover_index:
            self._hover_index = idx
            self.update()

    def leaveEvent(self, _event) -> None:
        if self._hover_index != -1:
            self._hover_index = -1
            self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            sw = self._seg_width()
            idx = int((event.position().x() - 3.0) / sw)
            idx = max(0, min(len(self._items) - 1, idx))
            self._set_index(idx, animate=True, emit_signal=True)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        track_r = rect.height() * 0.29

        painter.setBrush(QColor(9, 11, 16, 235))
        painter.setPen(QPen(QColor(255, 255, 255, 18), 1.0))
        painter.drawRoundedRect(rect, track_r, track_r)

        sw = self._seg_width()
        pill_rect = QRectF(self._pill_x, 3.0, sw, self.height() - 6.0)
        pill_r = pill_rect.height() * 0.27

        if self._hover_index != -1 and self._hover_index != self._index:
            hr = QRectF(self._target_x(self._hover_index), 3.0, sw, self.height() - 6.0)
            painter.setBrush(QColor(255, 255, 255, 10))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(hr, pill_r, pill_r)

        if self._variant == "accent":
            p_grad = QLinearGradient(pill_rect.topLeft(), pill_rect.bottomLeft())
            p_grad.setColorAt(0.0, QColor("#3B82F6"))
            p_grad.setColorAt(1.0, QColor("#235CE2"))
            painter.setBrush(p_grad)
            painter.setPen(QPen(QColor(147, 197, 253, 85), 0.9))
            painter.drawRoundedRect(pill_rect, pill_r, pill_r)
        else:
            p_grad = QLinearGradient(pill_rect.topLeft(), pill_rect.bottomLeft())
            p_grad.setColorAt(0.0, QColor("#2B3142"))
            p_grad.setColorAt(1.0, QColor("#1F2432"))
            painter.setBrush(p_grad)
            painter.setPen(QPen(QColor(255, 255, 255, 32), 0.9))
            painter.drawRoundedRect(pill_rect, pill_r, pill_r)

        font = QFont(self.font())
        font.setPointSizeF(self._font_size)
        for i, (_, label) in enumerate(self._items):
            seg_rect = QRectF(self._target_x(i), 0.0, sw, float(self.height()))
            is_active = i == self._index
            font.setWeight(QFont.Weight.DemiBold if is_active else QFont.Weight.Medium)
            painter.setFont(font)
            if is_active:
                painter.setPen(QColor("#FFFFFF"))
            elif i == self._hover_index:
                painter.setPen(QColor("#D1D5DB"))
            else:
                painter.setPen(QColor("#8B95A8"))
            painter.drawText(seg_rect, Qt.AlignmentFlag.AlignCenter, label)

        painter.end()


# ==============================================================================
# 3. ToggleSwitch & ToggleRow
# ==============================================================================
class ToggleSwitch(QAbstractButton):
    def __init__(self, parent: QWidget | None = None, checked: bool = False):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self._knob_pos = 1.0 if checked else 0.0
        self._hovered = False

        self.setFixedSize(36, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._anim = QPropertyAnimation(self, b"knobPos", self)
        self._anim.setDuration(165)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate_to_state)

    def _get_knob(self) -> float:
        return self._knob_pos

    def _set_knob(self, val: float) -> None:
        self._knob_pos = val
        self.update()

    knobPos = Property(float, _get_knob, _set_knob)

    def setCheckedSilent(self, checked: bool) -> None:
        self.blockSignals(True)
        self.setChecked(checked)
        self._anim.stop()
        self._knob_pos = 1.0 if checked else 0.0
        self.blockSignals(False)
        self.update()

    def _animate_to_state(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._knob_pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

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

        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        r = rect.height() / 2.0

        off_bg = QColor("#222634" if self._hovered else "#1A1E2A")
        on_bg = QColor("#3B82F6" if self._hovered else "#2C6BF0")
        track_col = lerp_color(off_bg, on_bg, self._knob_pos)

        off_border = QColor("#394258" if self._hovered else "#2D3446")
        on_border = QColor(147, 197, 253, 120)
        border_col = lerp_color(off_border, on_border, self._knob_pos)

        painter.setBrush(track_col)
        painter.setPen(QPen(border_col, 1.0))
        painter.drawRoundedRect(rect, r, r)

        pad = 2.8
        knob_d = rect.height() - 2.0 * pad
        travel = rect.width() - 2.0 * pad - knob_d
        kx = rect.x() + pad + travel * self._knob_pos
        ky = rect.y() + pad

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 75))
        painter.drawEllipse(QRectF(kx, ky + 0.9, knob_d, knob_d))

        knob_col = lerp_color(QColor("#CBD5E1"), QColor("#FFFFFF"), self._knob_pos)
        painter.setBrush(knob_col)
        painter.drawEllipse(QRectF(kx, ky, knob_d, knob_d))

        painter.end()


class ToggleRow(QWidget):
    toggled = Signal(bool)

    def __init__(self, text: str = "", checked: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 1, 0, 1)
        lay.setSpacing(10)

        self.label = QLabel(text)
        self.label.setStyleSheet("color: #CBD5E1; font-size: 11.4px;")
        self.label.setWordWrap(False)

        self.switch = ToggleSwitch(self, checked=checked)
        self.switch.toggled.connect(self.toggled.emit)

        lay.addWidget(self.label, 1)
        lay.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def setText(self, text: str) -> None:
        self.label.setText(text)

    def isChecked(self) -> bool:
        return self.switch.isChecked()

    def setChecked(self, val: bool) -> None:
        self.switch.setCheckedSilent(val)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.switch.toggle()


# ==============================================================================
# 4. SculptedLineEdit, DateTimePickerPopup & DateLineEdit
# ==============================================================================
class SculptedLineEdit(QLineEdit):
    def __init__(self, text: str = "", mono: bool = False, height: int = 29, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setFixedHeight(height)
        self.setProperty("invalid", False)
        self.setProperty("mono", mono)
        self._right_pad = 0

        self._shake_anim = QVariantAnimation(self)
        self._shake_anim.setDuration(240)
        self._shake_anim.setStartValue(0.0)
        self._shake_anim.setEndValue(1.0)
        self._shake_anim.valueChanged.connect(self._on_shake_tick)
        self._shake_anim.finished.connect(self._reset_margins)

        self.textEdited.connect(lambda _t: self.set_invalid(False))

    def set_right_padding(self, px: int) -> None:
        self._right_pad = px
        self.setTextMargins(0, 0, px, 0)

    def set_invalid(self, invalid: bool, shake: bool = False) -> None:
        if bool(self.property("invalid")) != invalid:
            self.setProperty("invalid", invalid)
            self.style().unpolish(self)
            self.style().polish(self)
            self.update()
        if invalid and shake:
            self._shake_anim.stop()
            self._shake_anim.start()

    def _on_shake_tick(self, progress: float) -> None:
        amp = 4.5 * (1.0 - float(progress))
        dx = int(round(math.sin(float(progress) * math.pi * 5.0) * amp))
        self.setTextMargins(max(0, dx), 0, self._right_pad + max(0, -dx), 0)

    def _reset_margins(self) -> None:
        self.setTextMargins(0, 0, self._right_pad, 0)


class DateTimePickerPopup(QFrame):
    date_selected = Signal(object)  # datetime

    def __init__(self, lang: str = "en", parent: QWidget | None = None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self._lang = lang
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(292)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(10)

        self.calendar = QCalendarWidget()
        self.calendar.setGridVisible(False)
        self.calendar.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        self.calendar.setMinimumDate(QDate(1980, 1, 1))
        self.calendar.setMaximumDate(QDate(2099, 12, 31))
        self.calendar.setFixedHeight(206)
        outer.addWidget(self.calendar)

        time_row = QHBoxLayout()
        time_row.setSpacing(6)
        self.lbl_time = QLabel(tr(lang, "cal_time"))
        self.lbl_time.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11.5px; font-weight: 500;")
        time_row.addWidget(self.lbl_time)
        time_row.addStretch(1)

        self.spn_hour = QSpinBox()
        self.spn_hour.setRange(0, 23)
        self.spn_hour.setWrapping(True)
        self.spn_hour.setFixedSize(56, 28)

        colon = QLabel(":")
        colon.setStyleSheet(f"color: {TEXT_MUTED}; font-weight: 700;")

        self.spn_min = QSpinBox()
        self.spn_min.setRange(0, 59)
        self.spn_min.setWrapping(True)
        self.spn_min.setFixedSize(56, 28)

        time_row.addWidget(self.spn_hour)
        time_row.addWidget(colon)
        time_row.addWidget(self.spn_min)
        outer.addLayout(time_row)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.btn_now = PillButton(tr(lang, "cal_now"), variant="ghost", height=27)
        self.btn_now.clicked.connect(self._set_now)
        self.btn_apply = PillButton(tr(lang, "cal_apply"), variant="accent_soft", height=27)
        self.btn_apply.clicked.connect(self._apply)
        act_row.addWidget(self.btn_now)
        act_row.addStretch(1)
        act_row.addWidget(self.btn_apply)
        outer.addLayout(act_row)

    def set_datetime(self, dt: datetime) -> None:
        self.calendar.setSelectedDate(QDate(dt.year, dt.month, dt.day))
        self.spn_hour.setValue(dt.hour)
        self.spn_min.setValue(dt.minute)

    def _set_now(self) -> None:
        self.set_datetime(datetime.now())

    def _apply(self) -> None:
        qd = self.calendar.selectedDate()
        tz = datetime.now().astimezone().tzinfo
        dt = datetime(qd.year(), qd.month(), qd.day(), self.spn_hour.value(), self.spn_min.value(), 0, tzinfo=tz)
        self.date_selected.emit(dt)
        self.close()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setBrush(QColor("#141722"))
        painter.setPen(QPen(QColor("#30384D"), 1.0))
        painter.drawRoundedRect(rect, 12.0, 12.0)
        painter.end()


class DateLineEdit(SculptedLineEdit):
    """Date/time input with an embedded calendar picker trigger."""

    def __init__(self, height: int = 29, parent: QWidget | None = None):
        super().__init__(mono=True, height=height, parent=parent)
        self._lang = "en"
        self.set_right_padding(26)

        self._btn_cal = QPushButton(self)
        self._btn_cal.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_cal.setFixedSize(24, height - 4)
        self._btn_cal.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                border: none;
                border-radius: 5px;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.08);
            }
            QPushButton:disabled {
                opacity: 0.35;
            }
            """
        )
        self._btn_cal.setIcon(render_icon("calendar", size=13, color="#8E98AC", stroke=1.6))
        self._btn_cal.setIconSize(QSize(13, 13))
        self._btn_cal.clicked.connect(self._open_picker)

    def set_language(self, lang: str) -> None:
        self._lang = lang
        self._btn_cal.setToolTip(tr(lang, "cal_tooltip"))

    def setEnabled(self, enabled: bool) -> None:
        super().setEnabled(enabled)
        self._btn_cal.setVisible(enabled)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._btn_cal.move(self.width() - self._btn_cal.width() - 3, (self.height() - self._btn_cal.height()) // 2)

    def _open_picker(self) -> None:
        from ..core import parse_local_dt

        try:
            current_dt = parse_local_dt(self.text())
        except ValueError:
            current_dt = datetime.now().astimezone()

        popup = DateTimePickerPopup(lang=self._lang, parent=self)
        popup.set_datetime(current_dt)
        popup.date_selected.connect(self._on_picked)
        pos = self.mapToGlobal(QPoint(0, self.height() + 4))
        screen = self.screen()
        if screen is not None:
            avail = screen.availableGeometry()
            if pos.x() + popup.width() > avail.right():
                pos.setX(avail.right() - popup.width() - 8)
            if pos.y() + 290 > avail.bottom():
                pos.setY(self.mapToGlobal(QPoint(0, -296)).y())
        popup.move(pos)
        popup.show()

    def _on_picked(self, dt: datetime) -> None:
        self.setText(dt.strftime("%Y-%m-%d %H:%M"))
        self.set_invalid(False)
        self.textEdited.emit(self.text())


# ==============================================================================
# 5. SculptedComboBox & PillButton
# ==============================================================================
class SculptedComboBox(QComboBox):
    def __init__(self, height: int = 29, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        view = QListView(self)
        view.setSpacing(2)
        self.setView(view)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        icon_rect = QRectF(self.width() - 23.0, (self.height() - 12.0) / 2.0, 12.0, 12.0)
        draw_vector_icon(painter, "chevron", icon_rect, QColor("#9CA3AF"), stroke=1.7)
        painter.end()


class PillButton(QPushButton):
    def __init__(
        self,
        text: str = "",
        icon_name: str | None = None,
        variant: str = "secondary",
        height: int = 26,
        parent: QWidget | None = None,
    ):
        super().__init__(text, parent)
        self._icon_name = icon_name
        self._variant = variant
        self.setFixedHeight(height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._apply_style()

    def set_icon_name(self, icon_name: str) -> None:
        self._icon_name = icon_name
        self._apply_style()

    def _apply_style(self) -> None:
        if self._variant == "accent_soft":
            self.setStyleSheet(
                """
                QPushButton {
                    background-color: rgba(59, 130, 246, 0.16);
                    color: #93C5FD;
                    border: 1px solid rgba(96, 165, 250, 0.34);
                    border-radius: 7px;
                    padding: 0px 10px;
                    font-size: 11.2px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: rgba(59, 130, 246, 0.28);
                    color: #FFFFFF;
                    border: 1px solid rgba(147, 197, 253, 0.54);
                }
                QPushButton:pressed {
                    background-color: rgba(37, 99, 235, 0.36);
                }
                QPushButton:disabled {
                    background-color: rgba(255, 255, 255, 0.03);
                    color: #525B6D;
                    border: 1px solid rgba(255, 255, 255, 0.06);
                }
                """
            )
            icon_col = "#93C5FD"
        elif self._variant == "ghost":
            self.setStyleSheet(
                """
                QPushButton {
                    background-color: transparent;
                    color: #8B95A8;
                    border: 1px solid transparent;
                    border-radius: 7px;
                    padding: 0px 8px;
                    font-size: 11.2px;
                    font-weight: 500;
                }
                QPushButton:hover {
                    background-color: rgba(255, 255, 255, 0.06);
                    color: #E5E7EB;
                    border: 1px solid rgba(255, 255, 255, 0.08);
                }
                QPushButton:pressed {
                    background-color: rgba(255, 255, 255, 0.09);
                }
                QPushButton:disabled {
                    color: #464E5E;
                }
                """
            )
            icon_col = "#9CA3AF"
        else:
            self.setStyleSheet(
                """
                QPushButton {
                    background-color: rgba(255, 255, 255, 0.055);
                    color: #D1D5DB;
                    border: 1px solid rgba(255, 255, 255, 0.09);
                    border-radius: 7px;
                    padding: 0px 10px;
                    font-size: 11.2px;
                    font-weight: 500;
                }
                QPushButton:hover {
                    background-color: rgba(255, 255, 255, 0.10);
                    color: #FFFFFF;
                    border: 1px solid rgba(255, 255, 255, 0.16);
                }
                QPushButton:pressed {
                    background-color: rgba(255, 255, 255, 0.04);
                }
                QPushButton:disabled {
                    background-color: rgba(255, 255, 255, 0.025);
                    color: #4F5768;
                    border: 1px solid rgba(255, 255, 255, 0.05);
                }
                """
            )
            icon_col = "#CBD5E1"

        if self._icon_name:
            self.setIcon(render_icon(self._icon_name, size=13, color=icon_col, stroke=1.7))
            self.setIconSize(QSize(13, 13))


# ==============================================================================
# 6. TimelineScaleBar — Zoom scale selector (7d / 30d / 1y / 5y)
# ==============================================================================
class TimelineScaleBar(QWidget):
    scale_changed = Signal(str)  # "7d" | "30d" | "1y" | "5y"

    SCALES = [
        ("7d", "scale_7d"),
        ("30d", "scale_30d"),
        ("1y", "scale_1y"),
        ("5y", "scale_5y"),
    ]

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._active = "30d"
        self._buttons: list[tuple[str, str, QPushButton]] = []

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5)

        self.lbl_scale = QLabel("Scale")
        self.lbl_scale.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 10px; font-weight: 600;")
        lay.addWidget(self.lbl_scale)

        for key, i18n_key in self.SCALES:
            btn = QPushButton("")
            btn.setFixedHeight(21)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c, k=key: self._select(k, emit_signal=True))
            lay.addWidget(btn)
            self._buttons.append((key, i18n_key, btn))

        lay.addStretch(1)
        self.lbl_hint = QLabel("")
        self.lbl_hint.setStyleSheet("color: #60A5FA; font-size: 10.2px; font-weight: 500;")
        lay.addWidget(self.lbl_hint)

        self._refresh_styles()

    def _select(self, key: str, emit_signal: bool = False) -> None:
        if key == self._active:
            return
        self._active = key
        self._refresh_styles()
        if emit_signal:
            self.scale_changed.emit(key)

    def set_scale(self, key: str) -> None:
        self._select(key, emit_signal=False)

    def set_summary(self, text: str) -> None:
        self.lbl_hint.setText(text)

    def set_language(self, lang: str) -> None:
        self.lbl_scale.setText(tr(lang, "lbl_scale"))
        for _, i18n_key, btn in self._buttons:
            btn.setText(tr(lang, i18n_key))

    def _refresh_styles(self) -> None:
        for key, _, btn in self._buttons:
            if key == self._active:
                btn.setStyleSheet(
                    """
                    QPushButton {
                        background-color: rgba(59, 130, 246, 0.22);
                        color: #93C5FD;
                        border: 1px solid rgba(96, 165, 250, 0.48);
                        border-radius: 5px;
                        padding: 0px 8px;
                        font-size: 10px;
                        font-weight: 700;
                    }
                    """
                )
            else:
                btn.setStyleSheet(
                    """
                    QPushButton {
                        background-color: rgba(255, 255, 255, 0.04);
                        color: #8B95A8;
                        border: 1px solid rgba(255, 255, 255, 0.07);
                        border-radius: 5px;
                        padding: 0px 8px;
                        font-size: 10px;
                        font-weight: 500;
                    }
                    QPushButton:hover {
                        background-color: rgba(255, 255, 255, 0.09);
                        color: #E5E7EB;
                    }
                    """
                )


# ==============================================================================
# 7. InteractiveTimelineSlider — Multi-scale (7d / 30d / 1y / 5y) draggable slider
# ==============================================================================
class InteractiveTimelineSlider(QWidget):
    random_range_changed = Signal(int, int)  # (days_min, days_max)
    manual_dates_changed = Signal(object, object)  # (created_dt, modified_dt)
    scale_auto_changed = Signal(str)  # notifies TimelineScaleBar when auto-zoomed

    SCALE_DAYS = {
        "7d": 7.0,
        "30d": 30.0,
        "1y": 365.0,
        "5y": 1825.0,
    }

    def __init__(self, mono_font: str = "Consolas", parent: QWidget | None = None):
        super().__init__(parent)
        self._mono_font = mono_font
        self._lang = "en"
        self._mode = "random"  # "random" | "manual"
        self._scale_key = "30d"
        self._keep_created = False
        self._is_error = False

        # Random state
        self._days_min = 3
        self._days_max = 4
        self._hour_start = 10
        self._hour_end = 23
        self._near_now = True

        # Manual state
        now = datetime.now().astimezone()
        self._man_created = now - timedelta(days=3)
        self._man_modified = now - timedelta(minutes=15)

        self._pos_left = 1.0 - (4.0 / 30.0)
        self._pos_right = 1.0 - (3.0 / 30.0)

        self._dragging: str | None = None
        self._hovered_handle: str | None = None

        self.setFixedHeight(60)
        self.setMouseTracking(True)

    def _max_days(self) -> float:
        return self.SCALE_DAYS.get(self._scale_key, 30.0)

    def set_language(self, lang: str) -> None:
        self._lang = lang
        self.update()

    def set_scale(self, scale_key: str) -> None:
        if scale_key in self.SCALE_DAYS and scale_key != self._scale_key:
            self._scale_key = scale_key
            self._recompute_positions()
            self.update()

    def _auto_expand_scale(self, required_days: float) -> None:
        if required_days <= self._max_days():
            return
        for key in ("7d", "30d", "1y", "5y"):
            if required_days <= self.SCALE_DAYS[key]:
                self._scale_key = key
                self.scale_auto_changed.emit(key)
                return
        if self._scale_key != "5y":
            self._scale_key = "5y"
            self.scale_auto_changed.emit("5y")

    def _recompute_positions(self) -> None:
        md = self._max_days()
        if self._mode == "random":
            self._pos_left = max(0.0, min(1.0, 1.0 - min(self._days_max, md) / md))
            self._pos_right = max(self._pos_left, min(1.0, 1.0 - min(self._days_min, md) / md))
        else:
            now = datetime.now().astimezone()
            c_days = max(0.0, (now - self._man_created).total_seconds() / 86400.0)
            m_days = max(0.0, (now - self._man_modified).total_seconds() / 86400.0)
            self._pos_left = max(0.0, min(1.0, 1.0 - min(c_days, md) / md))
            self._pos_right = max(self._pos_left, min(1.0, 1.0 - min(m_days, md) / md))

    def set_random_state(
        self,
        d_min: int | None,
        d_max: int | None,
        h_start: int | None,
        h_end: int | None,
        near_now: bool,
        keep_created: bool = False,
    ) -> None:
        self._mode = "random"
        self._near_now = near_now
        self._keep_created = keep_created
        valid = (
            h_start is not None
            and h_end is not None
            and 0 <= h_start <= h_end <= 23
            and (keep_created or (d_min is not None and d_max is not None and 0 <= d_min <= d_max <= 3650))
        )
        self._is_error = not valid
        if valid:
            self._hour_start = h_start
            self._hour_end = h_end
            if not keep_created and d_min is not None and d_max is not None:
                self._days_min = d_min
                self._days_max = d_max
                self._auto_expand_scale(float(d_max))
            self._recompute_positions()
        self.update()

    def set_manual_state(
        self,
        created_dt: datetime | None,
        modified_dt: datetime | None,
        keep_created: bool = False,
    ) -> None:
        self._mode = "manual"
        self._keep_created = keep_created
        if modified_dt is None or (not keep_created and created_dt is None):
            self._is_error = True
            self.update()
            return
        if created_dt is not None and modified_dt < created_dt:
            self._is_error = True
            self.update()
            return
        self._is_error = False
        self._man_modified = modified_dt
        if created_dt is not None:
            self._man_created = created_dt
        now = datetime.now().astimezone()
        max_ago = max(
            0.0,
            (now - self._man_created).total_seconds() / 86400.0 if created_dt else 0.0,
            (now - self._man_modified).total_seconds() / 86400.0,
        )
        self._auto_expand_scale(max_ago)
        self._recompute_positions()
        self.update()

    def _track_bounds(self) -> tuple[float, float, float]:
        return 16.0, float(self.width() - 16.0), 30.0

    def _pos_to_x(self, pos: float) -> float:
        x0, x1, _ = self._track_bounds()
        return x0 + max(0.0, min(1.0, pos)) * (x1 - x0)

    def _x_to_pos(self, x: float) -> float:
        x0, x1, _ = self._track_bounds()
        return max(0.0, min(1.0, (x - x0) / max(1.0, x1 - x0)))

    def _hit_handle(self, pt: QPointF) -> str | None:
        if self._mode == "random" and self._keep_created:
            return None
        _, _, y = self._track_bounds()
        if abs(pt.y() - y) > 16.0:
            return None
        xl = self._pos_to_x(self._pos_left)
        xr = self._pos_to_x(self._pos_right)
        dl = abs(pt.x() - xl)
        dr = abs(pt.x() - xr)
        if self._keep_created:
            return "right" if dr <= 15.0 else None
        if dl <= 14.0 and dr <= 14.0:
            if abs(xl - xr) < 3.0:
                return "left" if pt.x() <= xl else "right"
            return "left" if dl <= dr else "right"
        if dl <= 14.0:
            return "left"
        if dr <= 14.0:
            return "right"
        return None

    def mouseMoveEvent(self, event) -> None:
        pt = event.position()
        if self._dragging is not None:
            self._apply_drag(self._x_to_pos(pt.x()))
            return
        hit = self._hit_handle(pt)
        if hit != self._hovered_handle:
            self._hovered_handle = hit
            if self._mode == "random" and self._keep_created:
                self.unsetCursor()
            else:
                self.setCursor(Qt.CursorShape.SizeHorCursor if hit else Qt.CursorShape.PointingHandCursor)
            self.update()

    def leaveEvent(self, _event) -> None:
        if self._dragging is None and self._hovered_handle is not None:
            self._hovered_handle = None
            self.unsetCursor()
            self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._mode == "random" and self._keep_created:
            return
        pt = event.position()
        hit = self._hit_handle(pt)
        if hit is None:
            if self._keep_created:
                hit = "right"
            else:
                pos = self._x_to_pos(pt.x())
                hit = "left" if abs(pos - self._pos_left) <= abs(pos - self._pos_right) else "right"
        self._dragging = hit
        self._hovered_handle = hit
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self._apply_drag(self._x_to_pos(pt.x()))

    def mouseReleaseEvent(self, event) -> None:
        if self._dragging is not None:
            self._dragging = None
            self.update()
        super().mouseReleaseEvent(event)

    def _apply_drag(self, pos: float) -> None:
        self._is_error = False
        md = self._max_days()
        if self._mode == "random":
            days_val = int(round((1.0 - pos) * md))
            days_val = max(0, min(int(md), days_val))
            if self._dragging == "left":
                self._days_max = max(days_val, self._days_min)
            else:
                self._days_min = min(days_val, self._days_max)
            self._recompute_positions()
            self.update()
            self.random_range_changed.emit(self._days_min, self._days_max)
        else:
            now = datetime.now().astimezone().replace(second=0, microsecond=0)
            if self._scale_key == "7d":
                step_mins = 15
                mins_ago = round(((1.0 - pos) * md * 1440.0) / step_mins) * step_mins
                mins_ago = max(1, min(int(md * 1440.0), int(mins_ago)))
                cand_dt = now - timedelta(minutes=mins_ago)
            elif self._scale_key == "30d":
                step_mins = 60
                mins_ago = round(((1.0 - pos) * md * 1440.0) / step_mins) * step_mins
                mins_ago = max(1, min(int(md * 1440.0), int(mins_ago)))
                cand_dt = now - timedelta(minutes=mins_ago)
            else:
                # For 1y / 5y scales, step cleanly by days while preserving current handle's time-of-day
                ref_dt = self._man_created if self._dragging == "left" else self._man_modified
                days_ago = int(round((1.0 - pos) * md))
                days_ago = max(0, min(int(md), days_ago))
                target_day = (now - timedelta(days=days_ago)).date()
                cand_dt = datetime(
                    target_day.year, target_day.month, target_day.day,
                    ref_dt.hour, ref_dt.minute, 0, tzinfo=now.tzinfo,
                )
                if cand_dt > now:
                    cand_dt = now - timedelta(minutes=5)

            if self._dragging == "left":
                if cand_dt > self._man_modified:
                    cand_dt = self._man_modified
                self._man_created = cand_dt
            else:
                if cand_dt < self._man_created:
                    cand_dt = self._man_created
                self._man_modified = cand_dt

            self._recompute_positions()
            self.update()
            self.manual_dates_changed.emit(self._man_created, self._man_modified)

    def _active_tooltip_text(self, handle: str) -> str:
        now = datetime.now().astimezone()
        show_yr = self._scale_key in ("1y", "5y")
        if self._mode == "random":
            d = self._days_max if handle == "left" else self._days_min
            dt = now - timedelta(days=d)
            date_part = format_short_date(dt, self._lang, include_time=False, include_year=show_yr)
            if d == 0:
                return f"{tr(self._lang, 'tl_today')} ({date_part})"
            return f"{tr(self._lang, 'tl_days_ago', d=d)} \u00b7 {date_part}"
        dt = self._man_created if handle == "left" else self._man_modified
        return format_short_date(dt, self._lang, include_time=not show_yr, include_year=show_yr)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        x0, x1, y = self._track_bounds()

        box = QRectF(rect.x(), 17.0, rect.width(), rect.height() - 17.0)
        painter.setBrush(QColor(10, 12, 17, 195))
        border_col = QColor(239, 68, 68, 145) if self._is_error else QColor(255, 255, 255, 14)
        painter.setPen(QPen(border_col, 1.0))
        painter.drawRoundedRect(box, 9.0, 9.0)

        # Base track rail + subtle graduation ticks
        painter.setPen(QPen(QColor(255, 255, 255, 24), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(x0, y), QPointF(x1, y))

        painter.setPen(QPen(QColor(255, 255, 255, 24), 1.0))
        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            tx = x0 + (x1 - x0) * frac
            tick_h = 4.5 if frac in (0.0, 0.5, 1.0) else 2.8
            painter.drawLine(QPointF(tx, y - tick_h), QPointF(tx, y + tick_h))

        xl = self._pos_to_x(self._pos_left)
        xr = self._pos_to_x(self._pos_right)

        # Active span segment
        if self._is_error:
            t_grad = QLinearGradient(xl, y, max(xl + 1.0, xr), y)
            t_grad.setColorAt(0.0, QColor(239, 68, 68, 200))
            t_grad.setColorAt(1.0, QColor(248, 113, 113, 220))
        else:
            t_grad = QLinearGradient(xl, y, max(xl + 1.0, xr), y)
            t_grad.setColorAt(0.0, QColor("#3B82F6" if not self._keep_created else "#475569"))
            t_grad.setColorAt(1.0, QColor("#34D399" if self._mode == "manual" else "#60A5FA"))
        painter.setPen(QPen(QBrush(t_grad), 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(xl, y), QPointF(xr, y))

        def _draw_handle(cx: float, color: QColor, active: bool, locked: bool = False) -> None:
            if locked:
                painter.setBrush(QColor("#141822"))
                painter.setPen(QPen(QColor("#475569"), 1.6))
                painter.drawEllipse(QPointF(cx, y), 4.4, 4.4)
                return
            if active:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(color.red(), color.green(), color.blue(), 65))
                painter.drawEllipse(QPointF(cx, y), 10.0, 10.0)
            r_knob = 6.0 if active else 5.0
            painter.setBrush(QColor("#0D1017"))
            painter.setPen(QPen(color, 2.2))
            painter.drawEllipse(QPointF(cx, y), r_knob, r_knob)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#FFFFFF") if active else color)
            painter.drawEllipse(QPointF(cx, y), 2.0, 2.0)

        left_col = QColor(ERROR) if self._is_error else QColor("#60A5FA")
        right_col = QColor(ERROR) if self._is_error else QColor("#34D399" if self._mode == "manual" else "#93C5FD")

        if not (self._mode == "random" and self._keep_created):
            _draw_handle(
                xl,
                left_col,
                self._dragging == "left" or self._hovered_handle == "left",
                locked=self._keep_created,
            )
            _draw_handle(
                xr,
                right_col,
                self._dragging == "right" or self._hovered_handle == "right",
                locked=False,
            )

        # Floating tooltip capsule above active/hovered handle
        active_h = self._dragging or self._hovered_handle
        if active_h is not None and not self._is_error:
            tip_text = self._active_tooltip_text(active_h)
            tip_font = QFont(self._mono_font)
            tip_font.setPointSizeF(7.6)
            tip_font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(tip_font)
            fm = QFontMetrics(tip_font)
            tw = fm.horizontalAdvance(tip_text) + 14.0
            th = 16.0
            hx = xl if active_h == "left" else xr
            tx = max(2.0, min(float(self.width()) - tw - 2.0, hx - tw / 2.0))
            tip_rect = QRectF(tx, 0.5, tw, th)
            painter.setBrush(QColor("#1B2130"))
            accent_c = left_col if active_h == "left" else right_col
            painter.setPen(QPen(QColor(accent_c.red(), accent_c.green(), accent_c.blue(), 165), 0.9))
            painter.drawRoundedRect(tip_rect, 5.0, 5.0)
            painter.setPen(QColor("#F3F4F6"))
            painter.drawText(tip_rect, Qt.AlignmentFlag.AlignCenter, tip_text)

        # Clear axis labels directly beneath track (-30d / -15d / Today, or -5y / -2.5y / Today)
        axis_parts = tr(self._lang, f"tl_axis_{self._scale_key}").split("|")
        a_font = QFont(self._mono_font)
        a_font.setPointSizeF(7.5)
        painter.setFont(a_font)
        painter.setPen(QColor("#6E788C"))
        ly = 41.0
        lh = 14.0
        if len(axis_parts) == 3:
            painter.drawText(QRectF(12.0, ly, rect.width() * 0.34, lh), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, axis_parts[0])
            painter.drawText(QRectF(rect.width() * 0.33, ly, rect.width() * 0.34, lh), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, axis_parts[1])
            painter.drawText(QRectF(rect.width() * 0.66, ly, rect.width() * 0.34 - 12.0, lh), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, axis_parts[2])

        painter.end()


# ==============================================================================
# 8. PresetBar & SavePresetDialog
# ==============================================================================
class SavePresetDialog(QDialog):
    def __init__(self, lang: str = "en", parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(310, 134)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        lbl_title = QLabel(tr(lang, "preset_dlg_title"))
        lbl_title.setStyleSheet("color: #F3F4F6; font-size: 13px; font-weight: 600;")
        lay.addWidget(lbl_title)

        self.ent_name = SculptedLineEdit(height=32)
        self.ent_name.setPlaceholderText(tr(lang, "preset_dlg_placeholder"))
        self.ent_name.returnPressed.connect(self._on_accept)
        lay.addWidget(self.ent_name)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        btn_cancel = PillButton(tr(lang, "btn_cancel"), variant="ghost", height=28)
        btn_cancel.clicked.connect(self.reject)
        btn_save = PillButton(tr(lang, "btn_save"), variant="accent_soft", height=28)
        btn_save.clicked.connect(self._on_accept)
        row.addWidget(btn_cancel)
        row.addWidget(btn_save)
        lay.addLayout(row)

    def _on_accept(self) -> None:
        if not self.ent_name.text().strip():
            self.ent_name.set_invalid(True, shake=True)
            return
        self.accept()

    def preset_name(self) -> str:
        return self.ent_name.text().strip()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setBrush(QColor("#151823"))
        painter.setPen(QPen(QColor("#323A50"), 1.0))
        painter.drawRoundedRect(rect, 12.0, 12.0)
        painter.end()


class _PresetPill(QWidget):
    clicked = Signal(str)
    delete_clicked = Signal(str)

    def __init__(self, key: str, label: str, removable: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.key = key
        self._label = label
        self._removable = removable
        self._active = False
        self._hovered = False
        self._del_hovered = False

        self.setFixedHeight(25)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._recalc_width()

    def set_active(self, active: bool) -> None:
        if self._active != active:
            self._active = active
            self.update()

    def _recalc_width(self) -> None:
        font = QFont(self.font())
        font.setPointSizeF(8.3)
        font.setWeight(QFont.Weight.DemiBold)
        fm = QFontMetrics(font)
        extra = 32 if self._removable else 18
        self.setFixedWidth(fm.horizontalAdvance(self._label) + extra)

    def _del_rect(self) -> QRectF:
        return QRectF(self.width() - 18.0, (self.height() - 14.0) / 2.0, 14.0, 14.0)

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self._del_hovered = False
        self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._removable:
            dh = self._del_rect().contains(event.position())
            if dh != self._del_hovered:
                self._del_hovered = dh
                self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._removable and self._del_rect().contains(event.position()):
                self.delete_clicked.emit(self.key)
            else:
                self.clicked.emit(self.key)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._active:
            painter.setBrush(QColor(59, 130, 246, 46))
            painter.setPen(QPen(QColor(96, 165, 250, 135), 1.0))
            txt_col = QColor("#BFDBFE")
        elif self._hovered:
            painter.setBrush(QColor(255, 255, 255, 16))
            painter.setPen(QPen(QColor(255, 255, 255, 34), 1.0))
            txt_col = QColor("#F3F4F6")
        else:
            painter.setBrush(QColor(255, 255, 255, 9))
            painter.setPen(QPen(QColor(255, 255, 255, 18), 1.0))
            txt_col = QColor("#9CA3AF")
        painter.drawRoundedRect(rect, 7.0, 7.0)

        font = QFont(self.font())
        font.setPointSizeF(8.3)
        font.setWeight(QFont.Weight.DemiBold if self._active else QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(txt_col)
        text_rect = QRectF(8.0, 0.0, self.width() - (26.0 if self._removable else 16.0), float(self.height()))
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._label)

        if self._removable:
            dr = self._del_rect()
            if self._del_hovered:
                painter.setBrush(QColor(239, 68, 68, 55))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(dr)
                ic = QColor("#FCA5A5")
            else:
                ic = QColor("#7C8598")
            draw_vector_icon(painter, "close", dr.adjusted(3.2, 3.2, -3.2, -3.2), ic, stroke=1.4)

        painter.end()


class PresetBar(QWidget):
    preset_selected = Signal(str)
    preset_save_requested = Signal()
    preset_delete_requested = Signal(str)

    BUILTIN_ORDER = [
        ("study_3_4d", "preset_study_3_4d"),
        ("today", "preset_today"),
        ("anonymous", "preset_anonymous"),
    ]

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._pills: list[_PresetPill] = []

        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(2, 0, 2, 0)
        self._lay.setSpacing(6)

        self.lbl_hdr = QLabel("PRESETS")
        self.lbl_hdr.setStyleSheet(
            f"color: {TEXT_MUTED}; font-size: 9.5px; font-weight: 700; letter-spacing: 1.0px;"
        )
        self._lay.addWidget(self.lbl_hdr)

        self._pills_host = QWidget()
        self._pills_lay = QHBoxLayout(self._pills_host)
        self._pills_lay.setContentsMargins(0, 0, 0, 0)
        self._pills_lay.setSpacing(5)
        self._lay.addWidget(self._pills_host)
        self._lay.addStretch(1)

        self.btn_save = PillButton("", icon_name="plus", variant="secondary", height=25)
        self.btn_save.setFixedWidth(28)
        self.btn_save.clicked.connect(self.preset_save_requested.emit)
        self._lay.addWidget(self.btn_save)

    def rebuild(self, lang: str, custom_names: list[str], active_key: str) -> None:
        self.lbl_hdr.setText(tr(lang, "presets_header"))
        self.btn_save.setToolTip(tr(lang, "preset_save_tooltip"))

        for pill in self._pills:
            self._pills_lay.removeWidget(pill)
            pill.deleteLater()
        self._pills.clear()

        for key, i18n_key in self.BUILTIN_ORDER:
            p = _PresetPill(key, tr(lang, i18n_key), removable=False)
            p.set_active(key == active_key)
            p.clicked.connect(self.preset_selected.emit)
            self._pills_lay.addWidget(p)
            self._pills.append(p)

        for name in custom_names[:4]:
            key = f"custom:{name}"
            p = _PresetPill(key, name, removable=True)
            p.set_active(key == active_key)
            p.clicked.connect(self.preset_selected.emit)
            p.delete_clicked.connect(self.preset_delete_requested.emit)
            self._pills_lay.addWidget(p)
            self._pills.append(p)

    def set_active(self, active_key: str) -> None:
        for p in self._pills:
            p.set_active(p.key == active_key)


# ==============================================================================
# 9. LuminousActionButton & ToastOverlay
# ==============================================================================
class LuminousActionButton(QAbstractButton):
    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setText(text)
        self.setFixedHeight(44)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._hovered = False
        self._pressed = False
        self._shimmer_pos = -0.5
        self._progress: float | None = None
        self._done_text: str | None = None

        self._shimmer_anim = QPropertyAnimation(self, b"shimmerPos", self)
        self._shimmer_anim.setDuration(680)
        self._shimmer_anim.setStartValue(-0.35)
        self._shimmer_anim.setEndValue(1.35)
        self._shimmer_anim.setEasingCurve(QEasingCurve.Type.InOutQuad)

        self._done_timer = QTimer(self)
        self._done_timer.setSingleShot(True)
        self._done_timer.timeout.connect(self._clear_done_flash)

    def _get_shimmer(self) -> float:
        return self._shimmer_pos

    def _set_shimmer(self, val: float) -> None:
        self._shimmer_pos = val
        self.update()

    shimmerPos = Property(float, _get_shimmer, _set_shimmer)

    def trigger_shimmer(self) -> None:
        if self.isEnabled() and self._progress is None and self._done_text is None:
            self._shimmer_anim.stop()
            self._shimmer_anim.start()

    def set_progress(self, ratio: float | None, label: str | None = None) -> None:
        self._progress = ratio
        if label is not None:
            self.setText(label)
        self.update()

    def flash_done(self, label: str) -> None:
        self._progress = None
        self._done_text = label
        self._done_timer.start(1900)
        self.update()

    def _clear_done_flash(self) -> None:
        self._done_text = None
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.trigger_shimmer()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self._pressed = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._pressed = True
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._pressed = False
        self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._pressed and self.isEnabled():
            rect.translate(0.0, 0.8)
        r = 10.5
        clip_path = QPainterPath()
        clip_path.addRoundedRect(rect, r, r)

        if self._done_text is not None:
            grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            grad.setColorAt(0.0, QColor("#10B981"))
            grad.setColorAt(1.0, QColor(SUCCESS_DARK))
            painter.fillPath(clip_path, grad)
            painter.setPen(QPen(QColor(167, 243, 208, 120), 1.0))
            painter.drawPath(clip_path)
            label_color = QColor("#FFFFFF")
            display_text = self._done_text
        elif not self.isEnabled():
            painter.fillPath(clip_path, QColor(20, 23, 32, 230))
            painter.setPen(QPen(QColor(255, 255, 255, 16), 1.0))
            painter.drawPath(clip_path)
            label_color = QColor("#5A6376")
            display_text = self.text()
        else:
            grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            if self._pressed:
                grad.setColorAt(0.0, QColor("#2563EB"))
                grad.setColorAt(1.0, QColor("#1D4ED8"))
            elif self._hovered:
                grad.setColorAt(0.0, QColor("#4F8FF9"))
                grad.setColorAt(1.0, QColor("#2563EB"))
            else:
                grad.setColorAt(0.0, QColor(ACCENT_TOP))
                grad.setColorAt(1.0, QColor(ACCENT_BOT))
            painter.fillPath(clip_path, grad)

            if -0.30 < self._shimmer_pos < 1.30:
                painter.save()
                painter.setClipPath(clip_path)
                sx = rect.x() + rect.width() * self._shimmer_pos
                sweep = QLinearGradient(sx - 90.0, rect.y(), sx + 90.0, rect.bottom())
                sweep.setColorAt(0.0, QColor(255, 255, 255, 0))
                sweep.setColorAt(0.5, QColor(255, 255, 255, 50))
                sweep.setColorAt(1.0, QColor(255, 255, 255, 0))
                painter.fillRect(rect, sweep)
                painter.restore()

            edge_grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            edge_grad.setColorAt(0.0, QColor(255, 255, 255, 95))
            edge_grad.setColorAt(0.35, QColor(147, 197, 253, 45))
            edge_grad.setColorAt(1.0, QColor(30, 64, 175, 110))
            painter.setPen(QPen(QBrush(edge_grad), 1.0))
            painter.drawPath(clip_path)

            label_color = QColor("#FFFFFF")
            display_text = self.text()

        if self._progress is not None:
            painter.save()
            painter.setClipPath(clip_path)
            bar_h = 3.5
            bar_w = rect.width() * max(0.04, min(1.0, self._progress))
            bar_rect = QRectF(rect.x(), rect.bottom() - bar_h, bar_w, bar_h)
            p_grad = QLinearGradient(bar_rect.topLeft(), bar_rect.topRight())
            p_grad.setColorAt(0.0, QColor("#93C5FD"))
            p_grad.setColorAt(1.0, QColor("#FFFFFF"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(p_grad)
            painter.drawRect(bar_rect)
            painter.restore()

        font = QFont(self.font())
        font.setPointSizeF(10.0)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(label_color)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, display_text)

        painter.end()


class ToastOverlay(QWidget):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._text = ""
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setVisible(False)

        self._effect = QGraphicsOpacityEffect(self)
        self._effect.setOpacity(0.0)
        self.setGraphicsEffect(self._effect)

        self._fade = QPropertyAnimation(self._effect, b"opacity", self)
        self._fade.setDuration(180)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.finished.connect(self._on_fade_finished)
        self._hiding = False

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._start_hide)

    def show_message(self, text: str, duration_ms: int = 1800) -> None:
        self._text = text
        font = QFont(self.font())
        font.setPointSizeF(8.8)
        font.setWeight(QFont.Weight.DemiBold)
        fm = QFontMetrics(font)
        w = min(420, fm.horizontalAdvance(text) + 38)
        h = 32
        p = self.parentWidget()
        if p is not None:
            self.setGeometry((p.width() - w) // 2, p.height() - h - 52, w, h)
        self.raise_()
        self.setVisible(True)
        self.update()

        self._hiding = False
        self._fade.stop()
        self._fade.setStartValue(self._effect.opacity())
        self._fade.setEndValue(1.0)
        self._fade.start()
        self._timer.start(duration_ms)

    def _start_hide(self) -> None:
        self._hiding = True
        self._fade.stop()
        self._fade.setStartValue(self._effect.opacity())
        self._fade.setEndValue(0.0)
        self._fade.start()

    def _on_fade_finished(self) -> None:
        if self._hiding:
            self.setVisible(False)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setBrush(QColor(22, 26, 38, 242))
        painter.setPen(QPen(QColor(96, 165, 250, 120), 1.0))
        painter.drawRoundedRect(rect, rect.height() / 2.0, rect.height() / 2.0)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(SUCCESS))
        painter.drawEllipse(QPointF(15.0, rect.center().y()), 3.2, 3.2)

        font = QFont(self.font())
        font.setPointSizeF(8.8)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor("#F3F4F6"))
        painter.drawText(
            rect.adjusted(24.0, 0.0, -12.0, 0.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self._text,
        )
        painter.end()
